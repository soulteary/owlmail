package mailbox

import (
	"context"
	"strings"
	"testing"
)

func TestMergeBatchPreservesPendingJournalAfterFailedCommit(t *testing.T) {
	store := testStore(t)
	result, source := plannedMerge(t, store)
	const reject = "CREATE TRIGGER reject_merge_batch BEFORE UPDATE ON merge_journal WHEN NEW.state='complete' BEGIN SELECT RAISE(ABORT,'batch journal temporarily unavailable'); END"
	if _, err := store.db.ExecContext(t.Context(), reject); err != nil {
		t.Fatal(err)
	}
	applied := 0
	apply := func(_ context.Context, item Merge) (bool, error) {
		applied++
		if item.ID != result.MergeID || item.SourceID != source.MailboxID {
			t.Fatalf("unexpected merge batch: %+v", item)
		}
		return true, nil
	}
	id, err := store.RunMergeBatch(t.Context(), result.MailboxID, "", apply)
	if id != result.MergeID || err == nil || !strings.Contains(err.Error(), "batch journal temporarily unavailable") {
		t.Fatalf("failed batch returned %q, %v", id, err)
	}
	pending, err := store.PendingMerges(t.Context())
	if err != nil || len(pending) != 1 || pending[0].SourceID != source.MailboxID {
		t.Fatalf("failed commit changed durable pending state: %+v, %v", pending, err)
	}
	if _, err := store.db.ExecContext(t.Context(), "DROP TRIGGER reject_merge_batch"); err != nil {
		t.Fatal(err)
	}
	id, err = store.RunMergeBatch(t.Context(), result.MailboxID, "", apply)
	if err != nil || id != result.MergeID || applied != 2 {
		t.Fatalf("retry returned %q, applied=%d, error=%v", id, applied, err)
	}
}
