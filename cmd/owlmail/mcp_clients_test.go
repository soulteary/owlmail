package main

import (
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/soulteary/owlmail/internal/config"
)

func TestMCPClientPolicyStartupDoctorAndStdio(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.MCPEnabled, cfg.WebUser, cfg.WebPassword = true, "web", "test"
	cfg.SMTPPort, cfg.WebPort = 0, 0
	cfg.MailDir = t.TempDir()
	cfg.MCPClientsFile = filepath.Join(t.TempDir(), "clients.json")
	if err := os.WriteFile(cfg.MCPClientsFile, []byte(`{"clients":[]}`), 0600); err != nil {
		t.Fatal(err)
	}
	if err := initializeApplication(cfg); err == nil || !strings.Contains(err.Error(), "mcp-clients-file") {
		t.Fatalf("startup accepted bad policy: %v", err)
	}
	if report := inspectDoctorConfig(cfg); report.Ready || report.Checks[0].Status != "fail" {
		t.Fatal("doctor accepted empty policy")
	}
	if err := runMCPStdio(t.Context(), []string{"-mcp-clients-file", cfg.MCPClientsFile}, io.Discard); err == nil || !strings.Contains(err.Error(), "mcp-clients-file") {
		t.Fatalf("stdio accepted client policy: %v", err)
	}
	if err := os.WriteFile(cfg.MCPClientsFile, []byte(`{"clients":[{"id":"test","token_sha256":"`+strings.Repeat("a", 64)+`","tools":["list_emails"]}]}`), 0600); err != nil {
		t.Fatal(err)
	}
	if report := inspectDoctorConfig(cfg); !report.Ready {
		t.Fatalf("doctor rejected policy: %+v", report.Checks)
	}
}
