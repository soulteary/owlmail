package mailserver

import (
	"strings"
	"testing"
)

func TestSQLiteMailboxIndexRejectsUnavailableCountAndPageSeparately(t *testing.T) {
	index := openTestIndex(t)
	if _, err := index.db.Exec("DROP TABLE mailbox_index_v2"); err != nil {
		t.Fatal(err)
	}
	items, count, err := index.Query(EmailQuery{Limit: 10})
	if items != nil || count != 0 || err == nil || !strings.Contains(err.Error(), "no such table") {
		t.Fatalf("missing count source = %+v, %d, %v", items, count, err)
	}
	if _, err := index.db.Exec("CREATE TABLE mailbox_index_v2(id TEXT); INSERT INTO mailbox_index_v2 VALUES('mail-id')"); err != nil {
		t.Fatal(err)
	}
	items, count, err = index.Query(EmailQuery{Limit: 10})
	if items != nil || count != 0 || err == nil || !strings.Contains(err.Error(), "no such column") {
		t.Fatalf("incompatible page source = %+v, %d, %v", items, count, err)
	}
	items, count, err = index.Query(EmailQuery{Limit: 0})
	if len(items) != 0 || count != 1 || err != nil {
		t.Fatalf("count-only snapshot = %+v, %d, %v", items, count, err)
	}
}

func TestSQLiteMailboxIndexRejectsOperationsAfterClose(t *testing.T) {
	index := openTestIndex(t)
	if err := index.Close(); err != nil {
		t.Fatal(err)
	}
	for _, op := range []func() error{
		func() error { return index.Rebuild(nil) },
		func() error { return index.Upsert(IndexedEmail{ID: "closed"}) },
		func() error { return index.Delete("closed") },
		index.Clear,
	} {
		if err := op(); err == nil || !strings.Contains(err.Error(), "database is closed") {
			t.Fatalf("closed index mutation returned %v", err)
		}
	}
	items, count, err := index.Query(EmailQuery{Limit: 1})
	if items != nil || count != 0 || err == nil || !strings.Contains(err.Error(), "database is closed") {
		t.Fatalf("closed index query = %+v, %d, %v", items, count, err)
	}
}
