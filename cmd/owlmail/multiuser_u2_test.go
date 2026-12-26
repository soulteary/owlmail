//go:build multiuser_u1 && multiuser_u2

package main

import (
	"encoding/json"
	"os"
	"regexp"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/mailbox"
	"github.com/soulteary/owlmail/internal/mailserver"
)

// Run only in the private lab. The input is SMTP from the pinned mailer, never
// a fixture that writes messages straight into the store.
func TestU2Notifications(t *testing.T) {
	project := os.Getenv("OWLMAIL_U1_LAB")
	if !regexp.MustCompile("^owlmail-u0-[a-f0-9]{12}$").MatchString(project) || os.Geteuid() == 0 {
		t.Fatal("use the dedicated non-root U2 Compose runner")
	}
	var backends []*u1Backend
	for i, policy := range []mailbox.ClaimPolicy{mailbox.ExplicitHistory, mailbox.VerifiedEmail} {
		cfg := multiuserConfigForDomain(t, "example.test")
		cfg.IdentityTrustedProxies = "172.31.86.10/32"
		cfg.ClaimPolicy = string(policy)
		cfg.SMTPHost, cfg.SMTPPort = "0.0.0.0", 0
		cfg.SMTPSPort, cfg.SMTPSPortConfigured = 1465+i, true
		cfg.TLSCertFile, cfg.TLSKeyFile = "/ingress/smtp-cert.pem", "/ingress/smtp-key.pem"
		cfg.SystemSMTPAccountsFile = "/ingress/accounts.yaml"
		b := &u1Backend{cfg: cfg, port: 8080 + i}
		b.start(t)
		backends = append(backends, b)
	}
	if err := os.WriteFile("/tmp/u1-ready", []byte("finish"), 0600); err != nil {
		t.Fatal(err)
	}
	deadline := time.Now().Add(10 * time.Minute)
	for {
		if _, err := os.Stat("/tmp/u1-finish"); err == nil {
			break
		}
		if time.Now().After(deadline) {
			t.Fatal("notification matrix timeout")
		}
		time.Sleep(200 * time.Millisecond)
	}
	for _, b := range backends {
		// Each policy receives 4 copies before login, 4 after login and
		// 2 run-labeled controls. A removes one notification and its control.
		// Count pending copies too, so a misrouted delivery cannot go unnoticed.
		messages, total := b.server.QueryEmails(mailserver.EmailQuery{Limit: 20})
		if total != 8 {
			t.Fatal("unexpected total across pending and personal mailboxes")
		}
		verifyNotificationOwners(t, b, project, messages)
		b.stop(t)
	}
}

func verifyNotificationOwners(t *testing.T, b *u1Backend, project string, messages []*mailserver.Email) {
	t.Helper()
	owners := make(map[string]string)
	for _, user := range []string{"a", "b"} {
		id, err := b.server.MailboxControl().PersonalMailbox(t.Context(), "main", project+"-"+user)
		if err != nil || id == "" {
			t.Fatal("missing personal mailbox")
		}
		owners[user+"@example.test"] = id
	}
	a, other := owners["a@example.test"], owners["b@example.test"]
	if a == other {
		t.Fatal("personal mailbox collision")
	}
	explicit := b.cfg.ClaimPolicy == string(mailbox.ExplicitHistory)
	pending := make(map[string]string)
	for _, msg := range messages {
		owner := msg.Ownership
		if owner == nil || owner.MailboxID == "" || owner.IngestAccountID != "gorge" ||
			msg.Envelope == nil || len(msg.Envelope.To) != 1 || !slices.Equal(owner.MatchedRecipients, msg.Envelope.To) {
			t.Fatal("unexpected SMTP account or recipient metadata")
		}
		address := msg.Envelope.To[0]
		if explicit && strings.Contains(msg.Subject, "U2-pre-explicit-") {
			if owner.MailboxID == a || owner.MailboxID == other || owners[address] == "" ||
				(pending[address] != "" && pending[address] != owner.MailboxID) {
				t.Fatal("wrong retained mailbox")
			}
			pending[address] = owner.MailboxID
		} else if owner.MailboxID != owners[address] {
			t.Fatal("wrong personal mailbox")
		}
	}
	if explicit {
		if len(pending) != 2 || pending["a@example.test"] == pending["b@example.test"] {
			t.Fatal("pending mailbox collision")
		}
		verifyRetainedCalendar(t, b.server, messages)
	}
}

// Explicit-history deliberately hides these four messages from the browser.
// Compare them to the worker receipts inside the test process, after all
// personal mutations. No extra data path is registered on the public router.
func verifyRetainedCalendar(t *testing.T, server *mailserver.MailServer, messages []*mailserver.Email) {
	t.Helper()
	data, err := os.ReadFile("/tmp/u2-retained.json")
	if err != nil {
		t.Fatal(err)
	}
	var receipts map[string]map[string]struct{ Label, Attachment, SHA256 string }
	if err := json.Unmarshal(data, &receipts); err != nil {
		t.Fatal(err)
	}
	checked := 0
	for _, msg := range messages {
		if !strings.Contains(msg.Subject, "U2-pre-explicit-") {
			continue
		}
		if msg.Read || msg.Envelope == nil || len(msg.Envelope.To) != 1 || len(msg.Attachments) != 1 {
			t.Fatal("unexpected retained notification")
		}
		group := msg.Subject[strings.LastIndex(msg.Subject, "-")+1:]
		user := strings.ToUpper(strings.TrimSuffix(msg.Envelope.To[0], "@example.test"))
		receipt, ok := receipts[group][user]
		file := msg.Attachments[0]
		if !ok || !strings.HasSuffix(msg.Subject, receipt.Label) || !strings.Contains(msg.Text, receipt.Label) || file.FileName != receipt.Attachment {
			t.Fatal("incorrect retained message")
		}
		content, err := server.ReadEmailAttachment(t.Context(), msg.ID, file.GeneratedFileName, 1<<20)
		if err != nil || content.SHA256 != receipt.SHA256 {
			t.Fatal("incorrect retained invitation")
		}
		delete(receipts[group], user)
		checked++
	}
	if checked != 4 {
		t.Fatal("missing retained notifications")
	}
}
