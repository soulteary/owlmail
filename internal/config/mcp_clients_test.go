package config

import (
	"crypto/sha256"
	"flag"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestMCPClientFilePrecedence(t *testing.T) {
	t.Setenv("OWLMAIL_MCP_CLIENTS_FILE", "")
	file := filepath.Join(t.TempDir(), "config.yaml")
	if err := os.WriteFile(file, []byte("mcp-clients-file: file.json\n"), 0600); err != nil {
		t.Fatal(err)
	}
	defaults, err := LoadConfigFile(file)
	if err != nil || defaults.MCPClientsFile != "file.json" || defaults.MCPEnabled {
		t.Fatalf("unexpected file defaults: %v", err)
	}
	t.Setenv("OWLMAIL_MCP_CLIENTS_FILE", "env.json")
	for _, tc := range []struct {
		args []string
		want string
	}{{nil, "env.json"}, {[]string{"-mcp-clients-file", "flag.json"}, "flag.json"}} {
		fs := flag.NewFlagSet("test", flag.ContinueOnError)
		refs := DefineFlagsWithDefaults(fs, defaults)
		if err := fs.Parse(tc.args); err != nil {
			t.Fatal(err)
		}
		if got := ResolveConfig(fs, refs); got.MCPClientsFile != tc.want || got.MCPEnabled {
			t.Errorf("resolved path %q, want %q without enabling MCP", got.MCPClientsFile, tc.want)
		}
	}
}

func TestMCPClientPolicy(t *testing.T) {
	cfg := DefaultConfig()
	cfg.MCPEnabled = true
	cfg.WebUser, cfg.WebPassword = "web", "web-password"
	cfg.MCPClientsFile = filepath.Join(t.TempDir(), "clients.json")
	record := func(id, token, tools string) string {
		return fmt.Sprintf(`{"id":%q,"token_sha256":"%x","tools":[%s]}`, id, sha256.Sum256([]byte(token)), tools)
	}
	doc := func(records ...string) string { return `{"clients":[` + strings.Join(records, ",") + `]}` }
	save := func(data string) {
		t.Helper()
		if err := os.WriteFile(cfg.MCPClientsFile, []byte(data), 0600); err != nil {
			t.Fatal(err)
		}
	}
	token := "omcp_" + strings.Repeat("a", 64)
	reader := record("read-only", token, `"list_emails","search_emails","get_email","get_latest_email","wait_for_email","list_attachments","get_email_source"`)
	writer := record("writer", "omcp_"+strings.Repeat("b", 64), `"mark_email_read"`)
	if err := ValidateWebMode(cfg); err == nil {
		t.Fatal("missing policy accepted")
	}
	save(doc(reader))
	if err := ValidateWebMode(cfg); err != nil {
		t.Fatalf("base-only client: %v", err)
	}
	for _, test := range []struct {
		name   string
		change func(*Config)
	}{
		{"MCP off", func(c *Config) { c.MCPEnabled = false }},
		{"SMTP only", func(c *Config) { c.DisableWeb = true }},
		{"multiuser", func(c *Config) { c.Mode = "multiuser" }},
		{"client token as Web password", func(c *Config) { c.WebPassword = token }},
		{"unassigned token as Web password", func(c *Config) { c.WebPassword = "omcp_" + strings.Repeat("f", 64) }},
		{"missing Web username", func(c *Config) { c.WebUser = "" }},
		{"missing Web password", func(c *Config) { c.WebPassword = " " }},
		{"MCP wildcard", func(c *Config) { c.MCPAllowedOrigins = "*" }},
		{"Web wildcard", func(c *Config) { c.WebAllowedOrigins = "*" }},
		{"directory", func(c *Config) { c.MCPClientsFile = filepath.Dir(c.MCPClientsFile) }},
	} {
		other := *cfg
		test.change(&other)
		if err := ValidateWebMode(&other); err == nil {
			t.Errorf("%s accepted", test.name)
		}
	}
	ordinary := *cfg
	ordinary.WebPassword = strings.Repeat("a", 64)
	if err := ValidateWebMode(&ordinary); err != nil {
		t.Fatalf("ordinary high-entropy Web password rejected: %v", err)
	}
	hash := fmt.Sprintf("%x", sha256.Sum256([]byte(token)))
	for name, data := range map[string]string{
		"invalid":          "{",
		"empty":            doc(),
		"too many":         doc(strings.Repeat(reader+",", maxMCPClients) + reader),
		"unknown field":    strings.Replace(doc(reader), `"tools":`, `"plaintext_token":"do-not-log","tools":`, 1),
		"duplicate field":  strings.Replace(doc(reader), `"tools":`, `"tools":["delete_email"],"tools":`, 1),
		"case":             strings.Replace(doc(reader), "token_sha256", "TOKEN_SHA256", 1),
		"empty id":         doc(record("", token, `"get_email"`)),
		"control in id":    doc(record("bad\nid", token, `"get_email"`)),
		"duplicate id":     doc(reader, record("read-only", "other", `"get_email"`)),
		"duplicate hash":   doc(reader, record("reader2", token, `"get_email"`)),
		"nonhex digest":    strings.Replace(doc(reader), hash, strings.Repeat("g", 64), 1),
		"uppercase digest": strings.Replace(doc(reader), hash, strings.ToUpper(hash), 1),
		"empty tools":      doc(record("reader", token, "")),
		"wildcard":         doc(record("reader", token, `"*"`)),
		"unknown tool":     doc(record("reader", token, `"do-not-log"`)),
		"duplicate tool":   doc(record("reader", token, `"get_email","get_email"`)),
		"not enabled":      doc(reader, writer),
		"trailing":         doc(reader) + "{}",
		"oversize":         doc(reader) + strings.Repeat(" ", maxMCPPolicySize),
	} {
		save(data)
		_, clients, err := cfg.HTTPMCPPolicy()
		if err == nil || clients != nil || !strings.Contains(err.Error(), "mcp-clients-file") || strings.Contains(err.Error(), "do-not-log") || strings.Contains(err.Error(), hash) {
			t.Errorf("failed to reject %s cleanly", name)
		}
	}
	save(doc(reader, writer))
	cfg.MCPExtraTools = "mark_email_read,delete_email"
	names, clients, err := cfg.HTTPMCPPolicy()
	if err != nil || len(names) != 2 || len(clients) != 2 || len(clients[0].Tools) != 7 || !clients[1].Tools["mark_email_read"] || clients[1].Tools["delete_email"] {
		t.Fatalf("policy did not match the configured subsets: %v", err)
	}
}

func TestMCPClientTokenFormat(t *testing.T) {
	body := strings.Repeat("fa01", 16)
	if !IsMCPClientToken("omcp_" + body) {
		t.Fatal("valid MCP token not recognized")
	}
	for _, bad := range []string{body, "omcp_", "omcp_" + body[1:], "omcp_" + body + "0", "omcp_" + strings.ToUpper(body), "omcp_" + body + "\n", "OMCP_" + body} {
		if IsMCPClientToken(bad) {
			t.Fatal("invalid MCP token accepted")
		}
	}
}
