package main

import (
	"bytes"
	"encoding/json"
	"encoding/pem"
	"errors"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/soulteary/owlmail/internal/config"
	"github.com/soulteary/owlmail/internal/mailserver"
)

func TestMailboxMigrationCommandWritesSummaryAndPreservesSource(t *testing.T) {
	source := seedMigrationMailbox(t)
	destination := filepath.Join(t.TempDir(), "bundle")
	flags := []string{
		"-source", source, "-destination", destination, "-direction", "standalone-to-multiuser",
		"-identity-namespace", "fixture", "-subject", "operator-fixture", "-offline",
	}
	var output bytes.Buffer
	if err := runMailboxMigration(t.Context(), flags, &output, io.Discard); err != nil {
		t.Fatal(err)
	}
	var result mailserver.MailboxMigrationResult
	if err := json.Unmarshal(output.Bytes(), &result); err != nil {
		t.Fatal(err)
	}
	if result.MailboxID == "" || result.Emails != 1 || result.Attachments != 1 || result.SourceFingerprint == "" {
		t.Fatalf("migration result = %+v", result)
	}
	for _, expected := range []string{"mail", "control.sqlite", "source-archive", "migration-manifest.json"} {
		if _, err := os.Stat(filepath.Join(destination, expected)); err != nil {
			t.Error(err)
		}
	}
	output.Reset()
	if err := runMailboxMigration(t.Context(), flags, &output, io.Discard); err != nil {
		t.Fatal(err)
	}
	var repeated mailserver.MailboxMigrationResult
	if err := json.Unmarshal(output.Bytes(), &repeated); err != nil {
		t.Fatal(err)
	}
	if repeated.MailboxID != result.MailboxID || repeated.SourceFingerprint != result.SourceFingerprint {
		t.Fatalf("repeated migration result = %+v, initial = %+v", repeated, result)
	}
}

func TestMailboxMigrationCommandRequiresOutputWriter(t *testing.T) {
	err := runMailboxMigration(t.Context(), nil, nil, io.Discard)
	if err == nil || !strings.Contains(err.Error(), "output writer required") {
		t.Fatalf("missing output writer returned %v", err)
	}
}

func TestHTTPSHealthcheckUsesLocalCertificateAndConfiguredReadinessPath(t *testing.T) {
	fixture := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodGet || r.URL.Path != "/inbox/readyz" {
			t.Errorf("unexpected probe request = %s %s", r.Method, r.URL.Path)
			http.NotFound(w, r)
			return
		}
		w.WriteHeader(http.StatusOK)
	}))
	defer fixture.Close()
	cfg := config.DefaultConfig()
	cfg.HTTPSEnabled, cfg.WebHost, cfg.WebPort = true, "127.0.0.1", fixture.Listener.Addr().(*net.TCPAddr).Port
	cfg.BasePathname = "/inbox"
	cfg.HTTPSCertFile = filepath.Join(t.TempDir(), "fixture.pem")
	cert := pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: fixture.Certificate().Raw})
	if err := os.WriteFile(cfg.HTTPSCertFile, cert, 0600); err != nil {
		t.Fatal(err)
	}
	if err := probeHealthEndpointWithCertificate(cfg, true, nil); err != nil {
		t.Fatalf("trusted HTTPS readiness probe = %v", err)
	}
	cfg.HTTPSCertFile += ".missing"
	if err := probeHealthEndpointWithCertificate(cfg, true, nil); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("missing certificate error = %v", err)
	}
	if err := probeHealthEndpointWithCertificate(cfg, true, []byte("invalid pem")); err == nil || !strings.Contains(err.Error(), "invalid HTTPS certificate") {
		t.Fatalf("invalid certificate error = %v", err)
	}
}

func TestHealthcheckDoesNotFollowRedirects(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/elsewhere" {
			t.Error("healthcheck followed a redirect")
			w.WriteHeader(http.StatusOK)
			return
		}
		http.Redirect(w, r, "/elsewhere", http.StatusTemporaryRedirect)
	}))
	defer server.Close()
	cfg := config.DefaultConfig()
	cfg.WebHost, cfg.WebPort = "127.0.0.1", server.Listener.Addr().(*net.TCPAddr).Port
	err := probeHealthEndpointWithCertificate(cfg, false, nil)
	if err == nil || !strings.Contains(err.Error(), "HTTP 307") {
		t.Fatalf("redirect result = %v", err)
	}
}
