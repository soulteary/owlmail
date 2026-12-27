package config

import (
	"fmt"
	"slices"
	"strings"
)

// IsMCPExtraTool identifies reserved HTTP tool names. A recognized name alone
// grants no access. The running build must also provide an implementation.
func IsMCPExtraTool(name string) bool {
	switch name {
	case "get_attachment", "check_email", "mark_email_read", "delete_email":
		return true
	}
	return false
}

// HTTPMCPExtraTools validates the operator's explicit allowlist before Web
// credentials can be completed with a generated password or default username.
func (cfg *Config) HTTPMCPExtraTools() ([]string, error) {
	if cfg.MCPExtraTools == "" && cfg.MCPClientsFile == "" {
		return nil, nil
	}
	option := "mcp-extra-tools"
	if cfg.MCPClientsFile != "" {
		option = "mcp-clients-file"
	}
	if cfg.Mode != "" && cfg.Mode != "standalone" {
		return nil, fmt.Errorf("%s requires standalone mode", option)
	}
	if !cfg.MCPEnabled || cfg.DisableWeb {
		return nil, fmt.Errorf("%s requires -mcp-enabled and the Web listener", option)
	}
	var names []string
	if cfg.MCPExtraTools != "" {
		for item := range strings.SplitSeq(cfg.MCPExtraTools, ",") {
			name := strings.TrimSpace(item)
			switch {
			case name == "":
				return nil, fmt.Errorf("mcp-extra-tools contains an empty name")
			case strings.Contains(name, "*"):
				return nil, fmt.Errorf("mcp-extra-tools does not allow wildcards")
			case !IsMCPExtraTool(name):
				return nil, fmt.Errorf("mcp-extra-tools contains unknown tool %q", name)
			case slices.Contains(names, name):
				return nil, fmt.Errorf("mcp-extra-tools contains duplicate tool %q", name)
			}
			names = append(names, name)
		}
	}
	if strings.TrimSpace(cfg.WebUser) == "" || strings.TrimSpace(cfg.WebPassword) == "" {
		return nil, fmt.Errorf("%s requires an explicit -web-user and -web-password", option)
	}
	origins, err := ParseMCPAllowedOrigins(cfg.MCPAllowedOrigins)
	if err != nil {
		return nil, err
	}
	webOrigins, err := ParseWebAllowedOrigins(cfg.WebAllowedOrigins)
	if err != nil {
		return nil, err
	}
	if slices.Contains(origins, MCPAllowAnyOrigin) || slices.Contains(webOrigins, WebAllowAnyOrigin) {
		return nil, fmt.Errorf("%s requires browser origin checks for both MCP and Web", option)
	}
	slices.Sort(names)
	return names, nil
}
