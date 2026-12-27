package mcpserver

import (
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
	"github.com/soulteary/owlmail/internal/config"
	"github.com/soulteary/owlmail/internal/mailserver"
)

type clientTokenTransport struct {
	next  http.RoundTripper
	token string
}

func (t clientTokenTransport) RoundTrip(r *http.Request) (*http.Response, error) {
	req := r.Clone(r.Context())
	req.Header.Set("Authorization", "Bearer "+t.token)
	return t.next.RoundTrip(req)
}

func connectMCPAgent(t *testing.T, endpoint, token, protocol string) *mcp.ClientSession {
	t.Helper()
	httpClient := newTestHTTPClient(t)
	httpClient.Transport = clientTokenTransport{next: httpClient.Transport, token: token}
	httpClient.Timeout = 10 * time.Second
	// Both agents deliberately identify with the same untrusted clientInfo.
	client := mcp.NewClient(&mcp.Implementation{Name: "agent", Version: "1"}, nil)
	session, err := client.Connect(t.Context(), &mcp.StreamableClientTransport{
		Endpoint: endpoint, HTTPClient: httpClient, DisableStandaloneSSE: true, MaxRetries: -1,
	}, &mcp.ClientSessionOptions{ProtocolVersion: protocol})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = session.Close() })
	if session.InitializeResult().ProtocolVersion != protocol {
		t.Fatalf("unexpected protocol %q", session.InitializeResult().ProtocolVersion)
	}
	return session
}

func newMCPPolicyService(t *testing.T) (*Service, *config.Config, string, string) {
	t.Helper()
	cfg := config.DefaultConfig()
	cfg.MCPEnabled = true
	cfg.WebUser, cfg.WebPassword = "web", "secret"
	cfg.MCPExtraTools = "check_email,mark_email_read,delete_email"
	cfg.MCPClientsFile = filepath.Join(t.TempDir(), "clients.json")
	a, b := "omcp_"+strings.Repeat("a", 64), "omcp_"+strings.Repeat("b", 64)
	file := fmt.Sprintf(`{"clients":[
	{"id":"watch","token_sha256":"%x","tools":["list_emails","wait_for_email"]},
	{"id":"review","token_sha256":"%x","tools":["get_email","mark_email_read","wait_for_email"]}
	]}`, sha256.Sum256([]byte(a)), sha256.Sum256([]byte(b)))
	if err := os.WriteFile(cfg.MCPClientsFile, []byte(file), 0600); err != nil {
		t.Fatal(err)
	}
	policy, err := ResolveExtraTools(cfg)
	if err != nil {
		t.Fatal(err)
	}
	service, err := New(newTestMailbox(t), Options{ExtraTools: policy, SessionTimeout: time.Minute, ShutdownTimeout: time.Second})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = service.Close() })
	if !service.UsesMCPClientAuth() || strings.Contains(policy.Description(), "review") || !strings.Contains(policy.Description(), "2 client") {
		t.Fatal("wrong policy")
	}
	if err := service.RunStdio(t.Context()); err == nil {
		t.Fatal("client policy unexpectedly usable on stdio")
	}
	return service, cfg, a, b
}

func TestMCPClientAuthorization(t *testing.T) {
	service, cfg, a, b := newMCPPolicyService(t)
	withBasic := serveProtectedTestMCP(t, service.mailbox, service, cfg)
	endpoint := strings.Replace(withBasic, cfg.WebUser+":"+cfg.WebPassword+"@", "", 1)
	rest := strings.TrimSuffix(endpoint, "/mcp") + "/api/v1/emails"
	for _, tc := range []struct {
		path, authorization, origin string
		status                      int
	}{
		{withBasic, "", "", 401},
		{endpoint, "Bearer omcp_" + strings.Repeat("c", 64), "", 401},
		{endpoint, "Bearer " + a, "https://unlisted.example.test", 403},
		{rest, "Bearer " + a, "", 401},
		{strings.Replace(rest, "http://", "http://web:secret@", 1), "", "", 200},
	} {
		req, err := http.NewRequestWithContext(t.Context(), http.MethodGet, tc.path, nil)
		if err != nil {
			t.Fatal(err)
		}
		if tc.authorization != "" {
			req.Header.Set("Authorization", tc.authorization)
		}
		if tc.origin != "" {
			req.Header.Set("Origin", tc.origin)
		}
		resp, err := newTestHTTPClient(t).Do(req)
		if err != nil {
			t.Fatal(err)
		}
		_ = resp.Body.Close()
		if resp.StatusCode != tc.status {
			t.Fatalf("HTTP status %d, want %d", resp.StatusCode, tc.status)
		}
	}
	for _, version := range []string{modernProtocolVersion, "2025-11-25"} {
		t.Run(version, func(t *testing.T) {
			watch := connectMCPAgent(t, endpoint, a, version)
			review := connectMCPAgent(t, endpoint, b, version)
			for _, tc := range []struct {
				s       *mcp.ClientSession
				want    []string
				prompts int
			}{
				{watch, []string{"list_emails", "wait_for_email"}, 1},
				{review, []string{"get_email", "mark_email_read", "wait_for_email"}, 3},
			} {
				list, err := tc.s.ListTools(t.Context(), nil)
				if err != nil {
					t.Fatal(err)
				}
				var got []string
				for _, tool := range list.Tools {
					got = append(got, tool.Name)
				}
				slices.Sort(got)
				if !slices.Equal(got, tc.want) {
					t.Fatalf("advertised tools %v, want %v", got, tc.want)
				}
				prompts, err := tc.s.ListPrompts(t.Context(), nil)
				if err != nil || len(prompts.Prompts) != tc.prompts {
					t.Fatalf("prompts: %v, %v", prompts, err)
				}
				if _, err := tc.s.CallTool(t.Context(), &mcp.CallToolParams{Name: "delete_email", Arguments: map[string]any{"id": "first", "dry_run": false}}); err == nil {
					t.Fatal("global delete tool was granted implicitly")
				}
			}
			if _, err := watch.GetPrompt(t.Context(), &mcp.GetPromptParams{Name: "registration_verification_email", Arguments: map[string]string{"recipient": "inbox@example.test"}}); err == nil {
				t.Fatal("unexpected detail prompt")
			}
			if _, err := watch.ReadResource(t.Context(), &mcp.ReadResourceParams{URI: "owlmail://email/first"}); err == nil {
				t.Fatal("unexpected detail resource")
			}
			if _, err := review.ReadResource(t.Context(), &mcp.ReadResourceParams{URI: "owlmail://stats"}); err == nil {
				t.Fatal("unexpected inbox statistics")
			}
			if _, err := watch.ReadResource(t.Context(), &mcp.ReadResourceParams{URI: "owlmail://inbox"}); err != nil {
				t.Fatal(err)
			}
			if _, err := review.ReadResource(t.Context(), &mcp.ReadResourceParams{URI: "owlmail://email/first"}); err != nil {
				t.Fatal(err)
			}
			for _, name := range []string{"get_email", "get_email_source", "mark_email_read"} {
				if _, err := watch.CallTool(t.Context(), &mcp.CallToolParams{Name: name, Arguments: map[string]any{"id": "first"}}); err == nil {
					t.Errorf("watch unexpectedly called %s", name)
				}
			}
			if version != "2025-11-25" && review.ID() != "" {
				t.Fatal("unexpected modern session identifier")
			}
			if version == "2025-11-25" {
				waitForSessionCount(t, service, 2)
				if watch.ID() == "" || review.ID() == "" || watch.ID() == review.ID() {
					t.Fatal("missing separate SDK sessions")
				}
				// Review has an active wait. A foreign DELETE must leave the
				// waiter and its originating legacy session intact.
				finished := make(chan *mcp.CallToolResult, 1)
				go func() {
					result, _ := review.CallTool(t.Context(), &mcp.CallToolParams{
						Name: "wait_for_email", Arguments: map[string]any{"subject": "ownership", "timeout_seconds": 5},
					})
					finished <- result
				}()
				waitForWaiterCount(t, service, 1)
				req, err := http.NewRequestWithContext(t.Context(), http.MethodDelete, endpoint, nil)
				if err != nil {
					t.Fatal(err)
				}
				req.Header.Set("Authorization", "Bearer "+a)
				req.Header.Set("Mcp-Session-Id", review.ID())
				req.Header.Set(protocolVersionHeader, version)
				resp, err := newTestHTTPClient(t).Do(req)
				if err != nil {
					t.Fatal(err)
				}
				_ = resp.Body.Close()
				if resp.StatusCode != http.StatusNotFound {
					t.Fatalf("foreign client session status %d", resp.StatusCode)
				}
				waitForSessionCount(t, service, 2)
				if err := service.mailbox.SaveEmailToStore("third", false, &mailserver.Envelope{To: []string{"local@example.test"}}, &mailserver.Email{Subject: "ownership"}); err != nil {
					t.Fatal(err)
				}
				result := <-finished
				if result == nil || result.IsError {
					t.Fatal("review's active wait was canceled")
				}
				data, err := json.Marshal(result.StructuredContent)
				var delivery waitForEmailOutput
				if err != nil || json.Unmarshal(data, &delivery) != nil || !delivery.Matched || delivery.Email == nil || delivery.Email.ID != "third" {
					t.Fatal("review did not receive the next delivery")
				}
				waitForWaiterCount(t, service, 0)
			}
			var page emailPage
			callTool(t, watch, "list_emails", nil, &page)
			want := 2
			if version == "2025-11-25" {
				want++
			}
			if page.Total != want {
				t.Fatalf("unexpected message count %d", page.Total)
			}
			var updated markEmailReadOutput
			callTool(t, review, "mark_email_read", map[string]any{"id": "first"}, &updated)
			if !updated.Read {
				t.Fatal("allowed write failed")
			}
		})
	}
	waitForSessionCount(t, service, 0)
}

func TestMCPClientTokenRequiredForAllMethods(t *testing.T) {
	service, _, a, b := newMCPPolicyService(t)
	for _, method := range []string{http.MethodPost, http.MethodGet, http.MethodDelete} {
		for _, headers := range [][]string{nil, {"Basic dXNlcjpwYXNz"}, {"Bearer omcp_" + strings.Repeat("A", 64)}, {"Bearer " + strings.TrimPrefix(a, "omcp_")}, {"Bearer " + a, "Bearer " + b}, {"Bearer " + a + "-suffix"}} {
			req := httptest.NewRequest(method, "http://localhost/mcp", nil)
			for _, value := range headers {
				req.Header.Add("Authorization", value)
			}
			out := httptest.NewRecorder()
			service.ServeHTTP(out, req)
			if out.Code != http.StatusUnauthorized || out.Header().Get("WWW-Authenticate") != "Bearer" || out.Header().Get("Cache-Control") != "no-store" || strings.Contains(out.Body.String(), a) {
				t.Fatalf("bad response for %s", method)
			}
		}
	}
	waitForSessionCount(t, service, 0)
}

func TestMCPClientPolicyWithoutExtensions(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.MCPEnabled, cfg.WebUser, cfg.WebPassword = true, "web", "secret"
	cfg.MCPClientsFile = filepath.Join(t.TempDir(), "policy.json")
	token := "omcp_" + strings.Repeat("d", 64)
	policy := fmt.Sprintf(`{"clients":[{"id":"summaries","token_sha256":"%x","tools":["get_latest_email"]}]}`, sha256.Sum256([]byte(token)))
	if err := os.WriteFile(cfg.MCPClientsFile, []byte(policy), 0600); err != nil {
		t.Fatal(err)
	}
	selection, err := ResolveExtraTools(cfg)
	if err != nil {
		t.Fatal(err)
	}
	service, err := New(newTestMailbox(t), Options{ExtraTools: selection, SessionTimeout: time.Minute, ShutdownTimeout: time.Second})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = service.Close() })
	// This snapshot remains in force until restart, without retaining a file handle.
	if err := os.WriteFile(cfg.MCPClientsFile, []byte("{}"), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := ResolveExtraTools(cfg); err == nil {
		t.Fatal("invalid replacement was accepted")
	}
	server := httptest.NewServer(service)
	t.Cleanup(server.Close)
	session := connectMCPAgent(t, server.URL, token, modernProtocolVersion)
	list, err := session.ListTools(t.Context(), nil)
	if err != nil || len(list.Tools) != 1 || list.Tools[0].Name != "get_latest_email" {
		t.Fatalf("policy lost without extensions: %v", err)
	}
	caps := session.InitializeResult().Capabilities
	if caps.Prompts != nil || caps.Resources != nil {
		t.Fatal("advertised capabilities outside the summaries-only policy")
	}
}
