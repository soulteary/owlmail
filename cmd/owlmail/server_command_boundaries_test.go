package main

import (
	"errors"
	"flag"
	"io"
	"net"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/soulteary/owlmail/internal/common"
	"github.com/soulteary/owlmail/internal/config"
)

func TestServerCommandReportsStartupStage(t *testing.T) {
	for _, tc := range []struct {
		name, arg, want string
	}{
		{"invalid log format", "--log-format=invalid", "Failed to initialize application"},
		{"invalid smtp timeout", "--smtp-write-timeout=invalid", "Failed to create mail server"},
		{"unreserved discovery path", "", "Failed to start servers: reserve listen-info-file"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			originalArgs, originalFlags := os.Args, flag.CommandLine
			originalHandler := common.GetErrorHandler()
			t.Cleanup(func() {
				os.Args, flag.CommandLine = originalArgs, originalFlags
				common.SetErrorHandler(originalHandler)
			})
			t.Setenv("OWLMAIL_CONFIG_FILE", "")
			handler := &common.TestErrorHandler{}
			common.SetErrorHandler(handler)
			dir := t.TempDir()
			args := []string{"owlmail", "--disable-web", "--ip=127.0.0.1", "--smtp=0", "--mail-directory=" + dir}
			if tc.arg != "" {
				args = append(args, tc.arg)
			} else {
				args = append(args, "--listen-info-file="+filepath.Join(dir, "missing", "listen.json"))
			}
			os.Args = args
			flag.CommandLine = flag.NewFlagSet("owlmail", flag.ContinueOnError)
			flag.CommandLine.SetOutput(io.Discard)
			main()
			if handler.LastError == nil || !strings.Contains(handler.LastError.Error(), tc.want) {
				t.Fatalf("command reported %v, want %q", handler.LastError, tc.want)
			}
		})
	}
}

func TestAPIStartupRejectsInvalidDependencies(t *testing.T) {
	for _, tc := range []struct {
		name, want string
		edit       func(*config.Config)
	}{
		{"external URL", "external URL", func(c *config.Config) { c.WebExternalURL = "http://[]" }},
		{"MCP session timeout", "session timeout", func(c *config.Config) { c.MCPEnabled, c.MCPSessionTimeout = true, "0s" }},
		{"MCP shutdown timeout", "shutdown timeout", func(c *config.Config) { c.MCPEnabled, c.MCPShutdownTimeout = true, "0s" }},
		{"MCP origins", "origin", func(c *config.Config) { c.MCPEnabled, c.MCPAllowedOrigins = true, "not an origin" }},
		{"discovery path is not reserved", "not reserved", func(c *config.Config) {
			c.ListenInfoFile = filepath.Join(c.MailDir, "listen.json")
		}},
		{"SMTP only discovery path is not reserved", "not reserved", func(c *config.Config) {
			c.DisableWeb = true
			c.ListenInfoFile = filepath.Join(c.MailDir, "listen.json")
		}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			cfg := config.DefaultConfig()
			cfg.SMTPHost, cfg.WebHost = "127.0.0.1", "127.0.0.1"
			cfg.SMTPPort, cfg.WebPort, cfg.MailDir = 0, 0, t.TempDir()
			server, err := createMailServer(cfg)
			if err != nil {
				t.Fatal(err)
			}
			t.Cleanup(func() { _ = server.Close() })
			tc.edit(cfg)
			got, err := startAPIServer(server, cfg)
			if got != nil || err == nil || !strings.Contains(strings.ToLower(err.Error()), strings.ToLower(tc.want)) {
				t.Fatalf("API startup returned server=%t err=%v, want %q", got != nil, err, tc.want)
			}
		})
	}
}

func TestAPIBindErrorPreservesAddressConflict(t *testing.T) {
	taken, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = taken.Close() }()
	cfg := config.DefaultConfig()
	cfg.SMTPPort, cfg.WebPort, cfg.MailDir = 0, taken.Addr().(*net.TCPAddr).Port, t.TempDir()
	cfg.WebHost = "127.0.0.1"
	server, err := createMailServer(cfg)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = server.Close() })
	got, err := startAPIServer(server, cfg)
	var opErr *net.OpError
	if got != nil || !errors.As(err, &opErr) || opErr.Op != "listen" {
		t.Fatalf("API startup returned server=%t err=%v", got != nil, err)
	}
}
