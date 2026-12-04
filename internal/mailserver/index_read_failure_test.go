package mailserver

import "testing"

func TestSQLiteIndexRejectsCorruptReadFlagWithoutPartialPage(t *testing.T) {
	index := openTestIndex(t)
	first := IndexedEmail{ID: "a", Read: true}
	second := IndexedEmail{ID: "b", Read: false}
	if err := index.Rebuild([]IndexedEmail{first, second}); err != nil {
		t.Fatal(err)
	}
	if _, err := index.db.Exec("UPDATE mailbox_index_v2 SET is_read='invalid' WHERE id=?", second.ID); err != nil {
		t.Fatal(err)
	}
	items, total, err := index.Query(EmailQuery{SortBy: "arrival", SortOrder: "asc", Limit: 10})
	if err == nil || len(items) != 0 || total != 0 {
		t.Fatalf("corrupt record returned incomplete page=%+v count=%d err=%v", items, total, err)
	}
	if err := index.Upsert(second); err != nil {
		t.Fatal(err)
	}
	items, total, err = index.Query(EmailQuery{SortBy: "arrival", SortOrder: "asc", Limit: 10})
	if err != nil || len(items) != 2 || total != 2 || items[0].ID != first.ID || !items[0].Read || items[1].ID != second.ID || items[1].Read {
		t.Fatalf("repaired index page=%+v count=%d err=%v", items, total, err)
	}
}
