package mailbox

import (
	"errors"
	"strings"
	"testing"
	"time"
)

func TestSMTPQuotaDoesNotAdvanceWatermarkWhenPruningFails(t *testing.T) {
	store := testStore(t)
	old := time.Unix(1800000000, 0)
	if err := store.ConsumeAttempt(t.Context(), "auth", "", "", 1, old); err != nil {
		t.Fatal(err)
	}
	const refuse = "CREATE TRIGGER reject_quota_prune BEFORE DELETE ON smtp_attempt_quota BEGIN SELECT RAISE(ABORT,'quota prune unavailable'); END"
	if _, err := store.db.ExecContext(t.Context(), refuse); err != nil {
		t.Fatal(err)
	}
	newWindow := old.Add(48 * time.Hour)
	err := store.ConsumeAttempt(t.Context(), "auth", "", "", 1, newWindow)
	if err == nil || !strings.Contains(err.Error(), "quota prune unavailable") {
		t.Fatalf("failed prune returned %v", err)
	}
	var window int64
	if err := store.db.QueryRowContext(t.Context(), "SELECT last_window FROM smtp_quota_clock WHERE id=1").Scan(&window); err != nil || window != old.Unix()/60 {
		t.Fatalf("watermark advanced after failure: %d, %v", window, err)
	}
	if err := store.ConsumeAttempt(t.Context(), "auth", "", "", 1, old); !errors.Is(err, ErrAttemptQuota) {
		t.Fatalf("old window reopened after failure: %v", err)
	}
	if _, err := store.db.ExecContext(t.Context(), "DROP TRIGGER reject_quota_prune"); err != nil {
		t.Fatal(err)
	}
	if err := store.ConsumeAttempt(t.Context(), "auth", "", "", 1, newWindow); err != nil {
		t.Fatalf("new window after recovery: %v", err)
	}
}
