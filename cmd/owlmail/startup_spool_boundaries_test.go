package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/soulteary/owlmail/internal/config"
	"github.com/soulteary/owlmail/internal/mailserver"
)

func TestAPIServerRejectsUnreadableDurableRelayState(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.SMTPHost, cfg.WebHost = "127.0.0.1", "127.0.0.1"
	cfg.SMTPPort, cfg.WebPort, cfg.MailDir = 0, 0, t.TempDir()
	server, err := mailserver.NewMailServerWithOptions(0, cfg.SMTPHost, cfg.MailDir, mailserver.ServerOptions{AllowEphemeralPort: true})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = server.Close() })
	dir := filepath.Join(cfg.MailDir, ".owlmail-meta")
	if err := os.MkdirAll(dir, 0700); err != nil {
		t.Fatal(err)
	}
	const original = "existing operator data"
	path := filepath.Join(dir, "relay-intents")
	if err := os.WriteFile(path, []byte(original), 0600); err != nil {
		t.Fatal(err)
	}
	api, err := startAPIServer(server, cfg)
	if api != nil || err == nil || !strings.Contains(err.Error(), "read automatic relay intents") {
		t.Fatalf("API startup returned server=%t err=%v", api != nil, err)
	}
	if raw, err := os.ReadFile(path); err != nil || string(raw) != original {
		t.Fatalf("startup changed existing relay state: %q, %v", raw, err)
	}
}

func TestMailServerPreservesExistingDataWhenWebhookSpoolCannotOpen(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.SMTPPort, cfg.MailDir = 0, t.TempDir()
	cfg.WebhookConfig = filepath.Join(t.TempDir(), "webhooks.json")
	if err := os.WriteFile(cfg.WebhookConfig, []byte(`{"version":1,"targets":[{"name":"fixture","url":"http://127.0.0.1:1"}]}`), 0600); err != nil {
		t.Fatal(err)
	}
	const original = "existing operator data"
	path := filepath.Join(cfg.MailDir, ".owlmail-webhook-outbox")
	if err := os.WriteFile(path, []byte(original), 0600); err != nil {
		t.Fatal(err)
	}
	server, err := createMailServer(cfg)
	if server != nil {
		_ = server.Close()
		t.Fatal("unusable spool returned a server")
	}
	if err == nil || !strings.Contains(err.Error(), "create webhook delivery service") {
		t.Fatalf("startup error = %v", err)
	}
	if raw, err := os.ReadFile(path); err != nil || string(raw) != original {
		t.Fatalf("startup changed existing spool: %q, %v", raw, err)
	}
}
