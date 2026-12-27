package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"net/mail"
	"os"
	"strings"

	"github.com/soulteary/owlmail/internal/outgoing"
)

const relayRuleUsage = `Usage: owlmail check-relay-rules -auto-relay-rules FILE -recipient ADDRESS [-recipient ADDRESS ...]
  [-owlmail-rules FILE] [-auto-relay-addr ADDRESS] [-show-addresses]
Compare MailDev 3.0.1 and OwlMail automatic relay decisions offline. No SMTP, no server configuration.
Compare the rule file on both sides, or supply a revised target file with -owlmail-rules.
Each -recipient is one envelope sample. Specify the same fixed destination as the service if configured.
JSON uses 1-based sample numbers. -show-addresses includes the input and effective target in the report.
Exit 0: samples agree. Exit 1: review changed recipients. Exit 2: check failed or unsupported input.`

type relayRuleResult struct {
	Sample    int    `json:"sample"`
	Recipient string `json:"recipient,omitempty"`
	Target    string `json:"target,omitempty"`
	MailDev   string `json:"maildev"`
	OwlMail   string `json:"owlmail"`
	Change    string `json:"change"`
}

type relayRuleReport struct {
	MailDevVersion     string            `json:"maildev_version"`
	Scope              string            `json:"scope"`
	RulesSHA256        string            `json:"rules_sha256"`
	RuleCount          int               `json:"rule_count"`
	OwlMailRulesSHA256 string            `json:"owlmail_rules_sha256"`
	OwlMailRuleCount   int               `json:"owlmail_rule_count"`
	Override           bool              `json:"override"`
	NewlyAllowed       int               `json:"newly_allowed"`
	NewlyBlocked       int               `json:"newly_blocked"`
	Results            []relayRuleResult `json:"results"`
}

func runRelayRuleCheck(args []string, stdout, stderr io.Writer) int {
	report, err := compareRelayRules(args)
	if errors.Is(err, flag.ErrHelp) {
		_, _ = fmt.Fprintln(stderr, relayRuleUsage)
		return 0
	}
	if err != nil {
		_, _ = fmt.Fprintf(stderr, "Relay rule check failed: %v\n", err)
		return 2
	}
	if err := json.NewEncoder(stdout).Encode(report); err != nil {
		_, _ = fmt.Fprintln(stderr, "Could not write relay rule report")
		return 2
	}
	if report.NewlyAllowed > 0 || report.NewlyBlocked > 0 {
		_, _ = fmt.Fprintf(stderr, "Review before enabling automatic relay: %d newly allowed, %d newly blocked\n",
			report.NewlyAllowed, report.NewlyBlocked)
		return 1
	}
	return 0
}

func compareRelayRules(args []string) (*relayRuleReport, error) {
	fs := flag.NewFlagSet("check-relay-rules", flag.ContinueOnError)
	fs.SetOutput(io.Discard)
	var path, candidate, override string
	var samples []string
	// Reject repeated singleton flags rather than silently comparing the wrong file or target.
	fileFlag := func(name string, dest *string) {
		fs.Func(name, "", func(value string) error {
			if *dest != "" || value == "" {
				return errors.New("specify one rule file")
			}
			*dest = value
			return nil
		})
	}
	fileFlag("auto-relay-rules", &path)
	fileFlag("owlmail-rules", &candidate)
	fs.Func("auto-relay-addr", "", func(value string) error {
		if override != "" || !relaySampleAddress(value) {
			return errors.New("specify one override address")
		}
		override = value
		return nil
	})
	fs.Func("recipient", "", func(value string) error {
		if !relaySampleAddress(value) || len(samples) >= 256 {
			return errors.New("invalid envelope sample")
		}
		samples = append(samples, value)
		return nil
	})
	show := fs.Bool("show-addresses", false, "")
	if err := fs.Parse(args); errors.Is(err, flag.ErrHelp) {
		return nil, err
	} else if err != nil || fs.NArg() != 0 || path == "" || len(samples) == 0 {
		return nil, errors.New("check -auto-relay-rules and 1 to 256 bare ASCII recipients (see -help)")
	}
	rules, digest, err := readRelayCheckRules(path)
	if err != nil {
		return nil, fmt.Errorf("-auto-relay-rules: %w", err)
	}
	targetRules, targetDigest := rules, digest
	if candidate != "" {
		targetRules, targetDigest, err = readRelayCheckRules(candidate)
		if err != nil {
			return nil, fmt.Errorf("-owlmail-rules: %w", err)
		}
	}
	config := outgoing.OutgoingConfig{AutoRelay: true, AutoRelayAddr: override}
	config.AllowRules, config.DenyRules = groupAutoRelayRules(targetRules)
	report := &relayRuleReport{
		MailDevVersion: "3.0.1", Scope: "sampled_auto_relay", RulesSHA256: digest,
		RuleCount: len(rules), OwlMailRuleCount: len(targetRules), OwlMailRulesSHA256: targetDigest,
		Override: override != "",
	}
	for i, recipient := range samples {
		target := recipient
		if override != "" {
			target = override
		}
		row := relayRuleResult{Sample: i + 1, MailDev: "deny", OwlMail: "deny", Change: "same"}
		if *show {
			row.Recipient, row.Target = recipient, target
		}
		// MailDev filters its fixed destination too. OwlMail resolves the
		// override in the same path as a real relay, before filtering.
		if mailDevRelayAllows(rules, target) {
			row.MailDev = "allow"
		}
		if len(config.AutoRelayRecipients([]string{recipient})) > 0 {
			row.OwlMail = "allow"
		}
		if row.MailDev != row.OwlMail {
			if row.OwlMail == "allow" {
				row.Change = "newly_allowed"
				report.NewlyAllowed++
			} else {
				row.Change = "newly_blocked"
				report.NewlyBlocked++
			}
		}
		report.Results = append(report.Results, row)
	}
	return report, nil
}

func relaySampleAddress(value string) bool {
	if len(value) > 254 || !printableRelayASCII(value) || strings.ContainsAny(value, "*\"") {
		return false
	}
	a, err := mail.ParseAddress(value)
	return err == nil && a.Name == "" && a.Address == value
}

func printableRelayASCII(s string) bool {
	for _, c := range s {
		if c < '!' || c > '~' {
			return false
		}
	}
	return s != ""
}

func readRelayCheckRules(path string) ([]AutoRelayRule, string, error) {
	const maxBytes = 1 << 20
	info, err := os.Stat(path)
	if err != nil || !info.Mode().IsRegular() || info.Size() > maxBytes {
		return nil, "", errors.New("expected a regular rules file up to 1 MiB")
	}
	file, err := os.Open(path)
	if err != nil {
		return nil, "", errors.New("cannot open rules file")
	}
	defer func() { _ = file.Close() }()
	data, err := io.ReadAll(io.LimitReader(file, maxBytes+1))
	if err != nil || len(data) > maxBytes {
		return nil, "", errors.New("cannot read rules file within 1 MiB limit")
	}

	rules, err := parseAutoRelayRules(data)
	if err != nil || rules == nil || len(rules) > 1000 {
		return nil, "", errors.New("expected a JSON array with up to 1000 allow or deny rules")
	}
	// The server's permissive struct decoder accepts case variants and
	// duplicate keys. Inspect tokens as well, before comparing any samples.
	tokens := json.NewDecoder(bytes.NewReader(data))
	_, _ = tokens.Token() // The shared parser already validated the JSON array.
	for i := range rules {
		open, _ := tokens.Token()
		key, _ := tokens.Token()
		value, _ := tokens.Token()
		closeToken, _ := tokens.Token()
		if open != json.Delim('{') || (key != "allow" && key != "deny") || closeToken != json.Delim('}') {
			return nil, "", fmt.Errorf("rule %d must have exactly one lowercase allow or deny key", i+1)
		}
		pattern, _ := value.(string)
		if !printableRelayASCII(pattern) || len(pattern) > 254 || strings.Count(pattern, "*") > 1 {
			return nil, "", fmt.Errorf("rule %d requires a nonempty ASCII pattern without spaces, up to 254 bytes and at most one wildcard", i+1)
		}
	}
	return rules, fmt.Sprintf("%x", sha256.Sum256(data)), nil
}

// MailDev 3.0.1 uses wildstring 1.0.9. Its literal fast path is case
// sensitive even though wildcard matching ignores case. A star consumes
// zero or more characters, so prefix and suffix cannot overlap.
func mailDevRelayAllows(rules []AutoRelayRule, target string) bool {
	allow := true
	lower := strings.ToLower(target)
	for _, rule := range rules {
		pattern := rule.Allow
		if pattern == "" {
			pattern = rule.Deny
		}
		match := pattern == target
		if prefix, suffix, wild := strings.Cut(strings.ToLower(pattern), "*"); wild {
			match = len(lower) >= len(prefix)+len(suffix) && strings.HasPrefix(lower, prefix) && strings.HasSuffix(lower, suffix)
		}
		if match {
			allow = rule.Allow != ""
		}
	}
	return allow
}
