package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestMailServerValidatesOptionsBeforeCreatingStorage(t *testing.T) {
	for _, tc := range []struct {
		name   string
		port   int
		opts   ServerOptions
		detail string
	}{
		{"isolated observer", 0, ServerOptions{ReadOnly: true, RequireOwnership: true}, "isolated storage"},
		{"observer readiness publisher", 0, ServerOptions{ReadOnly: true, RuntimeReadiness: true}, "cannot publish runtime readiness"},
		{"invalid concurrency", 0, ServerOptions{MaxDataConcurrency: -1}, "DATA max concurrency"},
		{"negative write timeout", 0, ServerOptions{WriteTimeout: -time.Second}, "SMTP timeouts"},
		{"negative recipient limit", 0, ServerOptions{MaxRecipients: -1}, "SMTP max recipients"},
		{"invalid SMTP port", 65536, ServerOptions{}, "SMTP port must"},
		{"invalid SMTPS port", 0, ServerOptions{SMTPSPort: 65536}, "SMTPS port"},
		{"TLS required without TLS support", 0, ServerOptions{AuthRequireTLS: true}, "cannot require TLS"},
		{"missing SMTP password", 0, ServerOptions{AuthConfig: &SMTPAuthConfig{Enabled: true, Username: "fixture"}}, "username and password"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			dir := filepath.Join(t.TempDir(), "mail")
			server, err := NewMailServerWithOptions(tc.port, "127.0.0.1", dir, tc.opts)
			if server != nil {
				_ = server.Close()
				t.Fatal("invalid options returned a server")
			}
			if err == nil || !strings.Contains(err.Error(), tc.detail) {
				t.Fatalf("startup error = %v, want %q", err, tc.detail)
			}
			if _, err := os.Stat(dir); !errors.Is(err, os.ErrNotExist) {
				t.Fatalf("invalid options touched mail directory: %v", err)
			}
		})
	}
}

func TestSMTPConstructorClosesIndexOnInvalidTLSFiles(t *testing.T) {
	index := openTestIndex(t)
	dir := t.TempDir()
	path := filepath.Join(dir, "invalid.pem")
	const malformed = "not a certificate"
	writeMigrationTestFile(t, path, malformed)
	server, err := NewMailServerWithOptions(0, "127.0.0.1", dir, ServerOptions{MailboxIndex: index, TLSConfig: &TLSConfig{Enabled: true, CertFile: path, KeyFile: path}})
	if server != nil {
		_ = server.Close()
		t.Fatal("invalid TLS material returned a server")
	}
	if err == nil || !strings.Contains(err.Error(), "failed to load TLS certificate") {
		t.Fatalf("SMTP setup error = %v", err)
	}
	if err := index.db.Ping(); err == nil || !strings.Contains(err.Error(), "closed") {
		t.Fatalf("index remained open after TLS setup failed: %v", err)
	}
	if raw, err := os.ReadFile(path); err != nil || string(raw) != malformed {
		t.Fatalf("startup changed the TLS source: %q, %v", raw, err)
	}
}
