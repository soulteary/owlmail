package mailbox

import (
	"context"
	"strings"
	"testing"
	"time"
)

func TestRetentionDoesNotInvokeDeletionBeforeJournalIsWritten(t *testing.T) {
	store := testStore(t)
	now := time.Now()
	route, err := store.EnsurePending(t.Context(), "main", "mail@example.test", 10)
	if err != nil {
		t.Fatal(err)
	}
	agePending(t, store, route.MailboxID, now.Add(-48*time.Hour))
	const reject = "CREATE TRIGGER reject_retention_plan BEFORE INSERT ON retention_journal BEGIN SELECT RAISE(ABORT,'retention journal unavailable'); END"
	if _, err := store.db.ExecContext(t.Context(), reject); err != nil {
		t.Fatal(err)
	}
	calls := 0
	apply := func(context.Context, PendingRetention) (PendingRetentionResult, error) {
		calls++
		return PendingRetentionResult{}, nil
	}
	if err := store.CleanupPending(t.Context(), now, 24*time.Hour, 24*time.Hour, apply); err == nil || !strings.Contains(err.Error(), "retention journal unavailable") || calls != 0 {
		t.Fatalf("failed plan called deletion %d times and returned %v", calls, err)
	}
	if _, err := store.db.ExecContext(t.Context(), "DROP TRIGGER reject_retention_plan"); err != nil {
		t.Fatal(err)
	}
	if err := store.CleanupPending(t.Context(), now, 24*time.Hour, 24*time.Hour, apply); err != nil || calls != 1 {
		t.Fatalf("retry called deletion %d times and returned %v", calls, err)
	}
}
