package agentexample

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"net/http"
	"os"
	"path/filepath"
	"slices"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

// Each client gets its own HTTP transport. The operator's Basic credentials
// stay in the fixture and are used only for independent REST observations.
type clientBearer struct {
	token string
	next  http.RoundTripper
}

func (auth clientBearer) RoundTrip(req *http.Request) (*http.Response, error) {
	request := req.Clone(req.Context())
	request.Header.Set("Authorization", "Bearer "+auth.token)
	return auth.next.RoundTrip(request)
}

func connectAgent(t *testing.T, inbox *fixture, version, token string) *mcp.ClientSession {
	t.Helper()
	transport := &http.Transport{}
	t.Cleanup(transport.CloseIdleConnections)
	client := &http.Client{
		Transport: clientBearer{token, transport}, Timeout: 12 * time.Second,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}
	// Reuse the protocol negotiation code without changing the operator client.
	agent := *inbox
	agent.client = client
	session := agent.connectVersion(t, "http", version)
	t.Cleanup(func() { _ = session.Close() })
	return session
}

func agentTools(t *testing.T, session *mcp.ClientSession, want ...string) {
	t.Helper()
	ctx, cancel := context.WithTimeout(t.Context(), 8*time.Second)
	defer cancel()
	var got []string
	for tool, err := range session.Tools(ctx, nil) {
		if err != nil {
			t.Fatal("agent tool discovery failed")
		}
		got = append(got, tool.Name)
	}
	slices.Sort(got)
	slices.Sort(want)
	if !slices.Equal(got, want) {
		t.Fatalf("unexpected client tools %v", got)
	}
}

func clientToken() (string, string) {
	var value [32]byte
	rand.Read(value[:])
	token := "omcp_" + hex.EncodeToString(value[:])
	return token, fmt.Sprintf("%x", sha256.Sum256([]byte(token)))
}

func TestIndependentAgents(t *testing.T) {
	binary := os.Getenv("OWLMAIL_MCP_CONTROL_BINARY")
	if binary == "" {
		t.Skip("set OWLMAIL_MCP_CONTROL_BINARY to test per-client MCP access")
	}
	for _, version := range []string{"2026-07-28", "2025-11-25"} {
		t.Run(version, func(t *testing.T) {
			checker, checkDigest := clientToken()
			triage, triageDigest := clientToken()
			policy := map[string]any{"clients": []map[string]any{
				{"id": "checker", "token_sha256": checkDigest, "tools": []string{"list_emails", "check_email"}},
				{"id": "triage", "token_sha256": triageDigest, "tools": []string{"get_email", "mark_email_read"}},
			}}
			raw, err := json.Marshal(policy)
			file := filepath.Join(t.TempDir(), "agents.json")
			if err != nil || os.WriteFile(file, raw, 0600) != nil {
				t.Fatal("could not prepare client policy")
			}
			inbox := startInbox(t, binary, "http", "-mcp-clients-file", file, "-mcp-extra-tools", "check_email,mark_email_read")
			a := connectAgent(t, inbox, version, checker)
			b := connectAgent(t, inbox, version, triage)
			agentTools(t, a, "list_emails", "check_email")
			agentTools(t, b, "get_email", "mark_email_read")
			inbox.send(t, "client-example", "qa@example.test", "Synthetic receipt", plainMessage("Ready for review"))
			page := call[page](t, a, "list_emails", map[string]any{"run_id": "client-example"})
			if len(page.Emails) != 1 || page.Emails[0].ID == "" {
				t.Fatal("expected one synthetic delivery")
			}
			id := page.Emails[0].ID
			report := call[struct{ Passed bool }](t, a, "check_email", map[string]any{
				"id": id, "assertions": map[string]any{"subject_contains": []string{"Synthetic receipt"}},
			})
			if !report.Passed {
				t.Fatal("receipt assertion failed")
			}
			// Prove the checker cannot change state. Verify both the refusal
			// and the persisted outcome, then let triage perform the same action.
			ctx, cancel := context.WithTimeout(t.Context(), 5*time.Second)
			defer cancel()
			result, err := a.CallTool(ctx, &mcp.CallToolParams{Name: "mark_email_read", Arguments: map[string]any{"id": id}})
			if ctx.Err() != nil || (err == nil && (result == nil || !result.IsError)) {
				t.Fatal("missing client-specific refusal")
			}
			inbox.requireUnread(t, 1)
			agentTools(t, a, "list_emails", "check_email")
			detail := call[struct{ Email email }](t, b, "get_email", map[string]any{"id": id}).Email
			if detail.ID != id || detail.Subject != "Synthetic receipt" {
				t.Fatal("unexpected triage message")
			}
			call[email](t, b, "mark_email_read", map[string]any{"id": id})
			inbox.requireRead(t, id)
			t.Log("checker and triage have different tools on the same mailbox")
		})
	}
}
