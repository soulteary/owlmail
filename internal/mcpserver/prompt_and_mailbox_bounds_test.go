package mcpserver

import (
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

func TestMCPServiceRequiresMailbox(t *testing.T) {
	opts := Options{SessionTimeout: time.Minute, ShutdownTimeout: time.Second}
	if service, err := New(nil, opts); service != nil || err == nil || !strings.Contains(err.Error(), "mail server is nil") {
		t.Fatalf("MCP without mailbox = %+v, %v", service, err)
	}
}

func TestMCPDeliveryPromptIncludesFiltersAndRejectsInvalidTimeout(t *testing.T) {
	service := newTestService(t, newTestMailbox(t), 10*time.Second)
	server := httptest.NewServer(service)
	t.Cleanup(server.Close)
	session := connectTestClient(t, server.URL)
	t.Cleanup(func() { _ = session.Close() })
	args := map[string]string{"recipient": "recipient@example.test", "subject": "build status", "text": "ready", "timeout_seconds": "3"}
	prompt, err := session.GetPrompt(t.Context(), &mcp.GetPromptParams{Name: "wait_for_delivery", Arguments: args})
	if err != nil || len(prompt.Messages) != 1 {
		t.Fatalf("delivery prompt = %+v, %v", prompt, err)
	}
	text, ok := prompt.Messages[0].Content.(*mcp.TextContent)
	if !ok || !strings.Contains(text.Text, `to="recipient@example.test"`) ||
		!strings.Contains(text.Text, `subject="build status"`) || !strings.Contains(text.Text, `text="ready"`) ||
		!strings.Contains(text.Text, "timeout_seconds=3") {
		t.Fatalf("delivery prompt content = %#v", prompt.Messages[0].Content)
	}
	args["timeout_seconds"] = "0"
	if _, err := session.GetPrompt(t.Context(), &mcp.GetPromptParams{Name: "wait_for_delivery", Arguments: args}); err == nil {
		t.Fatal("delivery prompt accepted a zero wait timeout")
	}
}
