package mailserver

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func openTestIndex(t *testing.T) *SQLiteMailboxIndex {
	t.Helper()
	index, err := NewSQLiteMailboxIndex(filepath.Join(t.TempDir(), "index.sqlite"))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = index.Close() })
	return index
}

func TestIndexRebuildFailureLeavesPreviousSnapshotAvailable(t *testing.T) {
	index := openTestIndex(t)
	now := time.Unix(1700000000, 321)
	previous := IndexedEmail{ID: "known", MessageTime: now, ReceivedAt: now, SubjectSearch: "previous"}
	if err := index.Upsert(previous); err != nil {
		t.Fatal(err)
	}
	if _, err := index.db.Exec(`CREATE TRIGGER reject_bad BEFORE INSERT ON mailbox_index_v2 WHEN NEW.id='blocked' BEGIN SELECT RAISE(ABORT,'fixture index write rejected'); END`); err != nil {
		t.Fatal(err)
	}
	if err := index.Rebuild([]IndexedEmail{{ID: "replacement"}, {ID: "blocked"}}); err == nil || !strings.Contains(err.Error(), "fixture index write rejected") {
		t.Fatalf("rebuild error = %v", err)
	}
	result, total, err := index.Query(EmailQuery{Limit: 10})
	if err != nil || total != 1 || len(result) != 1 || result[0].ID != previous.ID {
		t.Fatalf("rejected rebuild left %+v, total %d, %v", result, total, err)
	}
	page, count, err := index.Query(EmailQuery{Text: "PREVIOUS", Limit: 0})
	if err != nil || count != 1 || len(page) != 0 {
		t.Fatalf("count-only query = %+v, total %d, %v", page, count, err)
	}
}

func TestMailboxQueriesFallBackToStoredMailAfterSQLiteFailure(t *testing.T) {
	index := openTestIndex(t)
	server, err := NewMailServerWithOptions(1025, "localhost", t.TempDir(), ServerOptions{MailboxIndex: index})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = server.Close() })
	if err := server.storeIncomingEmail("recoverable", strings.NewReader("Subject: index fallback\r\n\r\nfixture"), nil); err != nil {
		t.Fatal(err)
	}
	if _, err := index.db.Exec("DROP TABLE mailbox_index_v2"); err != nil {
		t.Fatal(err)
	}
	got, total := server.QueryEmailPreviews(EmailQuery{Text: "index fallback", Limit: 1})
	if total != 1 || len(got) != 1 || got[0].ID != "recoverable" {
		t.Fatalf("fall back to mailbox returned %+v, total %d", got, total)
	}
	if _, err := os.ReadFile(filepath.Join(server.mailDir, "recoverable.eml")); err != nil {
		t.Fatal(err)
	}
}

func TestIndexStartupRejectsUnusableStorageWithoutRewritingIt(t *testing.T) {
	dir := t.TempDir()
	const payload = "this file is not a SQLite index"
	path := filepath.Join(dir, "index.sqlite")
	if err := os.WriteFile(path, []byte(payload), 0600); err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct{ path, detail string }{
		{"", "path cannot be empty"},
		{dir, "create SQLite mailbox index"},
		{filepath.Join(path, "nested.sqlite"), "create SQLite mailbox index directory"},
		{path, "initialize SQLite mailbox index"},
	} {
		index, err := NewSQLiteMailboxIndex(tc.path)
		if index != nil {
			_ = index.Close()
			t.Fatalf("unusable path accepted: %q", tc.path)
		}
		if err == nil || !strings.Contains(err.Error(), tc.detail) {
			t.Fatalf("index %q error = %v, want %q", tc.path, err, tc.detail)
		}
	}
	if got, err := os.ReadFile(path); err != nil || string(got) != payload {
		t.Fatalf("index input changed: %q, %v", got, err)
	}
}
