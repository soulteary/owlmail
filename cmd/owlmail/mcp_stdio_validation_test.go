package main

import (
	"bytes"
	"strings"
	"testing"

	"github.com/soulteary/owlmail/internal/config"
)

func TestMCPStdioValidatesOnlyItsActiveConfiguration(t *testing.T) {
	if err := validateMCPStdioConfig(nil); err == nil || !strings.Contains(err.Error(), "cannot be nil") {
		t.Fatalf("missing config: %v", err)
	}
	for _, tc := range []struct {
		name, want string
		change     func(*config.Config)
	}{
		{"unsupported mode", "standalone mode", func(c *config.Config) { c.Mode = "multiuser" }},
		{"invalid log level", "log", func(c *config.Config) { c.LogLevel = "unknown" }},
		{"invalid base path", "base", func(c *config.Config) { c.BasePathname = "/mail?query=value" }},
		{"invalid external URL", "http", func(c *config.Config) { c.WebExternalURL = "ftp://localhost/mail" }},
		{"invalid external scheme", "must be http or https", func(c *config.Config) { c.WebExternalScheme = "ftp" }},
		{"invalid web port", "Web port", func(c *config.Config) { c.WebPort = 65536 }},
		{"invalid session timeout", "MCP session timeout", func(c *config.Config) { c.MCPSessionTimeout = "no-timeout" }},
		{"invalid shutdown timeout", "MCP shutdown timeout", func(c *config.Config) { c.MCPShutdownTimeout = "0s" }},
	} {
		t.Run(tc.name, func(t *testing.T) {
			cfg := config.DefaultConfig()
			tc.change(cfg)
			if err := validateMCPStdioConfig(cfg); err == nil || !strings.Contains(strings.ToLower(err.Error()), strings.ToLower(tc.want)) {
				t.Fatalf("validate returned %v, want %q", err, tc.want)
			}
		})
	}
}

func TestMCPStdioCommandReportsInvalidFlagsAndMode(t *testing.T) {
	for _, tc := range []struct {
		args []string
		want string
	}{
		{[]string{"-unsupported-option"}, "flag provided but not defined"},
		{[]string{"-mode", "multiuser"}, "standalone mode"},
		{[]string{"-mcp-extra-tools", "check_email"}, "only for HTTP"},
	} {
		var stdout, stderr bytes.Buffer
		code, handled := runSubcommand(append([]string{"mcp-stdio"}, tc.args...), strings.NewReader(""), &stdout, &stderr)
		if !handled || code != 1 || stdout.Len() != 0 || !strings.Contains(stderr.String(), tc.want) {
			t.Fatalf("stdio command = %d, handled=%v, stdout=%q, stderr=%q", code, handled, stdout.String(), stderr.String())
		}
	}
}
