package sendmail

import (
	"strings"
	"testing"
	"time"
)

func TestEqualsOptionsOverrideSMTPEnvironment(t *testing.T) {
	lookup := func(name string) (string, bool) {
		values := map[string]string{
			"OWLMAIL_SENDMAIL_SMTPS":   "true",
			"OWLMAIL_SENDMAIL_HOST":    "env.example.test",
			"OWLMAIL_SENDMAIL_PORT":    "25",
			"OWLMAIL_SENDMAIL_TIMEOUT": "5s",
		}
		v, ok := values[name]
		return v, ok
	}
	for _, hostOption := range []string{"--host=", "--smtp-host=", "--smtp-ip="} {
		t.Run(hostOption, func(t *testing.T) {
			cfg, help, err := parseArgs([]string{
				hostOption + "cli.example.test", "--smtp-port=2525", "--timeout=19s", "--username=test-user", "--password=test-password",
				"--smtps=false", "--starttls=true", "-f", "<>", "--", "-receiver@example.test",
			}, lookup)
			if err != nil || help {
				t.Fatalf("parseArgs returned help=%v, error=%v", help, err)
			}
			if cfg.host != "cli.example.test" || cfg.port != 2525 || cfg.timeout != 19*time.Second || !cfg.startTLS || cfg.smtps {
				t.Fatalf("unexpected SMTP settings: %#v", cfg)
			}
			if cfg.username != "test-user" || cfg.password != "test-password" || !cfg.fromSet || cfg.from != "" || len(cfg.recipients) != 1 || cfg.recipients[0] != "-receiver@example.test" {
				t.Fatalf("unexpected authentication or envelope settings: %#v", cfg)
			}
		})
	}
}

func TestSendmailInvalidOptionValuesIdentifyTheOption(t *testing.T) {
	for _, tc := range []struct {
		argument []string
		want     string
	}{
		{[]string{"--smtp-port=invalid"}, "--smtp-port must be an integer"},
		{[]string{"--timeout=0s"}, "--timeout"},
		{[]string{"--starttls=maybe"}, "--starttls must be a boolean"},
		{[]string{"--smtps=sometimes"}, "--smtps must be a boolean"},
		{[]string{"--bogus=1"}, "unknown option"},
		{[]string{"--host= "}, "SMTP host must not be empty"},
		{[]string{"--port"}, "--port requires a value"},
		{[]string{"--timeout"}, "--timeout requires a value"},
		{[]string{"--username"}, "--username requires a value"},
		{[]string{"--password"}, "--password requires a value"},
		{[]string{"-f"}, "-f requires a value"},
		{[]string{"-f", "incomplete@"}, "invalid -f envelope sender"},
		{[]string{"-fincomplete@"}, "invalid -f envelope sender"},
		{[]string{"incomplete@"}, "invalid recipient argument"},
	} {
		t.Run(strings.Join(tc.argument, " "), func(t *testing.T) {
			_, _, err := parseArgs(tc.argument, nil)
			if err == nil || exitCode(err) != ExitUsage || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("usage error = %v, want %q", err, tc.want)
			}
		})
	}
}
