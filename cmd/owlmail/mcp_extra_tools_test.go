package main

import (
	"strings"
	"testing"

	"github.com/soulteary/owlmail/internal/config"
)

func TestMCPExtraToolStartupRequiresExplicitWebCredentials(t *testing.T) {
	for _, user := range []string{"", "agent"} {
		cfg := config.DefaultConfig()
		cfg.MCPEnabled, cfg.MCPExtraTools = true, "get_attachment"
		cfg.WebUser = user
		if user == "" {
			cfg.WebPassword = "test"
		}
		previousPassword := cfg.WebPassword
		if err := initializeApplication(cfg); err == nil || !strings.Contains(err.Error(), "explicit") {
			t.Fatalf("expected fixed credentials to be required, got %v", err)
		}
		if cfg.WebUser != user || cfg.WebPassword != previousPassword {
			t.Fatal("MCP startup completed partial Web credentials")
		}
	}
}

func TestMCPUnknownToolFailsStartupAndDoctor(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.MCPEnabled, cfg.WebUser, cfg.WebPassword = true, "agent", "test"
	for _, name := range []string{"delete_all_emails", "relay_email"} {
		cfg.MCPExtraTools = name
		if err := initializeApplication(cfg); err == nil || !strings.Contains(err.Error(), name) || !strings.Contains(err.Error(), "unknown") {
			t.Fatalf("expected %q to fail before listener startup, got %v", name, err)
		}
		if report := inspectDoctorConfig(cfg); report.Ready || report.Checks[0].Status != "fail" {
			t.Fatalf("doctor reported %q available", name)
		}
	}
}

func TestMCPExtraToolDoctorOnDynamicPorts(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.MCPEnabled, cfg.WebUser, cfg.WebPassword = true, "agent", "test"
	cfg.MailDir = t.TempDir()
	cfg.SMTPPort, cfg.WebPort = 0, 0
	for _, selection := range []string{"get_attachment", "check_email", "check_email,get_attachment", "mark_email_read", "delete_email", "check_email,get_attachment,mark_email_read,delete_email"} {
		cfg.MCPExtraTools = selection
		if report := inspectDoctorConfig(cfg); !report.Ready {
			t.Fatalf("doctor rejected supported selection %q: %+v", selection, report.Checks)
		}
	}
}
