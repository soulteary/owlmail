package mailserver

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestMailServerConstructorRejectsInvalidListenerOptions(t *testing.T) {
	badPath := filepath.Join(t.TempDir(), "file")
	if err := os.WriteFile(badPath, nil, 0600); err != nil {
		t.Fatal(err)
	}
	validPath := t.TempDir()
	for _, tc := range []struct {
		name, directory, message string
		port                     int
		options                  ServerOptions
	}{
		{"read-only readiness", validPath, "read-only observers cannot publish", 1025, ServerOptions{ReadOnly: true, RuntimeReadiness: true}},
		{"negative concurrency", validPath, "max concurrency must be", 1025, ServerOptions{MaxDataConcurrency: -1}},
		{"negative read timeout", validPath, "timeouts must be", 1025, ServerOptions{ReadTimeout: -time.Second}},
		{"negative write timeout", validPath, "timeouts must be", 1025, ServerOptions{WriteTimeout: -time.Second}},
		{"negative recipients", validPath, "max recipients must be", 1025, ServerOptions{MaxRecipients: -1}},
		{"invalid SMTPS port", validPath, "SMTPS port must be", 1025, ServerOptions{SMTPSPort: 65536}},
		{"invalid SMTP port", validPath, "SMTP port must be", 65536, ServerOptions{}},
		{"missing auth password", validPath, "username and password are both required", 1025, ServerOptions{AuthConfig: &SMTPAuthConfig{Enabled: true, Username: "fixture"}}},
		{"missing read-only directory", filepath.Join(validPath, "missing"), "open read-only mail directory", 1025, ServerOptions{ReadOnly: true}},
		{"regular read-only mail file", badPath, "read-only mail path is not a directory", 1025, ServerOptions{ReadOnly: true}},
		{"invalid certificate", validPath, "failed to load TLS certificate", 1025, ServerOptions{TLSConfig: &TLSConfig{Enabled: true, CertFile: badPath, KeyFile: badPath}}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			server, err := NewMailServerWithOptions(tc.port, "127.0.0.1", tc.directory, tc.options)
			if server != nil {
				_ = server.Close()
				t.Fatal("invalid options created a server")
			}
			if err == nil || !strings.Contains(err.Error(), tc.message) {
				t.Fatalf("constructor returned %v, want %q", err, tc.message)
			}
		})
	}
}
