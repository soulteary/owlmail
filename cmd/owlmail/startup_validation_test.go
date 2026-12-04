package main

import (
	"math"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/soulteary/owlmail/internal/config"
)

func TestCreateMailServerRejectsStartupConfigurationErrors(t *testing.T) {
	for _, tc := range []struct {
		name   string
		edit   func(*config.Config)
		reason string
	}{
		{"read timeout", func(c *config.Config) { c.SMTPReadTimeout = "0s" }, "SMTP read timeout"},
		{"write timeout", func(c *config.Config) { c.SMTPWriteTimeout = "bad" }, "SMTP write timeout"},
		{"message limit overflow", func(c *config.Config) {
			if int64(math.MaxInt) > math.MaxInt64>>20 {
				c.SMTPMaxMessageMB = math.MaxInt
			} else {
				c.SMTPMaxMessageMB = -1
			}
		}, "SMTP max message size"},
		{"auth requires TLS", func(c *config.Config) { c.SMTPAuthRequireTLS = true }, "SMTP AUTH cannot require TLS"},
		{"missing webhook", func(c *config.Config) { c.WebhookConfig = filepath.Join(c.MailDir, "missing.json") }, "webhook forwarding config"},
		{"mail directory is file", func(c *config.Config) {
			c.MailDir = filepath.Join(c.MailDir, "mail-file")
		}, "failed to create mail server"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			cfg := config.DefaultConfig()
			cfg.SMTPPort, cfg.MailDir = 0, t.TempDir()
			if err := os.WriteFile(filepath.Join(cfg.MailDir, "mail-file"), []byte("unrelated data"), 0600); err != nil {
				t.Fatal(err)
			}
			tc.edit(cfg)
			server, err := createMailServer(cfg)
			if server != nil {
				_ = server.Close()
				t.Fatal("invalid startup created a live server")
			}
			if err == nil || !strings.Contains(err.Error(), tc.reason) {
				t.Fatalf("startup error = %v, want %q", err, tc.reason)
			}
		})
	}
}

func TestAPIStartupRejectsInvalidRouteSettings(t *testing.T) {
	for _, tc := range []struct {
		name   string
		edit   func(*config.Config)
		reason string
	}{
		{"invalid base pathname", func(c *config.Config) { c.BasePathname = "https://mail.example.test" }, "base pathname"},
		{"invalid external scheme", func(c *config.Config) { c.WebExternalScheme = "ftp" }, "scheme"},
		{"invalid Web origin", func(c *config.Config) { c.WebAllowedOrigins = "not an origin" }, "origin"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			cfg := config.DefaultConfig()
			cfg.SMTPPort, cfg.WebPort, cfg.MailDir = 0, 0, t.TempDir()
			server, err := createMailServer(cfg)
			if err != nil {
				t.Fatal(err)
			}
			t.Cleanup(func() { _ = server.Close() })
			tc.edit(cfg)
			_, err = startAPIServer(server, cfg)
			if err == nil || !strings.Contains(strings.ToLower(err.Error()), tc.reason) {
				t.Fatalf("Web startup error = %v, want %q", err, tc.reason)
			}
		})
	}
}
