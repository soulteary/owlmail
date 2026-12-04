package mailserver

import (
	"errors"
	"io"
	"slices"
	"strings"
	"testing"
	"time"
)

func saveScopedMessage(t *testing.T, server *MailServer, id string) *ScopedMailbox {
	t.Helper()
	ownership := sampleOwnership()
	session := &Session{
		mailServer: server, from: "sender@example.com",
		to: []string{"alice@example.com", "bob@example.com"}, ownership: ownership,
	}
	if err := server.storeIncomingEmail(id, strings.NewReader(routedMessage), session); err != nil {
		t.Fatal(err)
	}
	view, err := server.MailboxView(ownership.MailboxID)
	if err != nil {
		t.Fatal(err)
	}
	return view
}

func TestScopedMailboxListsOnlyOwnedMail(t *testing.T) {
	server := isolatedServer(t, t.TempDir())
	owner := saveScopedMessage(t, server, "owned")
	saveScopedMessage(t, server, "neighbor")
	if got := owner.IDs(EmailQuery{}); !slices.Equal(got, []string{"owned"}) {
		t.Fatalf("IDs = %v", got)
	}
	previews, count := owner.Previews(EmailQuery{})
	if count != 1 || len(previews) != 1 || previews[0].ID != "owned" {
		t.Fatalf("previews = %+v, total = %d", previews, count)
	}
	email, err := owner.Get("owned")
	if err != nil || email.Source != "" || !slices.Equal(email.Envelope.To, []string{"alice@example.com"}) {
		t.Fatalf("projected mail = %+v, %v", email, err)
	}
	if _, err := owner.Get("neighbor"); !errors.Is(err, ErrEmailNotFound) {
		t.Fatalf("get another mailbox's message: %v", err)
	}

}

func TestScopedMailboxUpdatesOnlyOwnedMail(t *testing.T) {
	server := isolatedServer(t, t.TempDir())
	owner := saveScopedMessage(t, server, "owned")
	saveScopedMessage(t, server, "neighbor")

	if n, err := owner.Read([]string{"owned", "neighbor"}); n != 0 || !errors.Is(err, ErrEmailNotFound) {
		t.Fatalf("read mixed batch = %d, %v", n, err)
	}
	assertOwnedReadStats(t, owner, 0, 1)
	if n, err := owner.Read([]string{"owned"}); n != 1 || err != nil {
		t.Fatalf("mark read = %d, %v", n, err)
	}
	assertOwnedReadStats(t, owner, 1, 0)
	if n, err := owner.Delete([]string{"owned", "neighbor"}); n != 0 || !errors.Is(err, ErrEmailNotFound) {
		t.Fatalf("delete mixed batch = %d, %v", n, err)
	}
	if n, err := owner.Delete([]string{"owned"}); n != 1 || err != nil || len(owner.IDs(EmailQuery{})) != 0 {
		t.Fatalf("delete owned message = %d, %v", n, err)
	}
	if _, err := server.GetEmail("neighbor"); err != nil {
		t.Fatalf("neighbor disappeared: %v", err)
	}
}

func assertOwnedReadStats(t *testing.T, owner *ScopedMailbox, read, unread int) {
	t.Helper()
	if stats := owner.Stats(); stats["total"] != read+unread || stats["read"] != read || stats["unread"] != unread {
		t.Fatalf("mailbox stats = %+v, want read=%d unread=%d", stats, read, unread)
	}
}

func TestScopedMailboxOpensStoredMessageAndAttachment(t *testing.T) {
	server := isolatedServer(t, t.TempDir())
	owner := saveScopedMessage(t, server, "owned")
	other := saveScopedMessage(t, server, "neighbor")
	raw, size, err := owner.OpenRaw("owned")
	if err != nil {
		t.Fatal(err)
	}
	body, readErr := io.ReadAll(raw)
	if closeErr := raw.Close(); readErr != nil || closeErr != nil || size != int64(len(body)) || !strings.Contains(string(body), "Subject: routed") {
		t.Fatalf("raw message size = %d, read = %v, close = %v; message = %q", size, readErr, closeErr, body)
	}
	email, err := owner.Get("owned")
	if err != nil || len(email.Attachments) != 1 || email.Attachments[0].FileName != "test.txt" {
		t.Fatalf("mail attachment metadata = %+v, %v", email, err)
	}
	attachment, err := owner.OpenAttachment("owned", email.Attachments[0].GeneratedFileName)
	if err != nil {
		t.Fatal(err)
	}
	data, readErr := io.ReadAll(attachment.Body)
	if closeErr := attachment.Body.Close(); readErr != nil || closeErr != nil || strings.TrimSpace(string(data)) != "attachment" {
		t.Fatalf("attachment = %q, read = %v, close = %v", data, readErr, closeErr)
	}
	if _, _, err := other.OpenRaw("owned"); !errors.Is(err, ErrEmailNotFound) {
		t.Fatalf("read raw from another mailbox = %v", err)
	}
	if _, err := owner.OpenAttachment("owned", "absent.txt"); !errors.Is(err, ErrEmailNotFound) {
		t.Fatalf("read absent attachment = %v", err)
	}
}

func TestScopedMailboxWaitReplaysOwnedDeliveries(t *testing.T) {
	server := isolatedServer(t, t.TempDir())
	ownership := sampleOwnership()
	view, err := server.MailboxView(ownership.MailboxID)
	if err != nil {
		t.Fatal(err)
	}
	cursor, err := view.Cursor()
	if err != nil {
		t.Fatal(err)
	}
	other := saveScopedMessage(t, server, "neighbor")
	for _, id := range []string{"first", "next"} {
		message := &Email{Subject: "matched", Ownership: ownership, RunID: "workflow"}
		if err := server.SaveEmailToStore(id, false, &Envelope{To: []string{"alice@example.com"}}, message); err != nil {
			t.Fatal(err)
		}
	}
	if _, err := other.Wait(t.Context(), cursor, DeliveryFilter{}, 1, time.Second); !errors.Is(err, ErrInvalidCursor) {
		t.Fatalf("use another mailbox's cursor = %v", err)
	}
	filter := DeliveryFilter{RunID: "workflow"}
	for _, id := range []string{"first", "next"} {
		result, err := view.Wait(t.Context(), cursor, filter, 1, time.Second)
		if err != nil || result.TimedOut || len(result.Emails) != 1 || result.Emails[0].ID != id || result.Cursor == "" {
			t.Fatalf("delivery for %s = %+v, %v", id, result, err)
		}
		cursor = result.Cursor
	}
	result, err := view.Wait(t.Context(), cursor, filter, 1, time.Millisecond)
	if err != nil || !result.TimedOut || len(result.Emails) != 0 {
		t.Fatalf("wait without new mail = %+v, %v", result, err)
	}
}
