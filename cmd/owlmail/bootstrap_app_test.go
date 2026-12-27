package main

import (
	"context"
	"errors"
	"io"
	"net"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
	"github.com/soulteary/owlmail/internal/common"
	"github.com/soulteary/owlmail/internal/config"
	"github.com/soulteary/owlmail/internal/mailserver"
)

func TestMCPStdioStartsReadOnlyMailboxAndStopsAtEOF(t *testing.T) {
	t.Setenv("OWLMAIL_MCP_EXTRA_TOOLS", "delete_email")
	t.Setenv("OWLMAIL_MCP_CLIENTS_FILE", filepath.Join(t.TempDir(), "missing.json"))
	loggerEventTestMu.Lock()
	defer loggerEventTestMu.Unlock()
	dir := t.TempDir()
	cfg := config.DefaultConfig()
	cfg.SMTPPort, cfg.MailDir = 0, dir
	mail, err := createMailServer(cfg)
	if err != nil {
		t.Fatal(err)
	}
	if err := mail.Close(); err != nil {
		t.Fatal(err)
	}
	modified, err := os.ReadDir(dir)
	if err != nil {
		t.Fatal(err)
	}
	stdin, err := os.Open(os.DevNull)
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = stdin.Close() }()
	previousStdin := os.Stdin
	os.Stdin = stdin
	defer func() { os.Stdin = previousStdin }()
	ctx, cancel := context.WithTimeout(t.Context(), 3*time.Second)
	defer cancel()
	defer common.InitLogger(common.LogLevelNormal)
	err = runMCPStdio(ctx, []string{"-mail-directory", dir}, os.Stderr)
	if err != nil && !errors.Is(err, io.EOF) {
		t.Fatalf("read-only bridge on EOF: %v", err)
	}
	after, err := os.ReadDir(dir)
	if err != nil || len(after) != len(modified) {
		t.Fatalf("read-only bridge changed mailbox directory: before %d, after %d, %v", len(modified), len(after), err)
	}
}

func TestApplicationMCPConfigValidationAtHTTPStartup(t *testing.T) {
	for _, tc := range []struct {
		name   string
		change func(*config.Config)
		want   string
	}{
		{"bad session timeout", func(c *config.Config) { c.MCPSessionTimeout = "0s" }, "invalid MCP session timeout"},
		{"bad shutdown timeout", func(c *config.Config) { c.MCPShutdownTimeout = "never" }, "invalid MCP shutdown timeout"},
		{"bad external URL", func(c *config.Config) { c.WebExternalURL = "mailto:feeds@example.test" }, "external"},
		{"bad origin", func(c *config.Config) { c.MCPAllowedOrigins = "not an origin" }, "origin"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			cfg := config.DefaultConfig()
			cfg.SMTPPort, cfg.WebPort, cfg.MailDir = 0, 0, t.TempDir()
			cfg.MCPEnabled = true
			tc.change(cfg)
			mail, err := createMailServer(cfg)
			if err != nil {
				t.Fatal(err)
			}
			t.Cleanup(func() { _ = mail.Close() })
			api, err := startAPIServer(mail, cfg)
			if api != nil || err == nil || !strings.Contains(strings.ToLower(err.Error()), strings.ToLower(tc.want)) {
				t.Fatalf("invalid setup: api=%v, err=%v, want %s", api != nil, err, tc.want)
			}
		})
	}
}

func TestApplicationStartsMCPUnderConfiguredBasePath(t *testing.T) {
	loggerEventTestMu.Lock()
	defer loggerEventTestMu.Unlock()
	cfg := config.DefaultConfig()
	cfg.SMTPPort, cfg.WebPort, cfg.MailDir = 0, 0, t.TempDir()
	cfg.SMTPHost, cfg.WebHost = "127.0.0.1", "127.0.0.1"
	cfg.ListenInfoFile = filepath.Join(t.TempDir(), "listen.json")
	cfg.BasePathname = "/inbox"
	cfg.MCPEnabled = true
	cfg.MCPAllowedOrigins = "https://client.example.test"
	cfg.WebAllowedOrigins = "https://app.example.test"
	cfg.MailDevRESTCompat, cfg.MailCatcherRESTCompat = true, true
	server, err := createMailServer(cfg)
	if err != nil {
		t.Fatal(err)
	}
	result := make(chan error, 1)
	go func() { result <- startServers(server, cfg) }()
	defer finishMCPStartupTest(t, server, result)

	ctx, cancel := context.WithTimeout(t.Context(), 5*time.Second)
	defer cancel()
	info, err := waitForMCPListenInfo(ctx, cfg.ListenInfoFile)
	if err != nil || info.Web == nil || info.Web.Port == 0 {
		t.Fatalf("MCP listener: info = %+v, error = %v", info, err)
	}
	endpoint := "http://" + net.JoinHostPort(info.Web.Host, strconv.Itoa(info.Web.Port)) + cfg.BasePathname + "/mcp"
	client := mcp.NewClient(&mcp.Implementation{Name: "owlmail-startup-test", Version: "1"}, nil)
	session, err := client.Connect(ctx, &mcp.StreamableClientTransport{
		Endpoint: endpoint, DisableStandaloneSSE: true,
	}, nil)
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = session.Close() }()
	tools, err := session.ListTools(ctx, nil)
	if err != nil {
		t.Fatal(err)
	}
	names := make([]string, 0, len(tools.Tools))
	for _, tool := range tools.Tools {
		names = append(names, tool.Name)
	}
	if !slices.Contains(names, "list_emails") || !slices.Contains(names, "get_email") || slices.Contains(names, "delete_email") {
		t.Fatalf("unexpected tool catalog: %v", names)
	}
}

func waitForMCPListenInfo(ctx context.Context, file string) (listenInfo, error) {
	poll := time.NewTicker(10 * time.Millisecond)
	defer poll.Stop()
	for {
		info, err := readListenInfo(file)
		if err == nil {
			return info, nil
		}
		select {
		case <-ctx.Done():
			return listenInfo{}, errors.Join(ctx.Err(), err)
		case <-poll.C:
		}
	}
}

func finishMCPStartupTest(t *testing.T, server *mailserver.MailServer, result <-chan error) {
	t.Helper()
	if err := server.Close(); err != nil {
		t.Error(err)
	}
	select {
	case err := <-result:
		if err != nil {
			t.Errorf("server lifetime: %v", err)
		}
	case <-time.After(5 * time.Second):
		t.Error("server lifetime did not end after closing the mailbox")
	}
}
