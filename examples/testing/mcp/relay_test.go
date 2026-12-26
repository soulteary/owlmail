package agentexample

import (
	"context"
	"crypto/rand"
	"net"
	"net/http"
	"net/textproto"
	"net/url"
	"strings"
	"testing"
	"time"

	"github.com/modelcontextprotocol/go-sdk/mcp"
)

// Answer readiness probes (EHLO, QUIT). On an actual relay, stop at MAIL
// FROM and hold the source in use without ever accepting recipients or DATA.
func holdRelay(ctx context.Context, sink *net.TCPListener, active chan<- struct{}) {
	for {
		conn, err := sink.AcceptTCP()
		if err != nil {
			return
		}
		smtp := textproto.NewConn(conn)
		if conn.SetDeadline(time.Now().Add(5*time.Second)) != nil || smtp.PrintfLine("220 localhost") != nil {
			_ = smtp.Close()
			return
		}
		hello, err := smtp.ReadLine()
		if err != nil || !strings.HasPrefix(hello, "EHLO ") || smtp.PrintfLine("250 localhost") != nil {
			_ = smtp.Close()
			return
		}
		command, err := smtp.ReadLine()
		if err == nil && command == "QUIT" {
			_ = smtp.PrintfLine("221 Bye")
			_ = smtp.Close()
			continue
		}
		if err == nil && strings.HasPrefix(command, "MAIL FROM:") {
			close(active)
			<-ctx.Done()
		}
		_ = smtp.Close()
		return
	}
}

func testRelayConflict(t *testing.T, binary string) {
	sink, err := net.ListenTCP("tcp4", &net.TCPAddr{IP: net.ParseIP(loopback)})
	if err != nil {
		t.Fatal("could not reserve loopback SMTP port")
	}
	defer func() { _ = sink.Close() }()
	active := make(chan struct{})
	relayCtx, stop := context.WithTimeout(t.Context(), 30*time.Second)
	defer stop()
	go holdRelay(relayCtx, sink, active)
	_, port, err := net.SplitHostPort(sink.Addr().String())
	if err != nil {
		t.Fatal("missing loopback SMTP port")
	}
	inbox := startInbox(t, binary, "http", "-mcp-extra-tools", "delete_email",
		"-outgoing-host", loopback, "-outgoing-port", port, "-outgoing-tls-mode", "plain")
	session := inbox.connect(t, "http")
	defer func() { _ = session.Close() }()
	requireTools(t, session, "delete_email")

	run := rand.Text()
	const recipient = "relay@example.test"
	inbox.send(t, run, recipient, "Relay source", plainMessage("Source"))
	inbox.send(t, run, recipient, "Keep too", plainMessage("Neighbor"))
	list := call[page](t, session, "search_emails", map[string]any{"run_id": run, "query": "Relay source"})
	if len(list.Emails) != 1 || list.Emails[0].ID == "" || list.Emails[0].Subject != "Relay source" {
		t.Fatal("could not select the relay source")
	}
	id := list.Emails[0].ID
	preview := call[deletion](t, session, "delete_email", map[string]any{"id": id})
	if !preview.matches(id, true, true, false) {
		t.Fatal("expected a deletable source before relay started")
	}

	status := inbox.request(t.Context(), http.MethodPost, "/emails/"+url.PathEscape(id)+"/actions/relay", nil, nil)
	if status != http.StatusAccepted {
		t.Fatalf("expected queued loopback relay, HTTP %d", status)
	}
	select {
	case <-active:
	case <-time.After(5 * time.Second):
		t.Fatal("loopback relay did not start")
	}

	// A new job can start between an approved preview and the commit.
	ctx, cancel := context.WithTimeout(t.Context(), 5*time.Second)
	defer cancel()
	rejected, err := session.CallTool(ctx, &mcp.CallToolParams{
		Name: "delete_email", Arguments: map[string]any{"id": id, "dry_run": false},
	})
	if err != nil || rejected == nil || !rejected.IsError || len(rejected.Content) != 1 {
		t.Fatal("expected deletion to recheck relay protection")
	}
	message, ok := rejected.Content[0].(*mcp.TextContent)
	if !ok || !strings.Contains(message.Text, "source_in_use") {
		t.Fatal("expected a source-in-use error")
	}
	blocked := call[deletion](t, session, "delete_email", map[string]any{"id": id})
	if !blocked.matches(id, true, false, false) || blocked.Reason != "source_in_use" {
		t.Fatal("preview must also report relay protection")
	}
	var conflict struct{ Code string }
	status = inbox.request(t.Context(), http.MethodDelete, "/test-runs/"+run+"/emails", nil, &conflict)
	if status != http.StatusConflict || conflict.Code != "RELAY_FAILED" {
		t.Fatal("expected HTTP 409 while the relay uses this run")
	}
	inbox.requireUnread(t, 2)
}
