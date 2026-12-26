//go:build multiuser_u0

package main

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"testing"

	"github.com/soulteary/owlmail/internal/config"
	"github.com/soulteary/owlmail/internal/mailbox"
)

// TestMultiuserPreparation exercises only disposable local data. No services,
// real accounts, or externally supplied identity headers are used.
func TestMultiuserPreparation(t *testing.T) {
	source := os.Getenv("OWLMAIL_STARGATE_SOURCE")
	if !filepath.IsAbs(source) {
		t.Fatal("set OWLMAIL_STARGATE_SOURCE to the absolute pinned checkout")
	}
	root := filepath.Join(t.TempDir(), "lab")
	volumes := filepath.Join(t.TempDir(), "volumes")
	if err := exec.Command("python3", "../../examples/multiuser/u0/prepare.py", "--stargate", source, "--out", volumes,
		"--named-volumes", "--port", "48782", "--mailbox-port", "48783").Run(); err != nil {
		t.Fatalf("could not render desktop VM variant: %v", err)
	}
	prepare := func() error {
		cmd := exec.Command("python3", "../../examples/multiuser/u0/prepare.py", "--stargate", source, "--out", root)
		cmd.Env = append(os.Environ(), "SMTP_HOST=unused.invalid", "COMPOSE_PROJECT_NAME=unused")
		return cmd.Run()
	}
	if err := prepare(); err != nil {
		t.Fatalf("could not prepare lab, check dependencies and revision: %v", err)
	}
	if prepare() == nil {
		t.Fatal("reusing an existing directory must fail")
	}
	read := func(path string, target any) {
		t.Helper()
		raw, err := os.ReadFile(filepath.Join(root, path))
		if err != nil || json.Unmarshal(raw, target) != nil {
			t.Fatalf("invalid %s", path)
		}
	}
	for _, name := range []string{".", ".env", "config/accounts.yaml", "config/smtp-key.pem", "gorge/gorge.json", "phorge/adapter-options.json", "control", "backup", "mail"} {
		info, err := os.Stat(filepath.Join(root, name))
		if err != nil || info.Mode().Perm()&0077 != 0 {
			t.Fatalf("missing or non-private %s", name)
		}
	}
	var users []struct {
		Subject string `json:"user_id"`
		Mail    string
	}
	read("state/users.json", &users)
	if len(users) != 2 || users[0].Mail != "a@example.test" || users[1].Mail != "b@example.test" ||
		users[0].Subject == "" || users[1].Subject == "" || users[0].Subject == users[1].Subject {
		t.Fatal("two distinct subjects and delivery addresses required")
	}
	var routes struct {
		HTTP struct {
			Routers     map[string]struct{ Middlewares []string }
			Middlewares map[string]struct {
				ForwardAuth struct{ AuthResponseHeaders []string }
				Headers     struct{ CustomRequestHeaders map[string]string }
			}
		}
	}
	read("state/routes.yml", &routes)
	headers := []string{"X-Auth-User", "X-Auth-Email", "X-Auth-Email-Verified"}
	if !slices.Equal(routes.HTTP.Routers["app"].Middlewares, []string{"strip", "stargate"}) ||
		!slices.Equal(routes.HTTP.Middlewares["stargate"].ForwardAuth.AuthResponseHeaders, headers) {
		t.Fatal("unexpected identity header policy")
	}
	for _, name := range headers {
		if value, ok := routes.HTTP.Middlewares["strip"].Headers.CustomRequestHeaders[name]; !ok || value != "" {
			t.Fatal("missing request header removal")
		}
	}

	path := func(name string) string { return filepath.Join(root, "config", name) }
	cfg, err := doctorConfig([]string{"-config", path("owlmail.yaml")})
	if err != nil || cfg.IdentityTrustedProxies != "172.31.86.10/32" || cfg.Mode != "multiuser" ||
		cfg.ClaimPolicy != "explicit-history" || cfg.IdentityNamespace != "main" || cfg.SMTPSPort != 1465 {
		t.Fatal("unexpected multiuser configuration")
	}
	// Resolve the container mount points locally, without running a listener.
	cfg.SystemSMTPAccountsFile = path("accounts.yaml")
	cfg.TLSCertFile, cfg.TLSKeyFile = path("smtp-cert.pem"), path("smtp-key.pem")
	cfg.MailDir = filepath.Join(root, "mail")
	cfg.ControlDatabase = filepath.Join(root, "control/control.sqlite")
	store, err := mailbox.Open(cfg.ControlDatabase, true)
	if err != nil || store.Close() != nil {
		t.Fatal("could not create disposable authority database")
	}
	if report := inspectDoctorConfig(cfg); !report.Ready {
		for _, check := range report.Checks {
			if check.Status == "fail" {
				t.Errorf("offline doctor failed: %s", check.Name)
			}
		}
	}
	if config.ValidateModeRuntime(cfg) == nil {
		t.Fatal("multiuser serving must remain gated")
	}
	var gorge struct {
		ServiceToken string
		MaxRetries   int
		Mailers      []struct {
			Key, Type string
			Options   map[string]string
		}
	}
	read("gorge/gorge.json", &gorge)
	var adapter struct{ URI, Token string }
	read("phorge/adapter-options.json", &adapter)
	if adapter.URI != "http://gorge:7080" || adapter.Token == "" || adapter.Token != gorge.ServiceToken {
		t.Fatal("Phorge and Gorge are not configured for the same private endpoint")
	}
	if len(gorge.Mailers) != 1 || gorge.MaxRetries != 0 || gorge.Mailers[0].Type != "smtp" || gorge.Mailers[0].Key != "owlmail-only" {
		t.Fatal("expected one SMTP adapter without fallback")
	}
	opts := gorge.Mailers[0].Options
	if opts["protocol"] != "ssl" || opts["host"] != "owlmail" || opts["port"] != "1465" {
		t.Fatal("incorrect Gorge destination")
	}
	accounts, err := mailbox.LoadAccounts(cfg.SystemSMTPAccountsFile, cfg.IdentityNamespace, []string{"example.test"})
	if err != nil {
		t.Fatal("invalid SMTP-only account")
	}
	if _, err := accounts.Authenticate(opts["user"], opts["password"]); err != nil {
		t.Fatal("SMTP adapter and account do not match")
	}
}
