package mailbox

import (
	"context"
	"errors"
	"strings"
	"testing"
	"time"
)

func TestPendingRetentionRollsBackRetirementWhenAuditWriteFails(t *testing.T) {
	store := testStore(t)
	now := time.Now().UTC()
	route, err := store.EnsurePending(t.Context(), "main", "retained@example.test", 10)
	if err != nil {
		t.Fatal(err)
	}
	agePending(t, store, route.MailboxID, now.Add(-48*time.Hour))
	if _, err := store.db.ExecContext(t.Context(), "CREATE TRIGGER reject_audit BEFORE INSERT ON retention_audit BEGIN SELECT RAISE(ABORT,'fixture audit unavailable'); END"); err != nil {
		t.Fatal(err)
	}
	apply := func(context.Context, PendingRetention) (PendingRetentionResult, error) {
		return PendingRetentionResult{}, nil
	}
	err = store.CleanupPending(t.Context(), now, 24*time.Hour, 24*time.Hour, apply)
	if err == nil || !strings.Contains(err.Error(), "fixture audit unavailable") {
		t.Fatalf("retention returned %v", err)
	}
	assertPendingRetentionStillOwnsRoute(t, store, route)
	if _, err := store.db.ExecContext(t.Context(), "DROP TRIGGER reject_audit"); err != nil {
		t.Fatal(err)
	}
	if err := store.RunPendingRetention(t.Context(), apply); err != nil {
		t.Fatal(err)
	}
	next, err := store.EnsurePending(t.Context(), route.Namespace, route.Address, 10)
	if err != nil || next.MailboxID == route.MailboxID {
		t.Fatalf("retired source was reused: %+v, %v", next, err)
	}
}

func assertPendingRetentionStillOwnsRoute(t *testing.T, store *Store, route Route) {
	t.Helper()
	if _, err := store.EnsurePending(t.Context(), route.Namespace, route.Address, 10); !errors.Is(err, ErrRetentionPending) {
		t.Fatalf("failed retirement removed the pending fence: %v", err)
	}
	var liveRoute int
	if err := store.db.QueryRowContext(t.Context(), "SELECT count(*) FROM recipient_route WHERE mailbox_id=?", route.MailboxID).Scan(&liveRoute); err != nil || liveRoute != 1 {
		t.Fatalf("failed retirement removed the original route: %d, %v", liveRoute, err)
	}
	requireNoControlRows(t, store, "retention_audit")
}

func TestPendingRetentionValidatesLimitsAndRejectsAbortedContext(t *testing.T) {
	store := testStore(t)
	now := time.Now()
	apply := func(context.Context, PendingRetention) (PendingRetentionResult, error) {
		t.Fatal("invalid sweep reached the cleanup callback")
		return PendingRetentionResult{}, nil
	}
	for _, tc := range []struct {
		now        time.Time
		keep, idle time.Duration
	}{
		{time.Time{}, time.Hour, time.Hour},
		{now, time.Hour, 0},
		{now, -time.Second, time.Hour},
	} {
		err := store.CleanupPending(t.Context(), tc.now, tc.keep, tc.idle, apply)
		if err == nil || !strings.Contains(err.Error(), "positive pending retention limits") {
			t.Fatalf("retention with invalid limits = %v", err)
		}
	}
	ctx, cancel := context.WithCancel(t.Context())
	cancel()
	if err := store.CleanupPending(ctx, now, time.Hour, time.Hour, apply); !errors.Is(err, context.Canceled) {
		t.Fatalf("aborted retention returned %v", err)
	}
}
