package agentexample

import (
	"context"
	"crypto/sha256"
	"encoding/base64"
	"fmt"
	"net/http"
	"net/url"
	"os"
	"strings"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

const optionalTools = "get_attachment,check_email,mark_email_read,delete_email"

// This test can change only its own synthetic mail. Deliberately use a
// different opt-in from the read-only example, never a running endpoint.
func TestControlledAgent(t *testing.T) {
	binary := os.Getenv("OWLMAIL_MCP_CONTROL_BINARY")
	if binary == "" {
		t.Skip("set OWLMAIL_MCP_CONTROL_BINARY to test an OwlMail build with optional HTTP tools")
	}
	t.Run("delivery-order-and-restart", func(t *testing.T) { testDeliveryOrder(t, binary) })
	for _, version := range []string{"2026-07-28", "2025-11-25"} {
		t.Run(version, func(t *testing.T) {
			inbox := startInbox(t, binary, "http", "-mcp-extra-tools", optionalTools)
			session := inbox.connectVersion(t, "http", version)
			requireTools(t, session, strings.Split(optionalTools, ",")...)
			keep := inspect(t, session, inbox, "Keep unread", plainMessage("Control"))
			target := inspect(t, session, inbox, "Your invoice", invoiceMessage())
			inbox.requireAuth(t, keep.ID, version)
			checkInvoice(t, session, target.ID)
			inbox.requireUnread(t, 2)

			// The test operator authorizes marking this specific invoice only.
			for range 2 {
				updated := call[email](t, session, "mark_email_read", map[string]any{"id": target.ID})
				if updated.ID != target.ID || updated.Read == nil || !*updated.Read {
					t.Fatal("mark did not return the selected message as read")
				}
				inbox.requireRead(t, target.ID)
			}

			// Cancel at the first prompt. The next attempt needs a new preview
			// and an independent decision bound to the displayed ID.
			cancel, confirm := reviewDecisions(t, target.ID)
			if deleteAfterReview(t, session, target.ID, cancel) {
				t.Fatal("deletion continued after cancellation")
			}
			inbox.requireRead(t, target.ID)
			t.Log("preview canceled, invoice retained")
			if !deleteAfterReview(t, session, target.ID, confirm) {
				t.Fatal("confirmed deletion did not complete")
			}
			inbox.requireDeleted(t, target.ID)
			inbox.requireUnread(t, 1)
			t.Log("confirmed invoice removed, control remains unread")
			if err := session.Close(); err != nil {
				t.Fatal("MCP shutdown failed")
			}
			inbox.stop()

			// Revoke by removing the allowlist and restarting. Discovery and
			// dispatch must both reflect the new policy on each protocol.
			restarted := startOwner(t, binary, "http", inbox.mailDir)
			readonly := restarted.connectVersion(t, "http", version)
			defer func() { _ = readonly.Close() }()
			requireTools(t, readonly)
			for _, name := range strings.Split(optionalTools, ",") {
				args := map[string]any{"id": keep.ID}
				if name == "delete_email" {
					args["dry_run"] = false
				}
				ctx, cancel := context.WithTimeout(t.Context(), 5*time.Second)
				_, err := readonly.CallTool(ctx, &mcp.CallToolParams{Name: name, Arguments: args})
				cancel()
				if err == nil || !strings.Contains(err.Error(), "not enabled") {
					t.Fatalf("expected explicit denial of %s after restart", name)
				}
			}
			retained := call[struct{ Email email }](t, readonly, "get_email", map[string]any{"id": keep.ID}).Email
			if retained.ID != keep.ID || retained.Read == nil || *retained.Read {
				t.Fatal("the control message changed after revocation")
			}
			restarted.requireDeleted(t, target.ID)
			restarted.requireUnread(t, 1)
		})
	}
	t.Run("relay-conflict", func(t *testing.T) { testRelayConflict(t, binary) })
}

// CI supplies a scripted decision for the synthetic invoice. Running the
// compiled test interactively requires two explicit terminal responses.
func reviewDecisions(t *testing.T, selected string) (cancel, confirm func(string) string) {
	prompt := func(id, want string) {
		t.Helper()
		if id != selected {
			t.Fatal("unexpected ID in the confirmation prompt")
		}
		if os.Getenv("OWLMAIL_MCP_INTERACTIVE") == "1" {
			fmt.Printf("Preview: delete synthetic invoice %q. Type %q to continue: ", id, want)
			var response string
			if _, err := fmt.Scanln(&response); err != nil || response != want {
				t.Fatal("review stopped, no deletion authorized")
			}
		}
	}
	return func(id string) string { prompt(id, "cancel"); return "" },
		func(id string) string { prompt(id, selected); return selected }
}

func checkInvoice(t *testing.T, session *mcp.ClientSession, id string) {
	t.Helper()
	digest := fmt.Sprintf("%x", sha256.Sum256([]byte(invoice)))
	assertions := map[string]any{
		"subject_contains": []string{"Your invoice"}, "attachment_count": 1,
		"attachments": []map[string]string{{"filename": "invoice.csv", "content_type": "text/csv", "sha256": digest}},
	}
	for _, want := range []bool{true, false} {
		report := call[struct{ Passed *bool }](t, session, "check_email", map[string]any{"id": id, "assertions": assertions})
		if report.Passed == nil || *report.Passed != want {
			t.Fatal("unexpected invoice assertion result")
		}
		assertions["attachment_count"] = 0 // Negative control still returns a successful tool call.
	}

	list := call[attachmentList](t, session, "list_attachments", map[string]any{"id": id})
	if list.ID != id || len(list.Attachments) != 1 || list.Attachments[0].FileName != "invoice.csv" ||
		list.Attachments[0].GeneratedFileName == "" || list.Attachments[0].SHA256 != digest {
		t.Fatal("unexpected invoice metadata")
	}
	key := list.Attachments[0].GeneratedFileName
	file := call[struct {
		ID                string
		GeneratedFileName string `json:"generated_file_name"`
		ContentType       string `json:"content_type"`
		ContentBase64     string `json:"content_base64"`
		Size              int
		ReturnedBytes     int `json:"returned_bytes"`
		SHA256            string
	}](t, session, "get_attachment", map[string]any{
		"id": id, "generated_file_name": key, "max_bytes": len(invoice),
	})
	data, err := base64.StdEncoding.DecodeString(file.ContentBase64)
	if err != nil || file.ID != id || file.GeneratedFileName != key || file.ContentType != "text/csv" ||
		file.Size != len(invoice) || file.ReturnedBytes != len(data) || string(data) != invoice ||
		file.SHA256 != digest || fmt.Sprintf("%x", sha256.Sum256(data)) != digest {
		t.Fatal("invoice bytes, type, size or digest mismatch")
	}
}

type deletion struct {
	ID        string
	DryRun    *bool `json:"dry_run"`
	CanDelete *bool `json:"can_delete"`
	Deleted   *bool
	Reason    string
}

func (d deletion) matches(id string, dryRun, allowed, deleted bool) bool {
	return d.ID == id && d.DryRun != nil && *d.DryRun == dryRun &&
		d.CanDelete != nil && *d.CanDelete == allowed && d.Deleted != nil && *d.Deleted == deleted
}

// A preview grants no authority. A real host should show the ID to the user
// and obtain a separate decision outside email content and model output.
func deleteAfterReview(t *testing.T, session *mcp.ClientSession, id string, confirm func(string) string) bool {
	t.Helper()
	preview := call[deletion](t, session, "delete_email", map[string]any{"id": id})
	if !preview.matches(id, true, true, false) || preview.Reason != "" {
		t.Fatal("expected an eligible, non-mutating preview")
	}
	if id == "" || confirm(preview.ID) != id {
		return false
	}
	result := call[deletion](t, session, "delete_email", map[string]any{"id": id, "dry_run": false})
	return result.matches(id, false, true, true) && result.Reason == ""
}

func (f *fixture) requireRead(t *testing.T, id string) {
	t.Helper()
	var actual email
	if f.request(t.Context(), http.MethodGet, "/emails/"+url.PathEscape(id), nil, &actual) != http.StatusOK ||
		actual.ID != id || actual.Read == nil || !*actual.Read {
		t.Fatal("owner did not retain the selected read message")
	}
}

func (f *fixture) requireDeleted(t *testing.T, id string) {
	t.Helper()
	var missing struct{ Code string }
	if f.request(t.Context(), http.MethodGet, "/emails/"+url.PathEscape(id), nil, &missing) != http.StatusNotFound ||
		missing.Code != "EMAIL_NOT_FOUND" {
		t.Fatal("owner did not confirm deletion")
	}
}

func (f *fixture) requireAuth(t *testing.T, id, version string) {
	t.Helper()
	body := fmt.Sprintf(`{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"mark_email_read","arguments":{"id":%q}}}`, id)
	req, err := http.NewRequestWithContext(t.Context(), http.MethodPost, f.web+"/mcp", strings.NewReader(body))
	if err != nil {
		t.Fatal("could not construct authentication check")
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Accept", "application/json, text/event-stream")
	req.Header.Set("MCP-Protocol-Version", version)
	client := &http.Client{Transport: &http.Transport{}, Timeout: 5 * time.Second, CheckRedirect: f.client.CheckRedirect}
	defer client.CloseIdleConnections()
	resp, err := client.Do(req)
	if err != nil {
		t.Fatal("authentication check failed")
	}
	defer func() { _ = resp.Body.Close() }()
	if resp.StatusCode != http.StatusUnauthorized {
		t.Fatal("expected a challenge before processing an unauthenticated MCP request")
	}
}
