package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func relayRuleSampleFile(t *testing.T, source string) string {
	t.Helper()
	path := filepath.Join(t.TempDir(), "rules.json")
	if err := os.WriteFile(path, []byte(source), 0600); err != nil {
		t.Fatal(err)
	}
	return path
}

func TestRelayRuleCheckDecisions(t *testing.T) {
	t.Setenv("OWLMAIL_AUTO_RELAY_ADDR", "ignored@example.test")
	t.Setenv("OWLMAIL_OUTGOING_HOST", "ignored.example.test")
	const sample = "qa@example.test"
	for _, tc := range []struct {
		name, rules, maildev, owlmail string
	}{
		{"allow_then_deny", `[{"allow":"*"},{"deny":"*@example.test"}]`, "deny", "allow"},
		{"unmatched_allow", `[{"allow":"other@example.test"}]`, "allow", "deny"},
		{"deny_then_allow", `[{"deny":"*@example.test"},{"allow":"*"}]`, "allow", "allow"},
		{"no_rules", `[]`, "allow", "allow"},
		{"deny_everything", `[{"deny":"*"}]`, "deny", "deny"},
		{"exact_case", `[{"deny":"QA@example.test"}]`, "allow", "deny"},
		{"wildcard_case", `[{"deny":"Q*@EXAMPLE.TEST"}]`, "deny", "deny"},
		{"zero_length_wildcard", `[{"deny":"qa*@example.test"}]`, "deny", "deny"},
		{"overlapping_wildcard", `[{"deny":"qa*qa@example.test"}]`, "allow", "deny"},
		{"literal_punctuation", `[{"deny":"qa+*@example.test"}]`, "allow", "allow"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			path := relayRuleSampleFile(t, tc.rules)
			var out, diagnostic bytes.Buffer
			code, handled := runSubcommand([]string{"check-relay-rules", "-auto-relay-rules", path, "-recipient", sample}, nil, &out, &diagnostic)
			wantCode := 0
			if tc.maildev != tc.owlmail {
				wantCode = 1
			}
			if !handled || code != wantCode || strings.Contains(out.String()+diagnostic.String(), sample) {
				t.Fatalf("exit %d, result %s, diagnostics %s", code, &out, &diagnostic)
			}
			var report relayRuleReport
			if err := json.Unmarshal(out.Bytes(), &report); err != nil {
				t.Fatal(err)
			}
			if report.RulesSHA256 != fmt.Sprintf("%x", sha256.Sum256([]byte(tc.rules))) || report.MailDevVersion != "3.0.1" || len(report.Results) != 1 || report.Override {
				t.Fatalf("wrong report: %+v", report)
			}
			row := report.Results[0]
			if row.Sample != 1 || row.MailDev != tc.maildev || row.OwlMail != tc.owlmail || row.Recipient != "" || row.Target != "" {
				t.Fatalf("wrong row: %+v", row)
			}
			if wantCode == 0 && (row.Change != "same" || diagnostic.Len() != 0 || report.NewlyAllowed+report.NewlyBlocked != 0) {
				t.Fatalf("unexpected difference: %+v", report)
			}
			if wantCode == 1 && tc.owlmail == "allow" && (row.Change != "newly_allowed" || report.NewlyAllowed != 1 || !strings.Contains(diagnostic.String(), "1 newly allowed")) {
				t.Fatalf("expected newly allowed warning: %+v %s", report, &diagnostic)
			}
			if wantCode == 1 && tc.owlmail == "deny" && (row.Change != "newly_blocked" || report.NewlyBlocked != 1) {
				t.Fatalf("expected newly blocked: %+v", report)
			}
			if after, err := os.ReadFile(path); err != nil || string(after) != tc.rules {
				t.Fatal("input changed")
			}
		})
	}
}

func TestRelayRuleCheckEnvelopeAndOverride(t *testing.T) {
	path := relayRuleSampleFile(t, `[{"allow":"*@example.test"},{"deny":"blocked@example.test"}]`)
	args := []string{"-auto-relay-rules", path, "-show-addresses", "-recipient", "allowed@example.test", "-recipient", "blocked@example.test", "-recipient", "other@outside.test"}
	report, err := compareRelayRules(args)
	if err != nil {
		t.Fatal(err)
	}
	if report.NewlyAllowed != 1 || report.NewlyBlocked != 1 || len(report.Results) != 3 || report.Results[0].Change != "same" || report.Results[1].Change != "newly_allowed" || report.Results[2].Change != "newly_blocked" {
		t.Fatalf("mixed samples: %+v", report)
	}
	fixed, err := compareRelayRules(append(args, "-auto-relay-addr", "blocked@example.test"))
	if err != nil {
		t.Fatal(err)
	}
	if !fixed.Override || fixed.NewlyAllowed != 3 || len(fixed.Results) != 3 || fixed.NewlyBlocked != 0 {
		t.Fatalf("override: %+v", fixed)
	}
	for i, row := range fixed.Results {
		if row.Sample != i+1 || row.Recipient != args[4+2*i] || row.Target != "blocked@example.test" || row.MailDev != "deny" || row.OwlMail != "allow" {
			t.Fatalf("wrong override recipient: %+v", row)
		}
	}
	// The fixed target must bypass even a blanket deny in OwlMail.
	report, err = compareRelayRules([]string{"-auto-relay-rules", relayRuleSampleFile(t, `[{"deny":"*"}]`), "-recipient", "original@example.test", "-auto-relay-addr", "fixed@example.test"})
	if err != nil || report.NewlyAllowed != 1 {
		t.Fatalf("fixed target: %+v, %v", report, err)
	}
}

func TestRelayRuleCheckRejectsInvalidInput(t *testing.T) {
	const recipient = "private@example.test"
	reject := func(args ...string) {
		t.Helper()
		var stdout, stderr bytes.Buffer
		if code := runRelayRuleCheck(args, &stdout, &stderr); code != 2 || stdout.Len() != 0 || stderr.Len() == 0 || strings.Contains(stderr.String(), recipient) {
			t.Fatalf("unexpected result for invalid input: %d %q %q", code, &stdout, &stderr)
		}
	}
	for _, src := range []string{
		`null`, `{}`, `[null]`, `[{}]`, `[{"ALLOW":"*"}]`, `[{"allow":"*","deny":"*"}]`,
		`[{"allow":"*","allow":"*"}]`, `[{"deny":"*","extra":true}]`, `[{"deny":null}]`,
		`[{"allow":""}]`, `[{"deny":"*"},{ "allow": 1 }]`, `[{"deny":"foo**"}]`, `[{"deny":"*@*"}]`,
		`[{"deny":"拒收"}]`, `[{"deny":"* "}]`, `[{"deny":"\n"}]`, `[] []`, `[{`,
		"[" + strings.Repeat(`{"allow":"*"},`, 1000) + `{"deny":"*"}]`, strings.Repeat(" ", 1<<20) + "[]",
	} {
		reject("-auto-relay-rules", relayRuleSampleFile(t, src), "-recipient", recipient)
	}
	path := relayRuleSampleFile(t, "[]")
	reject("-auto-relay-rules", path)
	reject("-recipient", recipient)
	reject("-auto-relay-rules", t.TempDir(), "-recipient", recipient)
	reject("-auto-relay-rules", path+".missing", "-recipient", recipient)
	base := []string{"-auto-relay-rules", path, "-recipient", recipient}
	for _, extra := range [][]string{
		{"-auto-relay-rules", path}, {"-auto-relay-addr", "bad"}, {"-auto-relay-addr", recipient, "-auto-relay-addr", recipient},
		{"-recipient", "*@"}, {"-recipient", "Some Name <" + recipient + ">"}, {"-recipient", "a, " + recipient},
		{"-recipient", "user@例.test"}, {"-recipient", recipient + "\n"}, {"-recipient", ""}, {recipient}, {"-unknown"},
	} {
		reject(append(base, extra...)...)
	}
	for range 256 {
		base = append(base, "-recipient", recipient)
	}
	reject(base...)
}

func TestRelayRuleCheckRevisedFile(t *testing.T) {
	const source = `[{"allow":"*"},{"deny":"*@example.test"}]`
	const target = `[{"deny":"*@example.test"}]`
	args := []string{"-auto-relay-rules", relayRuleSampleFile(t, source),
		"-recipient", "qa@example.test", "-recipient", "other@ok.test"}
	revise := func(candidate string) (*relayRuleReport, error) {
		return compareRelayRules(append(args, "-owlmail-rules", relayRuleSampleFile(t, candidate)))
	}
	report, err := revise(target)
	if err != nil {
		t.Fatal(err)
	}
	if report.NewlyAllowed != 0 || report.NewlyBlocked != 0 ||
		report.Results[0].OwlMail != "deny" || report.Results[1].OwlMail != "allow" ||
		report.RuleCount != 2 || report.OwlMailRuleCount != 1 ||
		report.RulesSHA256 != fmt.Sprintf("%x", sha256.Sum256([]byte(source))) ||
		report.OwlMailRulesSHA256 != fmt.Sprintf("%x", sha256.Sum256([]byte(target))) {
		t.Fatalf("revised rules: %+v", report)
	}
	if empty, err := revise("[]"); err != nil || empty.NewlyAllowed != 1 {
		t.Fatalf("removing all rules should change sample 1: %+v, %v", empty, err)
	}
	if invalid, err := revise(`[{"allow":"*@*"}]`); err == nil || invalid != nil {
		t.Fatal("reported a match for unsupported target rules")
	}
}
