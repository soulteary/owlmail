package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/soulteary/owlmail/internal/config"
	"github.com/soulteary/owlmail/internal/mailbox"
	"github.com/soulteary/owlmail/internal/mailserver"
	webhooknotify "github.com/soulteary/owlmail/internal/webhook"
)

func TestStartupFailureReleasesMultiuserAuthority(t *testing.T) {
	cfg := multiuserComponentConfig(t)
	cfg.SMTPWriteTimeout = "invalid"
	server, err := createMailServer(cfg)
	if server != nil || err == nil || !strings.Contains(err.Error(), "SMTP write timeout") {
		t.Fatalf("invalid SMTP settings started a server: server=%t err=%v", server != nil, err)
	}
	control, err := mailbox.Open(cfg.ControlDatabase, false)
	if err != nil {
		t.Fatalf("failed startup retained the authority writer: %v", err)
	}
	if err := control.Close(); err != nil {
		t.Fatal(err)
	}
}

func TestMailStartupRejectsUnusableRelayStorageWithoutChangingItsContents(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.SMTPPort, cfg.SMTPHost, cfg.MailDir = 0, "127.0.0.1", t.TempDir()
	metadata := filepath.Join(cfg.MailDir, ".owlmail-meta")
	if err := os.MkdirAll(metadata, 0700); err != nil {
		t.Fatal(err)
	}
	blocked := filepath.Join(metadata, "relay-intents")
	const contents = "relay storage file from operator backup"
	if err := os.WriteFile(blocked, []byte(contents), 0600); err != nil {
		t.Fatal(err)
	}
	server, err := createMailServer(cfg)
	if server != nil || err == nil || !strings.Contains(err.Error(), "initialize durable relay") {
		if server != nil {
			_ = server.Close()
		}
		t.Fatalf("invalid relay storage returned server=%t err=%v", server != nil, err)
	}
	if current, err := os.ReadFile(blocked); err != nil || string(current) != contents {
		t.Fatalf("failed startup changed relay storage: %q, %v", current, err)
	}
	if err := os.Remove(blocked); err != nil {
		t.Fatal(err)
	}
	server, err = createMailServer(cfg)
	if err != nil {
		t.Fatalf("startup after operator removed the conflicting file: %v", err)
	}
	if err := server.Close(); err != nil {
		t.Fatal(err)
	}
}

func TestWebhookRegistrationRejectsDuplicateOrClosedServer(t *testing.T) {
	dispatcher, err := webhooknotify.NewDispatcher(webhooknotify.Config{Targets: []webhooknotify.Target{{
		Name: "unused", URL: "https://receiver.example.test",
	}}}, nil)
	if err != nil {
		t.Fatal(err)
	}
	t.Run("preserve prior handoff", func(t *testing.T) {
		server, err := mailserver.NewMailServer(0, "127.0.0.1", t.TempDir())
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { _ = server.Close() })
		var handled int
		if err := server.OnSynchronous("new", func(*mailserver.Email) error { handled++; return nil }); err != nil {
			t.Fatal(err)
		}
		if err := registerWebhookHandler(server, dispatcher, 1); err == nil || !strings.Contains(err.Error(), "already registered") {
			t.Fatalf("duplicate webhook handoff = %v", err)
		}
		if err := server.SaveEmailToStore("message", false, &mailserver.Envelope{}, &mailserver.Email{Subject: "accepted message"}); err != nil {
			t.Fatal(err)
		}
		if handled != 1 || len(server.GetAllEmail()) != 1 {
			t.Fatalf("failed registration displaced existing handoff: handled=%d, mail=%d", handled, len(server.GetAllEmail()))
		}
	})
	t.Run("closed owner refuses worker", func(t *testing.T) {
		server, err := mailserver.NewMailServer(0, "127.0.0.1", t.TempDir())
		if err != nil {
			t.Fatal(err)
		}
		if err := server.Close(); err != nil {
			t.Fatal(err)
		}
		if err := registerWebhookHandler(server, dispatcher, 1); err == nil || !strings.Contains(err.Error(), "register webhook closer") {
			t.Fatalf("registration against a closed server = %v", err)
		}
	})
}

func TestAttachmentReadinessRejectsInvalidPollingConfiguration(t *testing.T) {
	for _, tc := range []struct {
		name, interval, timeout, message string
	}{
		{"zero interval", "0s", "1s", "invalid S3 health check interval"},
		{"negative timeout", "1s", "-1s", "invalid S3 health check timeout"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			cfg := config.DefaultConfig()
			cfg.S3HealthInterval, cfg.S3HealthTimeout = tc.interval, tc.timeout
			monitor, err := setupAttachmentHealth(&healthTestStore{}, cfg)
			if monitor != nil || err == nil || !strings.Contains(err.Error(), tc.message) {
				t.Fatalf("setupAttachmentHealth = monitor=%t error=%v", monitor != nil, err)
			}
		})
	}
}

func TestAPIStartupRejectsInvalidBasePathBeforeBinding(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.SMTPHost, cfg.WebHost, cfg.SMTPPort, cfg.WebPort = "127.0.0.1", "127.0.0.1", 0, 0
	cfg.MailDir = t.TempDir()
	server, err := createMailServer(cfg)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = server.Close() })
	cfg.BasePathname = "/not//canonical"
	web, err := startAPIServer(server, cfg)
	if web != nil || err == nil || !strings.Contains(strings.ToLower(err.Error()), "base pathname") {
		t.Fatalf("API startup with invalid path: server=%t err=%v", web != nil, err)
	}
}
