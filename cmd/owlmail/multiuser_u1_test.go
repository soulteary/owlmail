//go:build multiuser_u1

package main

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/api"
	"github.com/soulteary/owlmail/internal/config"
	"github.com/soulteary/owlmail/internal/identity"
	"github.com/soulteary/owlmail/internal/mailbox"
	"github.com/soulteary/owlmail/internal/mailserver"
)

// Only the disposable Compose test runs this binary. Each backend uses a
// separate temporary directory and the real proxy's connection address.
// No HTTP endpoint accepts fixture commands or creates identity assertions.
type u1Backend struct {
	cfg               *config.Config
	port              int
	server            *mailserver.MailServer
	smtpDone, webDone chan error
}

func (b *u1Backend) start(t *testing.T) {
	t.Helper()
	if config.ValidateModeRuntime(b.cfg) == nil {
		t.Fatal("public gate unexpectedly open")
	}
	server, err := createMailServer(b.cfg)
	if err != nil {
		t.Fatal(err)
	}
	b.server = server
	t.Cleanup(func() { _ = server.Close() })
	smtpReady := make(chan struct{})
	b.smtpDone = make(chan error, 1)
	go func() { b.smtpDone <- server.ListenWithReady(func() { close(smtpReady) }) }()
	waitExplicitListener(t, smtpReady, b.smtpDone)
	proxy, err := identity.NewProxy("main", []string{b.cfg.IdentityTrustedProxies}, "X-Auth-User", "X-Auth-Email", "X-Auth-Email-Verified")
	if err != nil {
		t.Fatal(err)
	}
	app, err := api.NewMultiuserAPIWithHTTPS(server, b.port, "0.0.0.0", false, "", "", api.MultiuserOptions{Proxy: proxy, Store: server.MailboxControl(), ClaimPolicy: mailbox.ClaimPolicy(b.cfg.ClaimPolicy)})
	if err != nil {
		t.Fatal(err)
	}
	if err = server.AddCloser(app); err != nil {
		t.Fatal(err)
	}
	ready := make(chan struct{})
	b.webDone = make(chan error, 1)
	go func() { b.webDone <- app.StartWithReady(func() { close(ready) }) }()
	waitExplicitListener(t, ready, b.webDone)
	// This loopback client is outside the configured proxy trust boundary.
	client := http.Client{Timeout: 3 * time.Second, Transport: &http.Transport{DisableKeepAlives: true}}
	resp, err := client.Get("http://127.0.0.1:" + strconv.Itoa(b.port) + "/api/v1/emails")
	if err != nil {
		t.Fatal(err)
	}
	_ = resp.Body.Close()
	if resp.StatusCode != http.StatusUnauthorized {
		t.Fatal("missing trusted identity must be rejected")
	}
}

func (b *u1Backend) stop(t *testing.T) {
	t.Helper()
	if err := b.server.Close(); err != nil {
		t.Fatal(err)
	}
	for _, done := range []chan error{b.smtpDone, b.webDone} {
		select {
		case err := <-done:
			if err != nil {
				t.Fatal(err)
			}
		case <-time.After(8 * time.Second):
			t.Fatal("test listener did not stop")
		}
	}
}

func (b *u1Backend) deliver(t *testing.T, alias, label string) {
	t.Helper()
	recipient := alias + "@example.test"
	c := historyRecipient(t, b.server, recipient)
	w, err := c.Data()
	if err != nil {
		t.Fatal(err)
	}
	_, err = io.WriteString(w, "From: sender@example.test\r\nTo: "+recipient+"\r\nSubject: "+label+"\r\n\r\nU1 test message")
	if err != nil {
		t.Fatal(err)
	}
	if err = w.Close(); err != nil {
		t.Fatal(err)
	}
	if err = c.Quit(); err != nil {
		t.Fatal(err)
	}
}

// Run the same offline inspect / plan / confirm flow as recipient-route. The
// only target is the test-owned authority in this backend's t.TempDir().
func (b *u1Backend) change(t *testing.T, action, alias, project string) {
	t.Helper()
	args := []string{"-control-database", b.cfg.ControlDatabase, "-identity-namespace", "main", "-address", alias + "@example.test"}
	call := func(out any) {
		t.Helper()
		var buf bytes.Buffer
		if err := runRecipientRoute(context.Background(), args, &buf, io.Discard); err != nil {
			t.Fatal(err)
		}
		if err := json.Unmarshal(buf.Bytes(), out); err != nil {
			t.Fatal(err)
		}
	}
	var current mailbox.OperatorRoute
	call(&current)
	if current.Subject != project+"-"+alias || current.ID == "" {
		t.Fatal("unexpected original owner")
	}
	args = append(args, "-action", action, "-expected-route-id", current.ID, "-expected-revision", strconv.FormatInt(current.Revision, 10), "-reason", "U1 isolated address rotation")
	if action == "reassign" {
		args = append(args, "-target-subject", project+"-b")
	}
	var plan, applied mailbox.RouteChangePlan
	call(&plan)
	if plan.Applied || plan.Confirmation == "" || plan.NextRevision != current.Revision+1 {
		t.Fatal("unexpected operator plan")
	}
	args = append(args, "-apply", "-offline", "-confirm-plan", plan.Confirmation)
	call(&applied)
	if !applied.Applied || applied.AuditID == "" || applied.NextRevision != plan.NextRevision {
		t.Fatal("missing route change audit")
	}
}

// A UI list alone cannot distinguish hidden history from lost mail.
func (b *u1Backend) verifyStored(t *testing.T, project string) {
	t.Helper()
	owner := func(label string) string {
		t.Helper()
		id, err := b.server.MailboxControl().PersonalMailbox(context.Background(), "main", project+"-"+label)
		if err != nil || id == "" {
			t.Fatal("missing personal mailbox")
		}
		return id
	}
	a, other := owner("a"), owner("b")
	if a == other {
		t.Fatal("mailbox collision")
	}
	expected := map[string]string{"past-a": a, "future-a": a, "past-b": other, "future-b": other,
		"past-new": a, "future-new": a, "reassigned": other}
	messages, total := b.server.QueryEmails(mailserver.EmailQuery{Limit: 10})
	if total != len(expected) || len(messages) != total {
		t.Fatal("incorrect durable message count")
	}
	for _, msg := range messages {
		want, ok := expected[msg.Subject]
		if !ok || msg.Ownership == nil || msg.Ownership.MailboxID == "" {
			t.Fatal("missing or duplicate delivery")
		}
		got := msg.Ownership.MailboxID
		if b.cfg.ClaimPolicy == string(mailbox.ExplicitHistory) && strings.HasPrefix(msg.Subject, "past-") {
			if got == a || got == other {
				t.Fatal("retained history became personal")
			}
		} else if got != want {
			t.Fatal("wrong durable owner")
		}
		delete(expected, msg.Subject)
	}
}

func TestU1IdentityLab(t *testing.T) {
	project := os.Getenv("OWLMAIL_U1_LAB")
	if !regexp.MustCompile("^owlmail-u0-[a-f0-9]{12}$").MatchString(project) || os.Geteuid() == 0 {
		t.Fatal("use the dedicated non-root U1 Compose runner")
	}
	var backends []*u1Backend
	for i, policy := range []mailbox.ClaimPolicy{mailbox.ExplicitHistory, mailbox.VerifiedEmail} {
		cfg := multiuserConfigForDomain(t, "example.test")
		cfg.IdentityTrustedProxies = "172.31.86.10/32"
		cfg.ClaimPolicy = string(policy)
		cfg.SMTPPort, cfg.SMTPHost = 0, "127.0.0.1"
		b := &u1Backend{cfg: cfg, port: 8080 + i}
		b.start(t)
		b.deliver(t, "a", "past-a")
		b.deliver(t, "b", "past-b")
		backends = append(backends, b)
	}
	// Only the operator on the container control plane can advance the test.
	// Every phase has a bounded wait. A missing browser step cannot pass.
	for _, next := range []string{"future", "restart", "block", "reassign", "reopen", "finish"} {
		marker := "/tmp/u1-" + next
		if err := os.WriteFile("/tmp/u1-ready", []byte(next), 0600); err != nil {
			t.Fatal(err)
		}
		deadline := time.Now().Add(180 * time.Second)
		for {
			if _, err := os.Stat(marker); err == nil {
				break
			}
			if time.Now().After(deadline) {
				t.Fatal("timed out waiting for", next)
			}
			time.Sleep(100 * time.Millisecond)
		}
		for _, b := range backends {
			if next == "future" {
				b.deliver(t, "a", "future-a")
				b.deliver(t, "b", "future-b")
				continue
			}
			if next == "finish" {
				b.verifyStored(t, project)
				b.stop(t)
				continue
			}
			b.stop(t)
			if next == "block" || next == "reassign" {
				if err := os.CopyFS(t.TempDir(), os.DirFS(filepath.Dir(b.cfg.ControlDatabase))); err != nil {
					t.Fatal(err)
				}
				b.change(t, next, "a", project)
				if next == "block" {
					b.change(t, next, "b", project)
				}
			}
			b.start(t)
			if next == "block" {
				b.deliver(t, "new", "past-new")
			}
			if next == "reassign" {
				b.deliver(t, "new", "future-new")
				b.deliver(t, "a", "reassigned")
			}
		}
	}
}
