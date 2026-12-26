package mcpserver

import (
	"context"
	"fmt"
	"net/http"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
	"github.com/soulteary/owlmail/internal/api"
	"github.com/soulteary/owlmail/internal/config"
	"github.com/soulteary/owlmail/internal/mailserver"
)

// These test-only tools echo their own name. No mailbox mutation is needed to
// test discovery, dispatch, or the distinction between read and write hints.
func registerProbe(server *mcp.Server, tool *mcp.Tool, _ *mailserver.MailServer) {
	mcp.AddTool(server, tool, func(context.Context, *mcp.CallToolRequest, struct{}) (*mcp.CallToolResult, emailIDInput, error) {
		return nil, emailIDInput{ID: tool.Name}, nil
	})
}

func TestHTTPExtraToolSelection(t *testing.T) {
	available := map[string]extraTool{
		"check_email":     {register: registerProbe, readOnly: true, idempotent: true},
		"mark_email_read": {register: registerProbe, idempotent: true},
		"delete_email":    {register: registerProbe, destructive: true},
	}
	cfg := config.DefaultConfig()
	cfg.MCPEnabled, cfg.WebUser, cfg.WebPassword = true, "agent", "test"
	cfg.MCPExtraTools = "check_email,get_attachment"
	if extras, err := resolveExtraTools(cfg, available); err == nil || len(extras.names) != 0 {
		t.Fatal("a selection with a missing handler must fail as a whole")
	}

	for _, selected := range []string{"check_email", "delete_email,mark_email_read", ""} {
		t.Run("selected="+selected, func(t *testing.T) {
			cfg.MCPExtraTools = selected
			extras, err := resolveExtraTools(cfg, available)
			if err != nil {
				t.Fatal(err)
			}
			mailbox := newTestMailbox(t)
			service, err := New(mailbox, Options{ExtraTools: extras, SessionTimeout: time.Minute, ShutdownTimeout: time.Second})
			if err != nil {
				t.Fatal(err)
			}
			t.Cleanup(func() { _ = service.Close() })
			if selected != "" {
				if err := service.RunStdio(t.Context()); err == nil || !strings.Contains(err.Error(), "HTTP") {
					t.Fatal("stdio accepted an HTTP-only selection")
				}
			}
			endpoint := serveProtectedTestMCP(t, mailbox, service, cfg)
			for _, connect := range []func(*testing.T, string) *mcp.ClientSession{connectModernTestClient, connectTestClient} {
				session := connect(t, endpoint)
				t.Cleanup(func() { _ = session.Close() })
				result, err := session.ListTools(t.Context(), nil)
				if err != nil || len(result.Tools) != 7+len(extras.names) {
					t.Fatalf("list tools: %v, %v", result, err)
				}
				for name, spec := range available {
					enabled := slices.Contains(strings.Split(selected, ","), name)
					index := slices.IndexFunc(result.Tools, func(tool *mcp.Tool) bool { return tool.Name == name })
					if (index >= 0) != enabled || strings.Contains(session.InitializeResult().Instructions, name) != enabled {
						t.Fatalf("discovery does not match selection for %q", name)
					}
					if !enabled {
						rejected, err := session.CallTool(t.Context(), &mcp.CallToolParams{Name: name, Arguments: struct{}{}})
						if err == nil || !strings.Contains(err.Error(), "not enabled") {
							t.Fatalf("expected permission denial for %q, got %+v, %v", name, rejected, err)
						}
						continue
					}
					a := result.Tools[index].Annotations
					if a == nil || a.ReadOnlyHint != spec.readOnly || a.IdempotentHint != spec.idempotent || a.DestructiveHint == nil || *a.DestructiveHint != spec.destructive {
						t.Fatalf("incorrect annotations for %q: %+v", name, a)
					}
					var echo emailIDInput
					callTool(t, session, name, map[string]any{}, &echo)
					if echo.ID != name {
						t.Fatalf("wrong tool called: %q", echo.ID)
					}
				}
			}
		})
	}
}

// Exercise both protocol handlers through the actual Web auth, origin and
// prefix middleware, including when the selected list is empty after restart.
func serveProtectedTestMCP(t *testing.T, mailbox *mailserver.MailServer, service *Service, cfg *config.Config) string {
	t.Helper()
	// Load pending relay jobs for deletion checks, but never start delivery.
	web := api.NewAPIWithHTTPSDeferredRecovery(mailbox, 0, "127.0.0.1", cfg.WebUser, cfg.WebPassword, false, "", "")
	if err := web.SetBasePathname("/inbox"); err != nil {
		t.Fatal(err)
	}
	if err := web.SetMCPHandler(service); err != nil {
		t.Fatal(err)
	}
	ready := make(chan struct{})
	done := make(chan error, 1)
	go func() { done <- web.StartWithReady(func() { close(ready) }) }()
	select {
	case err := <-done:
		t.Fatalf("HTTP startup failed: %v", err)
	case <-ready:
	case <-time.After(5 * time.Second):
		_ = web.Close()
		t.Fatal("HTTP startup timeout")
	}
	t.Cleanup(func() {
		if err := web.Close(); err != nil {
			t.Errorf("HTTP close: %v", err)
		}
		select {
		case err := <-done:
			if err != nil {
				t.Errorf("HTTP shutdown: %v", err)
			}
		case <-time.After(5 * time.Second):
			t.Error("HTTP shutdown timeout")
		}
	})
	address := fmt.Sprintf("127.0.0.1:%d/inbox/mcp", web.GetPort())
	client := newTestHTTPClient(t)
	client.Timeout = 5 * time.Second
	for _, status := range []int{http.StatusUnauthorized, http.StatusForbidden} {
		req, err := http.NewRequestWithContext(t.Context(), http.MethodPost, "http://"+address, nil)
		if err != nil {
			t.Fatal(err)
		}
		if status == http.StatusForbidden {
			req.SetBasicAuth(cfg.WebUser, cfg.WebPassword)
			req.Header.Set("Origin", "https://unlisted.example.test")
		}
		resp, err := client.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		_ = resp.Body.Close()
		if resp.StatusCode != status {
			t.Fatalf("HTTP guard returned %d, want %d", resp.StatusCode, status)
		}
	}
	return "http://" + cfg.WebUser + ":" + cfg.WebPassword + "@" + address
}

func TestMCPExtraToolsRejectObserverAndOwnedStorage(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.MCPEnabled, cfg.WebUser, cfg.WebPassword, cfg.MCPExtraTools = true, "agent", "test", "mark_email_read,delete_email"
	extras, err := ResolveExtraTools(cfg)
	if err != nil {
		t.Fatal(err)
	}
	for _, opts := range []mailserver.ServerOptions{{ReadOnly: true}, {RequireOwnership: true}} {
		mailbox, err := mailserver.NewMailServerWithOptions(0, "localhost", t.TempDir(), opts)
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { _ = mailbox.Close() })
		if service, err := New(mailbox, Options{ExtraTools: extras, SessionTimeout: time.Minute, ShutdownTimeout: time.Second}); err == nil {
			_ = service.Close()
			t.Fatal("optional tools accepted for an ineligible mailbox")
		}
	}
}
