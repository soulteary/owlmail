package mcpserver

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
	"github.com/soulteary/owlmail/internal/common"
	"github.com/soulteary/owlmail/internal/mailserver"
	"github.com/soulteary/owlmail/internal/outgoing"
	"github.com/soulteary/owlmail/internal/relay"
)

func TestMutationToolsOverAuthenticatedHTTP(t *testing.T) {
	for era, connect := range map[string]func(*testing.T, string) *mcp.ClientSession{"modern": connectModernTestClient, "legacy": connectTestClient} {
		t.Run(era, func(t *testing.T) {
			mailbox := newTestMailbox(t)
			deleted := make(chan string, 2)
			mailbox.On("delete", func(mail *mailserver.Email) { deleted <- mail.ID })
			t.Run("online", func(t *testing.T) {
				endpoint := serveExtraTools(t, mailbox, "mark_email_read,delete_email")
				session := connect(t, endpoint)
				t.Cleanup(func() { _ = session.Close() })
				checkMutationHints(t, session)

				for range 2 {
					var mark markEmailReadOutput
					callTool(t, session, "mark_email_read", map[string]any{"id": "first"}, &mark)
					if !mark.Read || mark.ID != "first" {
						t.Fatalf("wrong mark response: %+v", mark)
					}
				}
				expectToolError(t, session, "mark_email_read", map[string]any{"id": "missing"}, "email not found")
				for _, args := range []map[string]any{{"id": "second"}, {"id": "second", "dry_run": true}} {
					var preview deleteEmailOutput
					callTool(t, session, "delete_email", args, &preview)
					if preview != (deleteEmailOutput{ID: "second", DryRun: true, CanDelete: true}) {
						t.Fatalf("unexpected preview: %+v", preview)
					}
				}
				if mail, err := mailbox.GetEmail("second"); err != nil || mail.Read || len(deleted) != 0 {
					t.Fatal("preview changed the mailbox")
				}
				if _, err := os.Stat(filepath.Join(mailbox.GetMailDir(), "second.eml")); err != nil {
					t.Fatal(err)
				}

				// A previously successful preview cannot authorize deletion while
				// an attachment reader or relay has acquired the source.
				_, release, err := mailbox.AcquireEmailSource("second")
				if err != nil {
					t.Fatal(err)
				}
				defer release()
				checkBlockedDeletion(t, session, "second", "source_in_use")
				release()

				var result deleteEmailOutput
				callTool(t, session, "delete_email", map[string]any{"id": "second", "dry_run": false}, &result)
				if result != (deleteEmailOutput{ID: "second", CanDelete: true, Deleted: true}) {
					t.Fatalf("unexpected deletion result: %+v", result)
				}
				select {
				case id := <-deleted:
					if id != "second" {
						t.Fatalf("wrong event ID %q", id)
					}
				case <-time.After(2 * time.Second):
					t.Fatal("no delete event")
				}
				checkBlockedDeletion(t, session, "second", "not_found")
				var page emailPage
				callTool(t, session, "list_emails", map[string]any{}, &page)
				if page.Total != 1 || len(page.Emails) != 1 || page.Emails[0].ID != "first" || !page.Emails[0].Read || len(deleted) != 0 {
					t.Fatalf("unexpected list or duplicate delete: %+v", page)
				}
			})
			if err := mailbox.Close(); err != nil {
				t.Fatal(err)
			}
			reopened, err := mailserver.NewMailServer(0, "localhost", mailbox.GetMailDir())
			if err != nil {
				t.Fatal(err)
			}
			t.Cleanup(func() { _ = reopened.Close() })
			if mail, err := reopened.GetEmail("first"); err != nil || !mail.Read {
				t.Fatalf("read state lost after restart: %v", err)
			}
			if _, err := reopened.GetEmail("second"); !errors.Is(err, mailserver.ErrEmailNotFound) {
				t.Fatalf("deleted message reappeared after restart: %v", err)
			}
		})
	}
}

func checkMutationHints(t *testing.T, session *mcp.ClientSession) {
	t.Helper()
	result, err := session.ListTools(t.Context(), nil)
	if err != nil || len(result.Tools) != 9 {
		t.Fatalf("list tools: %+v, %v", result, err)
	}
	seen := 0
	for _, tool := range result.Tools {
		if tool.Name != "mark_email_read" && tool.Name != "delete_email" {
			continue
		}
		seen++
		a := tool.Annotations
		if a == nil || a.ReadOnlyHint || a.DestructiveHint == nil || *a.DestructiveHint != (tool.Name == "delete_email") || a.IdempotentHint != (tool.Name == "mark_email_read") {
			t.Fatalf("wrong hints on %s: %+v", tool.Name, a)
		}
	}
	if seen != 2 {
		t.Fatal("missing write tool")
	}
}

func checkBlockedDeletion(t *testing.T, session *mcp.ClientSession, id, reason string) {
	t.Helper()
	var preview deleteEmailOutput
	callTool(t, session, "delete_email", map[string]any{"id": id}, &preview)
	if preview != (deleteEmailOutput{ID: id, DryRun: true, Reason: reason}) {
		t.Fatalf("unexpected blocked preview: %+v", preview)
	}
	expectToolError(t, session, "delete_email", map[string]any{"id": id, "dry_run": false}, reason)
}

func TestMutationToolsRejectAmbiguousArguments(t *testing.T) {
	mailbox := newTestMailbox(t)
	session := connectModernTestClient(t, serveExtraTools(t, mailbox, "delete_email,mark_email_read"))
	t.Cleanup(func() { _ = session.Close() })
	for _, args := range []map[string]any{
		{}, {"dry_run": false}, {"id": "", "dry_run": false}, {"id": "  ", "dry_run": false}, {"id": " first ", "dry_run": false},
		{"id": "*", "dry_run": false}, {"id": "fir?t", "dry_run": false}, {"id": []string{"first"}, "dry_run": false},
		{"id": "first", "query": "second", "dry_run": false}, {"id": "first", "ids": []string{"second"}, "dry_run": false},
		{"id": "first", "dry_run": nil}, {"id": "first", "dry_run": "false"}, {"id": "first", "dry_run": 0},
		{"id": "first", "DRY_RUN": false}, {"id": "first", "dry_run": false, "all": true},
	} {
		expectToolError(t, session, "delete_email", args, "")
	}
	for _, args := range []map[string]any{{"id": "*"}, {"id": "first", "query": ""}, {"id": "first", "dry_run": false}} {
		expectToolError(t, session, "mark_email_read", args, "")
	}
	for _, raw := range []string{
		`{"id":"second","id":"first","dry_run":false}`,
		`{"id":"first","dry_run":true,"dry_run":false}`,
		`{"id":"first","dry_run":null,"dry_run":false}`,
	} {
		if validMutationArguments(json.RawMessage(raw), "first", boolPointer(false)) {
			t.Fatalf("duplicate argument accepted: %s", raw)
		}
		if result, err := session.CallTool(t.Context(), &mcp.CallToolParams{Name: "delete_email", Arguments: json.RawMessage(raw)}); err == nil && !result.IsError {
			t.Fatalf("ambiguous request was executed: %s", raw)
		}
	}
	if messages := mailbox.GetAllEmail(); len(messages) != 2 || messages[0].Read || messages[1].Read {
		t.Fatal("invalid arguments changed the mailbox")
	}
}

func TestDeleteEmailRejectsQueuedRelayAndDisabledMark(t *testing.T) {
	mailbox := newTestMailbox(t)
	session := connectModernTestClient(t, serveExtraTools(t, mailbox, "delete_email"))
	t.Cleanup(func() { _ = session.Close() })
	if _, err := session.CallTool(t.Context(), &mcp.CallToolParams{Name: "mark_email_read", Arguments: map[string]any{"id": "first"}}); err == nil || !strings.Contains(err.Error(), "not enabled") {
		t.Fatalf("disabled mark accepted: %v", err)
	}
	if err := mailbox.SetOutgoingConfig(&outgoing.OutgoingConfig{Host: "127.0.0.1", Port: 1}); err != nil {
		t.Fatal(err)
	}
	service := mailbox.RelayService()
	job, err := service.Submit(relay.Request{EmailID: "first", RelayTo: "mailbox@example.test"})
	if err != nil {
		t.Fatal(err)
	}
	checkBlockedDeletion(t, session, "first", "source_in_use")
	if queued, ok := service.Get(job.ID); !ok || queued.Attempts != 0 || queued.Status != relay.Queued {
		t.Fatalf("pending relay changed: %+v", queued)
	}
	if mail, err := mailbox.GetEmail("first"); err != nil || mail.Read {
		t.Fatal("protected mail changed")
	}
}

func TestMutationToolsStorageFailureAndDeletionLogs(t *testing.T) {
	mailbox := newTestMailbox(t)
	session := connectModernTestClient(t, serveExtraTools(t, mailbox, "mark_email_read,delete_email"))
	t.Cleanup(func() { _ = session.Close() })
	logFile, err := os.Create(filepath.Join(t.TempDir(), "audit.log"))
	if err != nil {
		t.Fatal(err)
	}
	common.InitLoggerOutputWithFormat(common.LogLevelNormal, "json", logFile)
	t.Cleanup(func() { common.InitLogger(common.LogLevelNormal); _ = logFile.Close() })

	// An occupied sidecar cannot be replaced or removed. This forces real
	// on-disk write failures even under a privileged test runner.
	path := filepath.Join(mailbox.GetMailDir(), ".owlmail-meta", "first.json")
	if err := os.Rename(path, path+".bak"); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(path, 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(path, "occupied"), []byte("secret"), 0600); err != nil {
		t.Fatal(err)
	}
	expectToolError(t, session, "mark_email_read", map[string]any{"id": "first"}, "storage failure")
	if mail, err := mailbox.GetEmail("first"); err != nil || mail.Read {
		t.Fatal("failed metadata write changed read state")
	}
	expectToolError(t, session, "delete_email", map[string]any{"id": "first", "dry_run": false}, "storage_error")
	var result deleteEmailOutput
	callTool(t, session, "delete_email", map[string]any{"id": "second", "dry_run": false}, &result)
	if !result.Deleted {
		t.Fatalf("unrelated email was not deleted: %+v", result)
	}

	data, err := os.ReadFile(logFile.Name())
	if err != nil {
		t.Fatal(err)
	}
	logs := string(data)
	for _, want := range []string{"request_id=", "tool=delete_email id=first dry_run=false result=storage_error duration_ms=", "tool=delete_email id=second dry_run=false result=deleted duration_ms="} {
		if !strings.Contains(logs, want) {
			t.Fatalf("missing %q in audit logs", want)
		}
	}
	for _, secret := range []string{"Needle result", "needle body", "report.txt", "beta@example.test", "agent:test", "Authorization", mailbox.GetMailDir()} {
		if strings.Contains(logs, secret) {
			t.Fatalf("sensitive data in deletion logs: %s", secret)
		}
	}
}

func TestMutationToolsConcurrentMarkAndDelete(t *testing.T) {
	mailbox := newTestMailbox(t)
	endpoint := serveExtraTools(t, mailbox, "mark_email_read,delete_email")
	modern, legacy := connectModernTestClient(t, endpoint), connectTestClient(t, endpoint)
	t.Cleanup(func() { _ = modern.Close(); _ = legacy.Close() })
	type response struct {
		name   string
		result *mcp.CallToolResult
		err    error
	}
	start := make(chan struct{})
	const callers = 12
	done := make(chan response, callers)
	for i := range callers {
		go func() {
			<-start
			session := modern
			if i%2 == 1 {
				session = legacy
			}
			args := map[string]any{"id": "first"}
			name := "mark_email_read"
			if i%3 == 0 {
				name = "delete_email"
				args["dry_run"] = false
			}
			result, err := session.CallTool(t.Context(), &mcp.CallToolParams{Name: name, Arguments: args})
			done <- response{name, result, err}
		}()
	}
	close(start)
	deletes := 0
	for range callers {
		r := <-done
		if r.err != nil {
			t.Fatal(r.err)
		}
		if r.result.IsError {
			if len(r.result.Content) != 1 || !strings.Contains(r.result.Content[0].(*mcp.TextContent).Text, "email not found") {
				t.Fatalf("unexpected error for %s: %+v", r.name, r.result)
			}
		} else if r.name == "delete_email" {
			deletes++
		}
	}
	if deletes != 1 {
		t.Fatalf("confirmed %d deletions, want 1", deletes)
	}
	for _, path := range []string{"first.eml", filepath.Join(".owlmail-meta", "first.json")} {
		if _, err := os.Stat(filepath.Join(mailbox.GetMailDir(), path)); !errors.Is(err, os.ErrNotExist) {
			t.Fatalf("%s survived deletion: %v", path, err)
		}
	}
	if messages := mailbox.GetAllEmail(); len(messages) != 1 || messages[0].ID != "second" || messages[0].Read {
		t.Fatal("wrong message survived")
	}
}
