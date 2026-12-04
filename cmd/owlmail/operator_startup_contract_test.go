package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/config"
	"github.com/soulteary/owlmail/internal/mailserver"
)

func TestMainPropagatesSubcommandAndConfigurationExitCodes(t *testing.T) {
	if os.Getenv("OWLMAIL_TEST_STARTUP_SUBPROCESS") == "1" {
		for at, arg := range os.Args {
			if arg == "--" {
				os.Args = append([]string{"owlmail"}, os.Args[at+1:]...)
				flag.CommandLine = flag.NewFlagSet("owlmail", flag.ContinueOnError)
				main()
				return
			}
		}
		t.Fatal("missing fixture command separator")
	}
	self, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		name string
		args []string
		code int
		want string
	}{
		{"subcommand help", []string{"mcp-stdio", "-help"}, 0, "Usage of mcp-stdio"},
		{"subcommand failure", []string{"mcp-stdio", "-mail-directory="}, 1, "mcp-stdio requires -mail-directory"},
		{"startup configuration failure", []string{"unexpected-position"}, 1, "Failed to parse configuration"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			args := append([]string{"-test.run=^TestMainPropagatesSubcommandAndConfigurationExitCodes$", "--"}, tc.args...)
			ctx, cancel := context.WithTimeout(t.Context(), 5*time.Second)
			defer cancel()
			command := exec.CommandContext(ctx, self, args...)
			command.Env = append(os.Environ(), "OWLMAIL_TEST_STARTUP_SUBPROCESS=1", "OWLMAIL_CONFIG_FILE=", "OWLMAIL_MAIL_DIR=", "GORACE=atexit_sleep_ms=0")
			output, err := command.CombinedOutput()
			var exitErr *exec.ExitError
			if tc.code == 0 && err != nil || tc.code != 0 && (!errors.As(err, &exitErr) || exitErr.ExitCode() != tc.code) {
				t.Fatalf("command exit = %v; want %d\n%s", err, tc.code, output)
			}
			if !strings.Contains(string(output), tc.want) {
				t.Fatalf("command output missing %q:\n%s", tc.want, output)
			}
		})
	}
}

func TestStartupMailboxIndexPersistsAQueryableRecord(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.MailDir = t.TempDir()
	cfg.MailIndexPath = filepath.Join(t.TempDir(), "index.sqlite")
	index, err := setupMailboxIndex(cfg)
	if err != nil || index == nil {
		t.Fatalf("setupMailboxIndex = %v, %v", index, err)
	}
	if err := index.Upsert(mailserver.IndexedEmail{ID: "fixture-mail", MessageTime: time.Now()}); err != nil {
		_ = index.Close()
		t.Fatal(err)
	}
	if err := index.Close(); err != nil {
		t.Fatal(err)
	}
	index, err = setupMailboxIndex(cfg)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = index.Close() })
	rows, total, err := index.Query(mailserver.EmailQuery{Limit: 10})
	if err != nil || total != 1 || len(rows) != 1 || rows[0].ID != "fixture-mail" {
		t.Fatalf("reopened index = %+v, total=%d, error=%v", rows, total, err)
	}

}

func TestStartupMailboxIndexPreservesRejectedNonDatabaseFile(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.MailDir = t.TempDir()
	cfg.MailIndexPath = filepath.Join(t.TempDir(), "invalid.sqlite")
	const original = "operator record, not a SQLite database"
	if err := os.WriteFile(cfg.MailIndexPath, []byte(original), 0600); err != nil {
		t.Fatal(err)
	}
	if rejected, err := setupMailboxIndex(cfg); rejected != nil || err == nil || !strings.Contains(err.Error(), "open SQLite mailbox index") {
		t.Fatalf("invalid index = %v, %v", rejected, err)
	}
	if data, err := os.ReadFile(cfg.MailIndexPath); err != nil || string(data) != original {
		t.Fatalf("startup modified the rejected file: %q, %v", data, err)
	}
}

func TestHealthProbeRejectsListenerRecordsFromAnotherConfiguration(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.MailDir, cfg.ListenInfoFile = t.TempDir(), filepath.Join(t.TempDir(), "listener.json")
	cfg.SMTPHost, cfg.WebHost, cfg.SMTPPort, cfg.WebPort = "127.0.0.1", "127.0.0.1", 0, 0
	cleanup, err := prepareListenInfo(cfg.ListenInfoFile)
	if err != nil {
		t.Fatal(err)
	}
	defer cleanup()
	info := listenInfo{
		Version: 1, PID: os.Getpid(), Owner: listenInfoOwner, CreatedAt: time.Now(),
		SMTPBindHost: cfg.SMTPHost, WebBindHost: cfg.WebHost, MailDirectory: cfg.MailDir,
		SMTP: mailserver.ListenerAddress{Host: cfg.SMTPHost, Port: 2525},
		Web:  &mailserver.ListenerAddress{Host: cfg.WebHost, Port: 8081},
	}
	write := func(info listenInfo) {
		t.Helper()
		data, err := json.Marshal(info)
		if err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(cfg.ListenInfoFile, data, 0600); err != nil {
			t.Fatal(err)
		}
	}
	write(info)
	for _, tc := range []struct {
		name   string
		change func(*config.Config)
		want   string
	}{
		{"different base path", func(cfg *config.Config) { cfg.BasePathname = "/other" }, "probe configuration"},
		{"different listener host", func(cfg *config.Config) { cfg.WebHost = "127.0.0.2" }, "configured bind hosts"},
		{"different storage directory", func(cfg *config.Config) { cfg.MailDir = t.TempDir() }, "mail directory"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			candidate := *cfg
			tc.change(&candidate)
			if resolved, err := resolveProbeListenerPorts(&candidate); resolved != nil || err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("resolve mismatched probe = %v, %v; want %q", resolved, err, tc.want)
			}
		})
	}
	cfg.DisableWeb, cfg.MailDir = true, ""
	info.DisableWeb, info.Web = true, nil
	write(info)
	resolved, err := resolveProbeListenerPorts(cfg)
	if err != nil || resolved.SMTPPort != info.SMTP.Port || resolved.MailDir != info.MailDirectory {
		t.Fatalf("resolve SMTP-only probe = %+v, %v", resolved, err)
	}
}

func TestConfiguredExternalOriginIsIncludedInBothHTTPGuards(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.WebExternalURL = "https://mail.example.test"
	cfg.WebAllowedOrigins = "https://web-client.example.test"
	cfg.MCPAllowedOrigins = "https://mcp-client.example.test"
	for _, guard := range []struct {
		name, client string
		allowed      func(*config.Config) ([]string, error)
	}{
		{"web", cfg.WebAllowedOrigins, webAllowedOrigins},
		{"mcp", cfg.MCPAllowedOrigins, mcpAllowedOrigins},
	} {
		t.Run(guard.name, func(t *testing.T) {
			origins, err := guard.allowed(cfg)
			if err != nil || !slices.Equal(origins, []string{guard.client, cfg.WebExternalURL}) {
				t.Fatalf("accepted origins = %v, %v", origins, err)
			}
		})
	}
}
