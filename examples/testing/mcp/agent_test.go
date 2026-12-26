package agentexample

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"net/url"
	"os"
	"regexp"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

// The client inspects only synthetic mail. The outer fixture owns the SMTP
// trigger, independent REST assertions, process lifetime and mailbox cleanup.
func TestReadOnlyAgent(t *testing.T) {
	binary := os.Getenv("OWLMAIL_MCP_TEST_BINARY")
	if binary == "" {
		t.Skip("set OWLMAIL_MCP_TEST_BINARY to the OwlMail executable to run the example")
	}
	for _, mode := range []string{"http", "stdio"} {
		t.Run(mode, func(t *testing.T) {
			inbox := startInbox(t, binary, mode)
			session := inbox.connect(t, mode)
			defer func() {
				if err := session.Close(); err != nil {
					t.Error("MCP client shutdown failed")
				}
			}()
			requireTools(t, session)

			t.Run("registration", func(t *testing.T) {
				mail := inspect(t, session, inbox, "Verify account", registrationMessage())
				link, err := url.Parse(strings.TrimSpace(strings.TrimPrefix(mail.Text, "Verify: ")))
				if err != nil || link.Scheme != "https" || link.Host != "accounts.example.test" ||
					link.User != nil || link.Path != "/verify" {
					t.Fatal("unexpected verification URL")
				}
				// Only this validated local inbox URL may be reported. Never visit the link in the body.
				t.Log("verified registration host, inbox link", mail.WebURL)
			})

			t.Run("password-reset", func(t *testing.T) {
				mail := inspect(t, session, inbox, "Password reset", plainMessage("Reset code: "+testCode))
				match := regexp.MustCompile(`^Reset code: ([0-9]{6})$`).FindStringSubmatch(strings.TrimSpace(mail.Text))
				if len(match) != 2 || match[1] != testCode {
					t.Fatal("expected one six-digit reset code")
				}
				t.Log("reset code format verified")
			})

			t.Run("invoice", func(t *testing.T) {
				mail := inspect(t, session, inbox, "Your invoice", invoiceMessage())
				result := call[attachmentList](t, session, "list_attachments", map[string]any{"id": mail.ID})
				if result.ID != mail.ID || len(result.Attachments) != 1 {
					t.Fatal("expected a single invoice attachment")
				}
				item := result.Attachments[0]
				digest := fmt.Sprintf("%x", sha256.Sum256([]byte(invoice)))
				if item.FileName != "invoice.csv" || item.ContentType != "text/csv" || item.SHA256 != digest {
					t.Fatal("invoice metadata or digest mismatch")
				}
			})

			t.Run("no-delivery", func(t *testing.T) {
				// No new trigger. A fresh cursor excludes all preceding deliveries.
				cursor := call[page](t, session, "list_emails", map[string]any{"limit": 1}).Cursor
				result := call[waitResult](t, session, "wait_for_email", map[string]any{
					"after": cursor, "timeout_seconds": 1,
				})
				if cursor == "" || result.Matched == nil || *result.Matched ||
					result.TimedOut == nil || !*result.TimedOut || result.Email != nil {
					t.Fatal("expected a normal timeout without a message")
				}
			})
			inbox.requireUnread(t, 3)
		})
	}
}

func requireTools(t *testing.T, session *mcp.ClientSession, extras ...string) {
	t.Helper()
	ctx, cancel := context.WithTimeout(t.Context(), 10*time.Second)
	defer cancel()
	var names []string
	for tool, err := range session.Tools(ctx, nil) {
		if err != nil {
			t.Fatal("MCP tool discovery failed")
		}
		a := tool.Annotations
		deletes := tool.Name == "delete_email"
		readOnly := !deletes && tool.Name != "mark_email_read"
		if a == nil || a.ReadOnlyHint != readOnly || a.IdempotentHint == deletes ||
			a.DestructiveHint == nil || *a.DestructiveHint != deletes ||
			a.OpenWorldHint == nil || *a.OpenWorldHint {
			t.Fatal("unexpected MCP tool annotations")
		}
		names = append(names, tool.Name)
	}
	slices.Sort(names)
	want := []string{"get_email", "get_email_source", "get_latest_email", "list_attachments", "list_emails", "search_emails", "wait_for_email"}
	want = append(want, extras...)
	slices.Sort(want)
	if !slices.Equal(names, want) {
		t.Fatal("unexpected MCP tool list")
	}
	t.Log("verified tools:", strings.Join(names, ", "))
}

// Capture and consume the cursor through this same MCP session, including
// when the client talks to an independent stdio process observing the EMLs.
func inspect(t *testing.T, session *mcp.ClientSession, inbox *fixture, subject, message string) email {
	t.Helper()
	runID := rand.Text()
	recipient := "agent+" + runID + "@example.test"
	before := call[page](t, session, "list_emails", map[string]any{"run_id": runID, "recipient": recipient})
	if before.Cursor == "" || len(before.Emails) != 0 {
		t.Fatal("expected a cursor for a fresh run")
	}
	inbox.send(t, runID, recipient, subject, message)
	result := call[waitResult](t, session, "wait_for_email", map[string]any{
		"after": before.Cursor, "run_id": runID, "recipient": recipient, "timeout_seconds": 8,
	})
	if result.Matched == nil || !*result.Matched || result.TimedOut == nil || *result.TimedOut ||
		result.Email == nil || result.Email.ID == "" || result.Email.Subject != subject ||
		result.Email.Read == nil || *result.Email.Read {
		t.Fatal("expected one matching unread email")
	}
	id := result.Email.ID
	detail := call[struct{ Email email }](t, session, "get_email", map[string]any{"id": id}).Email
	wantURL := inbox.web + "/?email=" + url.QueryEscape(id)
	if detail.ID != id || detail.Subject != subject || detail.Read == nil || *detail.Read ||
		detail.WebURL != wantURL || result.Email.WebURL != wantURL {
		t.Fatal("unexpected detail, read state or inbox link")
	}
	return detail
}

// Errors and tool results can contain private message data. Report only the
// operation that failed, even on malformed responses.
func call[T any](t *testing.T, session *mcp.ClientSession, name string, arguments map[string]any) T {
	t.Helper()
	ctx, cancel := context.WithTimeout(t.Context(), 12*time.Second)
	defer cancel()
	result, err := session.CallTool(ctx, &mcp.CallToolParams{Name: name, Arguments: arguments})
	if err != nil || result == nil || result.IsError || result.StructuredContent == nil {
		t.Fatalf("%s failed", name)
	}
	var out T
	data, err := json.Marshal(result.StructuredContent)
	if err != nil || json.Unmarshal(data, &out) != nil {
		t.Fatalf("invalid %s response", name)
	}
	return out
}

type email struct {
	ID      string `json:"id"`
	Subject string `json:"subject"`
	Text    string `json:"text"`
	WebURL  string `json:"web_url"`
	Read    *bool  `json:"read"`
}

type page struct {
	Cursor string  `json:"cursor"`
	Emails []email `json:"emails"`
}

type waitResult struct {
	Matched  *bool  `json:"matched"`
	TimedOut *bool  `json:"timed_out"`
	Email    *email `json:"email"`
}

type attachmentList struct {
	ID          string `json:"id"`
	Attachments []struct {
		FileName          string `json:"file_name"`
		GeneratedFileName string `json:"generated_file_name"`
		ContentType       string `json:"content_type"`
		SHA256            string `json:"sha256"`
	} `json:"attachments"`
}
