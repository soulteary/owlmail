package main

import (
	"path/filepath"
	"strings"
	"testing"

	"github.com/soulteary/owlmail/internal/config"
)

func TestWebStartupReturnsConfigurationErrorsBeforeBinding(t *testing.T) {
	for _, tc := range []struct {
		name, want string
		change     func(*config.Config)
	}{
		{"invalid URL prefix", "base", func(c *config.Config) { c.BasePathname = "/inbox?key=value" }},
		{"invalid public scheme", "scheme", func(c *config.Config) { c.WebExternalScheme = "ftp" }},
		{"invalid browser origin", "origin", func(c *config.Config) { c.WebAllowedOrigins = "internal-host" }},
		{"SMTP-only listener record not reserved", "not reserved", func(c *config.Config) {
			c.DisableWeb = true
			c.ListenInfoFile = filepath.Join(c.MailDir, "listen.json")
		}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			cfg := config.DefaultConfig()
			cfg.SMTPPort, cfg.WebPort, cfg.MailDir = 0, 0, t.TempDir()
			cfg.SMTPHost, cfg.WebHost = "127.0.0.1", "127.0.0.1"
			server, err := createMailServer(cfg)
			if err != nil {
				t.Fatal(err)
			}
			t.Cleanup(func() { _ = server.Close() })
			tc.change(cfg)
			web, err := startAPIServer(server, cfg)
			if web != nil || err == nil || !strings.Contains(strings.ToLower(err.Error()), tc.want) {
				t.Fatalf("startAPIServer returned listener=%v, err=%v, want %q", web != nil, err, tc.want)
			}
			if _, bound := server.BoundAddress(); bound {
				t.Fatal("SMTP listener bound during invalid web startup")
			}
		})
	}
}
