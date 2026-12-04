package mailbox

import (
	"context"
	"strings"
	"testing"
)

func TestPendingMergeRollsBackStateWhenJournalCannotCommit(t *testing.T) {
	store := testStore(t)
	result, source := plannedMerge(t, store)
	const reject = "CREATE TRIGGER reject_merge_commit BEFORE UPDATE ON merge_journal WHEN NEW.state='complete' BEGIN SELECT RAISE(ABORT,'journal write unavailable'); END"
	if _, err := store.db.ExecContext(t.Context(), reject); err != nil {
		t.Fatal(err)
	}
	calls := 0
	apply := func(_ context.Context, merge Merge) error {
		calls++
		if merge.ID != result.MergeID || merge.SourceID != source.MailboxID || merge.TargetID != result.MailboxID {
			t.Fatalf("incorrect pending merge: %+v", merge)
		}
		return nil
	}
	if err := store.RunPendingMerges(t.Context(), apply); err == nil || !strings.Contains(err.Error(), "journal write unavailable") {
		t.Fatalf("merge with failed journal write returned %v", err)
	}
	assertPendingMergeSourceIntact(t, store, source.MailboxID, result.MergeID)
	if _, err := store.db.ExecContext(t.Context(), "DROP TRIGGER reject_merge_commit"); err != nil {
		t.Fatal(err)
	}
	if err := store.RunPendingMerges(t.Context(), apply); err != nil {
		t.Fatalf("retry after journal recovery: %v", err)
	}
	if pending, err := store.PendingMerges(t.Context()); err != nil || len(pending) != 0 || calls != 2 {
		t.Fatalf("pending=%+v, applied=%d, error=%v", pending, calls, err)
	}
}

func assertPendingMergeSourceIntact(t *testing.T, store *Store, source, merge string) {
	t.Helper()
	pending, err := store.PendingMerges(t.Context())
	if err != nil || len(pending) != 1 || pending[0].ID != merge {
		t.Fatalf("fault changed the durable journal: %+v, %v", pending, err)
	}
	var state string
	if err := store.db.QueryRowContext(t.Context(), "SELECT state FROM mailbox WHERE id=?", source).Scan(&state); err != nil || state != "pending" {
		t.Fatalf("fault committed source state %q, %v", state, err)
	}
}
