package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestMailboxReloadRetainsSourcesWhenDerivedIndexFails(t *testing.T) {
	dir := t.TempDir()
	index := openTestIndex(t)
	server, err := NewMailServerWithOptions(0, "127.0.0.1", dir, ServerOptions{MailboxIndex: index})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = server.Close() })
	const message = "Subject: retained\r\n\r\nfixture"
	path := filepath.Join(dir, "retained.eml")
	writeMigrationTestFile(t, path, message)
	if err := server.LoadMailsFromDirectory(); err != nil {
		t.Fatal(err)
	}
	if _, err := index.db.Exec("DROP TABLE mailbox_index_v2"); err != nil {
		t.Fatal(err)
	}
	if err := server.LoadMailsFromDirectory(); err == nil || !strings.Contains(err.Error(), "rebuild mailbox index after reload") {
		t.Fatalf("reload error = %v", err)
	}
	if server.mailboxIndexReady.Load() {
		t.Fatal("rejected rebuild left the derived index enabled")
	}
	mails, count := server.QueryEmailPreviews(EmailQuery{Text: "retained", Limit: 10})
	if count != 1 || len(mails) != 1 || mails[0].ID != "retained" {
		t.Fatalf("authoritative mailbox fallback = %+v, count=%d", mails, count)
	}
	if raw, err := os.ReadFile(path); err != nil || string(raw) != message {
		t.Fatalf("derived index failure changed source: %q, %v", raw, err)
	}
}

func TestMailboxReloadReturnsPartialErrorAndPreservesRejectedSource(t *testing.T) {
	dir := t.TempDir()
	server, err := NewMailServer(0, "127.0.0.1", dir)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = server.Close() })
	unavailable := errors.New("store temporarily unavailable")
	server.beforeStoreCommit = func(record *Email) error {
		if record.ID == "retry" {
			return unavailable
		}
		return nil
	}
	const retryMessage = "Subject: retry\r\n\r\nfixture"
	path := filepath.Join(dir, "retry.eml")
	writeMigrationTestFile(t, path, retryMessage)
	writeMigrationTestFile(t, filepath.Join(dir, "valid.eml"), "Subject: valid\r\n\r\nfixture")
	if err := server.LoadMailsFromDirectory(); !errors.Is(err, unavailable) || !strings.Contains(err.Error(), "restore email retry") {
		t.Fatalf("reload error = %v", err)
	}
	if mails := server.GetAllEmail(); len(mails) != 1 || mails[0].ID != "valid" {
		t.Fatalf("partial reload produced unexpected mailbox %+v", mails)
	}
	if raw, err := os.ReadFile(path); err != nil || string(raw) != retryMessage {
		t.Fatalf("partial reload changed rejected source: %q, %v", raw, err)
	}
	server.beforeStoreCommit = nil
	if err := server.LoadMailsFromDirectory(); err != nil {
		t.Fatal(err)
	}
	if mails := server.GetAllEmail(); len(mails) != 2 {
		t.Fatalf("retry left incomplete mailbox %+v", mails)
	}
}
