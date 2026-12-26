package config

import (
	"flag"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
)

func TestMCPExtraToolPrecedence(t *testing.T) {
	path := filepath.Join(t.TempDir(), "owlmail.yaml")
	if err := os.WriteFile(path, []byte("mcp-extra-tools: 'check_email, get_attachment'\n"), 0600); err != nil {
		t.Fatal(err)
	}
	defaults, err := LoadConfigFile(path)
	if err != nil || defaults.MCPExtraTools != "check_email, get_attachment" || defaults.MCPEnabled {
		t.Fatalf("file did not set only the list: %v", err)
	}
	t.Setenv("OWLMAIL_MCP_EXTRA_TOOLS", "mark_email_read")
	for _, tc := range []struct {
		args []string
		want string
	}{
		{nil, "mark_email_read"},
		{[]string{"-mcp-extra-tools", "get_attachment"}, "get_attachment"},
		{[]string{"-mcp-extra-tools="}, ""},
	} {
		fs := flag.NewFlagSet("test", flag.ContinueOnError)
		refs := DefineFlagsWithDefaults(fs, defaults)
		if err := fs.Parse(tc.args); err != nil {
			t.Fatal(err)
		}
		if got := ResolveConfig(fs, refs); got.MCPExtraTools != tc.want || got.MCPEnabled {
			t.Fatalf("args %q: tools %q, MCP enabled %v", tc.args, got.MCPExtraTools, got.MCPEnabled)
		}
	}
}

func TestMCPExtraToolPolicy(t *testing.T) {
	cfg := DefaultConfig()
	if tools, err := cfg.HTTPMCPExtraTools(); err != nil || len(tools) != 0 {
		t.Fatalf("default tools: %v, %v", tools, err)
	}
	cfg.MCPEnabled = true
	cfg.WebUser, cfg.WebPassword = "agent", "test"
	cfg.MCPExtraTools = "get_attachment, check_email,mark_email_read,delete_email"
	want := []string{"check_email", "delete_email", "get_attachment", "mark_email_read"}
	if names, err := cfg.HTTPMCPExtraTools(); err != nil || !slices.Equal(names, want) {
		t.Fatalf("requested tools: %v, %v", names, err)
	}
	for _, tc := range []struct {
		name   string
		change func(*Config)
		want   string
	}{
		{"disabled", func(c *Config) { c.MCPEnabled = false }, "mcp-enabled"},
		{"SMTP only", func(c *Config) { c.DisableWeb = true }, "disable-web"},
		{"no password", func(c *Config) { c.WebPassword = "" }, "explicit"},
		{"no user", func(c *Config) { c.WebUser = " " }, "explicit"},
		{"MCP wildcard", func(c *Config) { c.MCPAllowedOrigins = " * " }, "origin"},
		{"web wildcard", func(c *Config) { c.WebAllowedOrigins = "*" }, "origin"},
		{"wildcard", func(c *Config) { c.MCPExtraTools = "check_email,*" }, "wildcards"},
		{"unknown", func(c *Config) { c.MCPExtraTools = "delete_all" }, "unknown"},
		{"duplicate", func(c *Config) { c.MCPExtraTools = "check_email, check_email" }, "duplicate"},
		{"empty entry", func(c *Config) { c.MCPExtraTools = "get_attachment, " }, "empty"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			copy := *cfg
			tc.change(&copy)
			if err := ValidateConfig(&copy); err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("validation returned %v, want %q", err, tc.want)
			}
		})
	}
}
