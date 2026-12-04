package main

import (
	"context"
	"encoding/json"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/config"
	"github.com/soulteary/owlmail/internal/mailserver"
)

func TestStrictAttachmentStartupUsesConfiguredBucketReadiness(t *testing.T) {
	for _, tc := range []struct {
		name   string
		status int
	}{{"healthy", http.StatusOK}, {"denied", http.StatusForbidden}} {
		t.Run(tc.name, func(t *testing.T) {
			requests := make(chan string, 8)
			fixture := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				select {
				case requests <- r.Method + " " + r.URL.Path:
				default:
				}
				w.WriteHeader(tc.status)
			}))
			t.Cleanup(fixture.Close)
			cfg := config.DefaultConfig()
			cfg.SMTPPort, cfg.MailDir = 0, t.TempDir()
			cfg.S3Enabled, cfg.S3StartupCheck, cfg.S3UsePathStyle = true, true, true
			cfg.S3Region, cfg.S3Bucket, cfg.S3Endpoint = "us-east-1", "test-attachments", fixture.URL
			cfg.S3AccessKeyID, cfg.S3SecretAccessKey = "loopback-test-key", "loopback-test-secret"
			cfg.S3Prefix, cfg.S3HealthTimeout, cfg.S3HealthInterval = "mailbox", "5s", "1h"
			server, err := createMailServer(cfg)
			if tc.status == http.StatusOK {
				if err != nil || server == nil {
					t.Fatalf("healthy store startup = %v", err)
				}
				t.Cleanup(func() { _ = server.Close() })
				if status, ok := server.GetAttachmentHealth(); !ok || !status.Ready() {
					t.Fatalf("attachment readiness = %+v, %t", status, ok)
				}
			} else {
				if server != nil {
					_ = server.Close()
					t.Fatal("startup continued with unavailable required storage")
				}
				if err == nil || !strings.Contains(err.Error(), "S3 startup check failed") {
					t.Fatalf("denied store startup = %v", err)
				}
			}
			select {
			case first := <-requests:
				if first != "HEAD /test-attachments" {
					t.Fatalf("first readiness request = %q", first)
				}
			default:
				t.Fatal("strict startup skipped the readiness probe")
			}
		})
	}
}

func TestCreateMailServerWiresWebhookDeliveryFromConfiguration(t *testing.T) {
	deliveries := make(chan struct{ method, key string }, 1)
	receiver := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		select {
		case deliveries <- struct{ method, key string }{r.Method, r.Header.Get("X-OwlMail-Delivery-ID")}:
		default:
		}
		w.WriteHeader(http.StatusNoContent)
	}))
	t.Cleanup(receiver.Close)
	cfg := config.DefaultConfig()
	cfg.SMTPPort, cfg.MailDir = 0, t.TempDir()
	cfg.WebhookConfig = filepath.Join(t.TempDir(), "receiver.json")
	if err := os.WriteFile(cfg.WebhookConfig, []byte(`{"version":1,"targets":[{"name":"loopback","url":"`+receiver.URL+`"}]}`), 0600); err != nil {
		t.Fatal(err)
	}
	server, err := createMailServer(cfg)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = server.Close() })
	if server.WebhookService() == nil {
		t.Fatal("configured webhook service is missing")
	}
	if err = server.SaveEmailToStore("webhook-boot", false, &mailserver.Envelope{From: "sender@example.test", To: []string{"receiver@example.test"}}, &mailserver.Email{Subject: "startup webhook"}); err != nil {
		t.Fatal(err)
	}
	select {
	case got := <-deliveries:
		if got.method != http.MethodPost || got.key == "" {
			t.Fatalf("unexpected webhook request: %+v", got)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("mail submitted after startup did not reach the configured webhook")
	}
}

func TestCreateMailServerPropagatesDependencyValidationFailures(t *testing.T) {
	for _, tc := range []struct {
		name, want string
		edit       func(*config.Config)
	}{
		{"negative concurrency", "SMTP max concurrency", func(c *config.Config) { c.SMTPMaxConcurrency = -1 }},
		{"invalid max recipients", "SMTP max recipients", func(c *config.Config) { c.SMTPMaxRecipients = -1 }},
		{"partial credentials", "SMTP username and password", func(c *config.Config) { c.SMTPUser = "local-user" }},
		{"invalid outgoing host options", "failed to setup outgoing config", func(c *config.Config) {
			c.OutgoingHost = "smtp.example.test"
			c.AutoRelayRules = filepath.Join(c.MailDir, "missing.json")
		}},
		{"missing attachment bucket", "configure S3 attachment storage", func(c *config.Config) { c.S3Enabled = true; c.S3Bucket = "" }},
		{"mailbox index namespace", "metadata directory", func(c *config.Config) { c.MailIndexPath = filepath.Join(c.MailDir, ".owlmail-meta", "index.sqlite") }},
	} {
		t.Run(tc.name, func(t *testing.T) {
			cfg := config.DefaultConfig()
			cfg.SMTPPort, cfg.MailDir = 0, t.TempDir()
			tc.edit(cfg)
			server, err := createMailServer(cfg)
			if server != nil {
				_ = server.Close()
				t.Fatal("invalid configuration created a server")
			}
			if err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("startup error = %v, want %q", err, tc.want)
			}
		})
	}
}

func TestAPIStartupEnablesConfiguredCompatibilityUnderBasePath(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.SMTPHost, cfg.SMTPPort, cfg.WebHost, cfg.WebPort = "127.0.0.1", 0, "127.0.0.1", 0
	cfg.MailDir, cfg.BasePathname = t.TempDir(), "/mail"
	cfg.ListenInfoFile = filepath.Join(t.TempDir(), "listen.json")
	cfg.MailDevRESTCompat, cfg.MailCatcherRESTCompat, cfg.MetricsEnabled = true, true, true
	cfg.WebAllowedOrigins = "https://client.example.test"
	server, err := createMailServer(cfg)
	if err != nil {
		t.Fatal(err)
	}
	result := make(chan error, 1)
	go func() { result <- startServers(server, cfg) }()
	t.Cleanup(func() { finishMCPStartupTest(t, server, result) })
	ctx, cancel := context.WithTimeout(t.Context(), 10*time.Second)
	defer cancel()
	info, err := waitForMCPListenInfo(ctx, cfg.ListenInfoFile)
	if err != nil {
		t.Fatal(err)
	}
	if info.Web == nil || info.Web.Port == 0 {
		t.Fatalf("no HTTP endpoint in listener record: %+v", info)
	}
	baseURL := "http://" + net.JoinHostPort(info.Web.Host, strconv.Itoa(info.Web.Port))
	client := &http.Client{Timeout: 5 * time.Second}
	for _, path := range []string{"/mail/messages", "/mail/api/email"} {
		t.Run(path, func(t *testing.T) {
			resp, err := client.Get(baseURL + path)
			if err != nil {
				t.Fatal(err)
			}
			defer func() { _ = resp.Body.Close() }()
			if resp.StatusCode != http.StatusOK {
				t.Fatalf("GET %s = %d", path, resp.StatusCode)
			}
			var messages []json.RawMessage
			if err := json.NewDecoder(resp.Body).Decode(&messages); err != nil || len(messages) != 0 {
				t.Fatalf("empty mailbox = %v, %v", messages, err)
			}
		})
	}
}
