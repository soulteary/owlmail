package mcpserver

import (
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func TestReadOnlyToolErrorsKeepMailboxSnapshotsIntact(t *testing.T) {
	mailbox := newTestMailbox(t)
	service := newTestService(t, mailbox, time.Minute)
	server := httptest.NewServer(service)
	t.Cleanup(server.Close)
	client := connectModernTestClient(t, server.URL)
	t.Cleanup(func() { _ = client.Close() })
	for _, tc := range []struct {
		tool string
		args map[string]any
		want string
	}{
		{"list_emails", map[string]any{"limit": -1}, "limit must be between"},
		{"list_emails", map[string]any{"offset": -1}, "offset cannot be negative"},
		{"list_emails", map[string]any{"sort_by": "not-a-sort"}, "sort_by must be"},
		{"list_emails", map[string]any{"sort_order": "wrong"}, "sort_order must be"},
		{"list_emails", map[string]any{"date_from": "wrong"}, "date_from must use YYYY-MM-DD"},
		{"search_emails", map[string]any{"query": "needle", "date_to": "wrong"}, "date_to must use YYYY-MM-DD"},
		{"search_emails", map[string]any{"query": "needle", "date_from": "2026-02-02", "date_to": "2026-02-01"}, "date_from must not be after date_to"},
		{"search_emails", map[string]any{"query": "  "}, "query is required"},
		{"get_email", map[string]any{"id": "missing"}, "email was not found"},
		{"list_attachments", map[string]any{"id": "  "}, "email ID is required"},
		{"get_email_source", map[string]any{"id": "  "}, "email ID is required"},
		{"get_email_source", map[string]any{"id": "second", "max_bytes": -1}, "max_bytes must be between"},
		{"get_email_source", map[string]any{"id": "missing"}, "email source was not found"},
	} {
		result, err := client.CallTool(t.Context(), &mcp.CallToolParams{Name: tc.tool, Arguments: tc.args})
		if err != nil || !result.IsError || len(result.Content) != 1 {
			t.Fatalf("%s(%v) = %+v, %v", tc.tool, tc.args, result, err)
		}
		message, ok := result.Content[0].(*mcp.TextContent)
		if !ok || !strings.Contains(message.Text, tc.want) {
			t.Fatalf("%s(%v) returned %+v, want %q", tc.tool, tc.args, result.Content[0], tc.want)
		}
	}
	stored, err := mailbox.GetEmail("second")
	if err != nil || stored.Read || len(mailbox.GetAllEmail()) != 2 {
		t.Fatalf("invalid tools changed the mailbox: %+v, %v", stored, err)
	}
}

func TestMCPServiceRejectsInvalidRuntimeLimitsAtConstruction(t *testing.T) {
	mailbox := newTestMailbox(t)
	for _, tc := range []struct {
		name, want string
		edit       func(*Options)
	}{
		{"session", "session timeout must be positive", func(o *Options) { o.SessionTimeout = 0 }},
		{"shutdown", "shutdown timeout must be positive", func(o *Options) { o.ShutdownTimeout = 0 }},
		{"negative waiters", "waiter limits cannot be negative", func(o *Options) { o.MaxWaiters = -1 }},
		{"watch limit", "maximum wait timeout cannot exceed", func(o *Options) { o.MaxWaitTimeout = maximumWaitTimeout + time.Second }},
		{"conflicting limits", "limit cannot exceed the process limit", func(o *Options) { o.MaxWaiters = 1; o.MaxWaitersPerSession = 2 }},
	} {
		t.Run(tc.name, func(t *testing.T) {
			options := Options{SessionTimeout: time.Minute, ShutdownTimeout: time.Second}
			tc.edit(&options)
			service, err := New(mailbox, options)
			if service != nil {
				_ = service.Close()
				t.Fatal("invalid options created service")
			}
			if err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("options returned %v, want %q", err, tc.want)
			}
		})
	}
}
