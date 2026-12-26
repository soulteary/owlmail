package mcpserver

import (
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
	"github.com/soulteary/owlmail/internal/attachmentstore"
	"github.com/soulteary/owlmail/internal/config"
	"github.com/soulteary/owlmail/internal/emailcheck"
	"github.com/soulteary/owlmail/internal/mailserver"
)

func serveExtraTools(t *testing.T, mailbox *mailserver.MailServer, selected string) string {
	t.Helper()
	cfg := config.DefaultConfig()
	cfg.MCPEnabled, cfg.WebUser, cfg.WebPassword, cfg.MCPExtraTools = true, "agent", "test", selected
	extras, err := ResolveExtraTools(cfg)
	if err != nil {
		t.Fatal(err)
	}
	service, err := New(mailbox, Options{ExtraTools: extras, SessionTimeout: time.Minute, ShutdownTimeout: time.Second})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = service.Close() })
	return serveProtectedTestMCP(t, mailbox, service, cfg)
}

func expectToolError(t *testing.T, session *mcp.ClientSession, name string, args map[string]any, message string) {
	t.Helper()
	result, err := session.CallTool(t.Context(), &mcp.CallToolParams{Name: name, Arguments: args})
	if err != nil || !result.IsError || len(result.Content) != 1 || result.StructuredContent != nil {
		t.Fatalf("expected a tool error without output: %+v, %v", result, err)
	}
	block, ok := result.Content[0].(*mcp.TextContent)
	if !ok || !strings.Contains(block.Text, message) {
		t.Fatalf("got %v, want %q", block, message)
	}
}

func TestInspectionToolsOverAuthenticatedHTTP(t *testing.T) {
	mailbox := newTestMailbox(t)
	const data = "attachment bytes"
	directory := filepath.Join(mailbox.GetMailDir(), "second")
	if err := os.MkdirAll(directory, 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(directory, "report.txt"), []byte(data), 0600); err != nil {
		t.Fatal(err)
	}
	endpoint := serveExtraTools(t, mailbox, "get_attachment,check_email")
	for _, connect := range []func(*testing.T, string) *mcp.ClientSession{connectModernTestClient, connectTestClient} {
		session := connect(t, endpoint)
		t.Cleanup(func() { _ = session.Close() })
		tools, err := session.ListTools(t.Context(), nil)
		if err != nil || len(tools.Tools) != 9 {
			t.Fatalf("catalog: %v, %v", tools, err)
		}
		for _, tool := range tools.Tools {
			if tool.Annotations == nil || !tool.Annotations.ReadOnlyHint || tool.Annotations.DestructiveHint == nil || *tool.Annotations.DestructiveHint {
				t.Fatalf("unexpected tool annotations: %+v", tool)
			}
		}
		var metadata listAttachmentsOutput
		callTool(t, session, "list_attachments", map[string]any{"id": "second"}, &metadata)
		name := metadata.Attachments[0].GeneratedFileName
		var file getAttachmentOutput
		callTool(t, session, "get_attachment", map[string]any{"id": "second", "generated_file_name": name, "max_bytes": len(data)}, &file)
		if file.GeneratedFileName != name || file.ID != "second" || file.Size != len(data) || file.ReturnedBytes != len(data) || file.ContentType != "text/plain" || file.SHA256 != fmt.Sprintf("%x", sha256.Sum256([]byte(data))) || file.ContentBase64 != base64.StdEncoding.EncodeToString([]byte(data)) {
			t.Fatalf("incomplete file result: %+v", file)
		}
		var report emailcheck.Report
		callTool(t, session, "check_email", map[string]any{"id": "second", "assertions": map[string]any{
			"subject_contains": []string{"Needle"}, "text_contains": []string{"plain"}, "attachment_count": 1,
			"attachments": []map[string]any{{"filename": "report.txt", "content_type": "text/plain", "max_bytes": len(data)}},
			"extract":     []map[string]string{{"name": "word", "pattern": "plain ([a-z]+)"}},
		}}, &report)
		if !report.Passed || len(report.Checks) != 4 || len(report.Extractions["word"]) != 1 || report.Extractions["word"][0] != "needle" {
			t.Fatalf("report: %+v", report)
		}
		callTool(t, session, "check_email", map[string]any{"id": "first", "assertions": map[string]any{"attachment_count": 1}}, &report)
		if report.Passed || len(report.Checks) != 1 || report.Checks[0].Passed {
			t.Fatal("business assertion failure was lost")
		}
		expectToolError(t, session, "check_email", map[string]any{"id": "second", "assertions": map[string]any{"attachment_count": -1}}, "negative")
		expectToolError(t, session, "get_attachment", map[string]any{"id": "second", "generated_file_name": name, "max_bytes": 1}, "exceeds max_bytes")
	}
	if email, err := mailbox.GetEmail("second"); err != nil || email.Read {
		t.Fatal("inspection changed the read flag")
	}
	if err := mailbox.DeleteEmail("second"); err != nil {
		t.Fatal(err)
	}
}

func TestInspectionLimitsAndLinkReport(t *testing.T) {
	mailbox := newTestMailbox(t)
	email := &mailserver.Email{Text: strings.Repeat("code ", 201), Attachments: []*mailserver.Attachment{{FileName: "large", GeneratedFileName: "large", Size: defaultAttachmentMaxBytes + 1}}}
	for i := 0; i < 201; i++ {
		email.Text += fmt.Sprintf(" https://example.test/%d", i)
	}
	if err := mailbox.SaveEmailToStore("large", false, &mailserver.Envelope{}, email); err != nil {
		t.Fatal(err)
	}
	session := connectModernTestClient(t, serveExtraTools(t, mailbox, "get_attachment,check_email"))
	t.Cleanup(func() { _ = session.Close() })
	var report emailcheck.Report
	callTool(t, session, "check_email", map[string]any{"id": "large", "assertions": map[string]any{
		"allowed_link_hosts": []string{"example.test"}, "extract": []map[string]string{{"name": "word", "pattern": "code"}},
	}}, &report)
	if report.Passed || !report.LinksTruncated || !report.ExtractionsTruncated || len(report.Links) != 200 || len(report.Extractions["word"]) != 200 {
		t.Fatal("inspection output limits were not preserved")
	}
	for _, maxBytes := range []int{0, -1, mailserver.MaximumAttachmentReadBytes + 1} {
		expectToolError(t, session, "get_attachment", map[string]any{"id": "large", "generated_file_name": "large", "max_bytes": maxBytes}, "max_bytes must be")
	}
	expectToolError(t, session, "get_attachment", map[string]any{"id": "large", "generated_file_name": "large"}, "exceeds max_bytes")
	expectToolError(t, session, "get_attachment", map[string]any{"id": "second", "generated_file_name": "report.txt"}, "could not be read")
	expectToolError(t, session, "check_email", map[string]any{"id": "absent", "assertions": map[string]any{}}, "email was not found")
	// Use individually legal selectors so the only failing bound is the
	// aggregate JSON size. The message ID does not count toward that limit.
	terms := make([]string, 64)
	for i := range terms[:63] {
		terms[i] = strings.Repeat("a", 1024)
	}
	assertions := map[string]any{"text_contains": terms}
	encoded, err := json.Marshal(assertions)
	if err != nil {
		t.Fatal(err)
	}
	terms[63] = strings.Repeat("b", emailcheck.MaxRequestBytes-len(encoded))
	args := map[string]any{"id": "first", "assertions": assertions}
	callTool(t, session, "check_email", args, &report)
	if len(report.Checks) != len(terms) {
		t.Fatal("exact limit assertion dropped")
	}
	terms[63] += "b"
	expectToolError(t, session, "check_email", args, "64 KiB")
}

func TestInspectionS3Attachment(t *testing.T) {
	const data = "remote data"
	storage := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != "GET" || r.URL.Path != "/test-attachments/mail/remote/object.bin" {
			http.NotFound(w, r)
			return
		}
		w.WriteHeader(http.StatusOK)
		w.(http.Flusher).Flush() // S3-compatible response without Content-Length.
		_, _ = io.WriteString(w, data)
	}))
	t.Cleanup(storage.Close)
	t.Setenv("AWS_EC2_METADATA_DISABLED", "true")
	t.Setenv("AWS_CONFIG_FILE", os.DevNull)
	t.Setenv("AWS_SHARED_CREDENTIALS_FILE", os.DevNull)
	store, err := attachmentstore.NewS3(t.Context(), attachmentstore.S3Config{Endpoint: storage.URL, Region: "us-east-1", Bucket: "test-attachments", Prefix: "mail", UsePathStyle: true, AccessKeyID: "test", SecretAccessKey: "test"})
	if err != nil {
		t.Fatal(err)
	}
	mailbox, err := mailserver.NewMailServerWithOptions(1025, "localhost", t.TempDir(), mailserver.ServerOptions{AttachmentStore: store})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = mailbox.Close() })
	email := &mailserver.Email{Attachments: []*mailserver.Attachment{
		{FileName: "file.bin", GeneratedFileName: "object.bin", Storage: "s3", ContentType: "application/octet-stream"},
		{FileName: "file.bin", GeneratedFileName: "missing.bin", Storage: "s3"},
	}}
	if err := mailbox.SaveEmailToStore("remote", false, &mailserver.Envelope{}, email); err != nil {
		t.Fatal(err)
	}
	session := connectModernTestClient(t, serveExtraTools(t, mailbox, "get_attachment"))
	t.Cleanup(func() { _ = session.Close() })
	var result getAttachmentOutput
	callTool(t, session, "get_attachment", map[string]any{"id": "remote", "generated_file_name": "object.bin"}, &result)
	if result.ContentBase64 != base64.StdEncoding.EncodeToString([]byte(data)) || result.ReturnedBytes != len(data) {
		t.Fatalf("unexpected remote result: %+v", result)
	}
	expectToolError(t, session, "get_attachment", map[string]any{"id": "remote", "generated_file_name": "missing.bin"}, "could not be read")
	expectToolError(t, session, "get_attachment", map[string]any{"id": "remote", "generated_file_name": "object.bin", "max_bytes": 2}, "exceeds max_bytes")
	if res, err := session.CallTool(t.Context(), &mcp.CallToolParams{Name: "check_email", Arguments: json.RawMessage(`{"id":"remote","assertions":{}}`)}); err == nil || !strings.Contains(err.Error(), "not enabled") {
		t.Fatalf("disabled check_email: %+v, %v", res, err)
	}
}
