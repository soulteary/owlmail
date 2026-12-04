package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/soulteary/owlmail/internal/config"
	"github.com/soulteary/owlmail/internal/mailserver"
)

func TestMultiuserStartupRejectsInvalidLocalDependencies(t *testing.T) {
	for _, tc := range []struct {
		name, want string
		modify     func(*testing.T, *config.Config)
	}{
		{"authority inside mail directory", "control-database must be outside mail-directory", func(_ *testing.T, c *config.Config) { c.ControlDatabase = filepath.Join(c.MailDir, "control.sqlite") }},
		{"missing accounts", "open system SMTP accounts", func(_ *testing.T, c *config.Config) { c.SystemSMTPAccountsFile += ".missing" }},
		{"unreadable mail storage", "not a directory", func(t *testing.T, c *config.Config) {
			c.MailDir = filepath.Join(t.TempDir(), "mail-store")
			if err := os.WriteFile(c.MailDir, []byte("user data"), 0600); err != nil {
				t.Fatal(err)
			}
		}},
		{"invalid cleanup interval", "pending-cleanup-interval must be a positive duration", func(_ *testing.T, c *config.Config) { c.PendingCleanupInterval = "0s" }},
	} {
		t.Run(tc.name, func(t *testing.T) {
			cfg := multiuserComponentConfig(t)
			tc.modify(t, cfg)
			server, err := createMailServer(cfg)
			if server != nil {
				_ = server.Close()
				t.Fatal("invalid startup returned a server")
			}
			if err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("startup returned %v, want %q", err, tc.want)
			}
		})
	}
}

func TestCleanupRefusesAMailboxWithoutTheConfiguredAuthority(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.MailDir = t.TempDir()
	server, err := mailserver.NewMailServerWithOptions(1025, "127.0.0.1", cfg.MailDir, mailserver.ServerOptions{})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = server.Close() })
	cfg.Mode = "multiuser"
	if err := startPendingCleanup(server, cfg); err == nil || !strings.Contains(err.Error(), "requires mailbox authority") {
		t.Fatalf("cleanup returned %v", err)
	}
	if err := configureStoragePolicyForMode(server, cfg); err == nil {
		t.Fatal("storage policy accepted the wrong ownership mode")
	}
}

func TestPendingCleanupRejectsInvalidIntervalAndClosedAuthority(t *testing.T) {
	cfg := multiuserComponentConfig(t)
	server, err := createMailServer(cfg)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = server.Close() })

	initial := cfg.PendingCleanupInterval
	cfg.PendingCleanupInterval = "malformed"
	if err := startPendingCleanup(server, cfg); err == nil || !strings.Contains(err.Error(), "invalid pending cleanup interval") {
		t.Fatalf("cleanup returned %v for an invalid interval", err)
	}

	cfg.PendingCleanupInterval = initial
	if err := server.MailboxControl().Close(); err != nil {
		t.Fatal(err)
	}
	if err := startPendingCleanup(server, cfg); err == nil || !strings.Contains(err.Error(), "recover pending retention") {
		t.Fatalf("cleanup returned %v with a closed authority", err)
	}
}
