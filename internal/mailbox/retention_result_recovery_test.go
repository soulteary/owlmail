package mailbox

import (
	"context"
	"strings"
	"testing"
	"time"
)

func TestPendingBatchRequiresDurableJournalBeforeCallback(t *testing.T) {
	store := testStore(t)
	now := time.Now().UTC()
	route := oldestPendingFixture(t, store, now)
	if _, err := store.db.ExecContext(t.Context(), "CREATE TRIGGER reject_retention_plan BEFORE INSERT ON retention_journal BEGIN SELECT RAISE(ABORT,'cannot persist retention plan'); END"); err != nil {
		t.Fatal(err)
	}
	callback := func(context.Context, PendingRetention) (PendingRetentionResult, bool, error) {
		t.Error("retention callback ran before its journal was durable")
		return PendingRetentionResult{}, true, nil
	}
	id, err := store.CleanupPendingBatch(t.Context(), now, 24*time.Hour, 24*time.Hour, "", callback)
	if id != route.MailboxID || err == nil || !strings.Contains(err.Error(), "cannot persist retention plan") {
		t.Fatalf("retention batch = %q, %v", id, err)
	}
	requireNoControlRows(t, store, "retention_journal")
}

func TestPendingRetentionKeepsJournalAfterInvalidCallbackResult(t *testing.T) {
	store := testStore(t)
	now := time.Now().UTC()
	route := oldestPendingFixture(t, store, now)
	id, err := store.CleanupPendingBatch(t.Context(), now, 24*time.Hour, 24*time.Hour, "", func(context.Context, PendingRetention) (PendingRetentionResult, bool, error) {
		return PendingRetentionResult{Deleted: -1}, true, nil
	})
	if id != route.MailboxID || err == nil || !strings.Contains(err.Error(), "invalid retention result") {
		t.Fatalf("invalid batch result = %q, %v", id, err)
	}
	assertPendingRetentionStillOwnsRoute(t, store, route)
	err = store.RunPendingRetention(t.Context(), func(context.Context, PendingRetention) (PendingRetentionResult, error) {
		return PendingRetentionResult{Remaining: -1}, nil
	})
	if err == nil || !strings.Contains(err.Error(), "invalid retention result") {
		t.Fatalf("invalid recovery result = %v", err)
	}
	assertPendingRetentionStillOwnsRoute(t, store, route)

	err = store.RunPendingRetention(t.Context(), func(context.Context, PendingRetention) (PendingRetentionResult, error) {
		return PendingRetentionResult{Remaining: 1}, nil
	})
	if err != nil {
		t.Fatal(err)
	}
	got, err := store.EnsurePending(t.Context(), route.Namespace, route.Address, 10)
	if err != nil || got.MailboxID != route.MailboxID {
		t.Fatalf("successful retry did not restore the nonempty route: %+v, %v", got, err)
	}
}

func oldestPendingFixture(t *testing.T, store *Store, now time.Time) Route {
	t.Helper()
	route, err := store.EnsurePending(t.Context(), "main", "old@example.test", 10)
	if err != nil {
		t.Fatal(err)
	}
	agePending(t, store, route.MailboxID, now.Add(-48*time.Hour))
	return route
}
