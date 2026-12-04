package main

import (
	"strings"
	"testing"

	"github.com/soulteary/owlmail/internal/config"
)

func TestMultiuserWebStartupValidatesProxyAndClaimPolicy(t *testing.T) {
	for _, test := range []struct {
		name, want string
		change     func(*config.Config)
	}{
		{"missing trusted range", "trusted proxies", func(cfg *config.Config) { cfg.IdentityTrustedProxies = "" }},
		{"inconsistent claim policy", "invalid claim policy", func(cfg *config.Config) { cfg.ClaimPolicy = "unknown" }},
	} {
		t.Run(test.name, func(t *testing.T) {
			cfg := multiuserComponentConfig(t)
			cfg.SMTPPort, cfg.WebPort = 0, 0
			server, err := createMailServer(cfg)
			if err != nil {
				t.Fatal(err)
			}
			t.Cleanup(func() { _ = server.Close() })
			test.change(cfg)
			web, err := startAPIServer(server, cfg)
			if web != nil || err == nil || !strings.Contains(err.Error(), test.want) {
				t.Fatalf("web startup = %v, %v, want %q", web != nil, err, test.want)
			}
			if server.MailboxControl() == nil {
				t.Fatal("failed web startup lost mailbox authority")
			}
		})
	}
}

func TestMCPWebBaseURLFallsBackToLocalConnectableHost(t *testing.T) {
	for _, test := range []struct {
		host string
		want string
	}{
		{"[::]", "https://localhost:8443/mail"},
		{"[::1]", "https://[::1]:8443/mail"},
		{"", "https://localhost:8443/mail"},
	} {
		cfg := config.DefaultConfig()
		cfg.WebHost, cfg.WebPort, cfg.BasePathname = test.host, 8443, "/mail"
		cfg.HTTPSEnabled = true
		got, err := mcpWebBaseURL(cfg)
		if err != nil || got != test.want {
			t.Fatalf("base URL on %q = %q, %v; want %q", test.host, got, err, test.want)
		}
	}
}
