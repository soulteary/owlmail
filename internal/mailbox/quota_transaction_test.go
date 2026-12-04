package mailbox

import (
	"errors"
	"strings"
	"testing"
	"time"
)

func TestSMTPQuotaRollsBackWhenCounterWriteFails(t *testing.T) {
	for _, table := range []string{"smtp_quota_clock", "smtp_attempt_quota"} {
		t.Run(table, func(t *testing.T) {
			store := testStore(t)
			reject := "CREATE TRIGGER fail_attempt BEFORE INSERT ON " + table + " BEGIN SELECT RAISE(ABORT, 'temporary quota write failure'); END"
			if _, err := store.db.ExecContext(t.Context(), reject); err != nil {
				t.Fatal(err)
			}
			at := time.Unix(1800000000, 0)
			if err := store.ConsumeAttempt(t.Context(), "auth", "", "", 1, at); err == nil || !strings.Contains(err.Error(), "temporary quota write failure") {
				t.Fatalf("failed quota write returned %v", err)
			}
			requireNoControlRows(t, store, "smtp_quota_clock", "smtp_attempt_quota")
			if _, err := store.db.ExecContext(t.Context(), "DROP TRIGGER fail_attempt"); err != nil {
				t.Fatal(err)
			}
			if err := store.ConsumeAttempt(t.Context(), "auth", "", "", 1, at); err != nil {
				t.Fatal(err)
			}
			if err := store.ConsumeAttempt(t.Context(), "auth", "", "", 1, at); !errors.Is(err, ErrAttemptQuota) {
				t.Fatalf("second attempt after recovery returned %v", err)
			}
		})
	}
}

func TestSMTPQuotaRejectsInvalidScopeAndClockWithoutMutatingState(t *testing.T) {
	store := testStore(t)
	at := time.Unix(1800000000, 0)
	for _, tc := range []struct {
		kind, namespace, account string
		limit                    int
		now                      time.Time
	}{
		{"auth", "", "", 0, at},
		{"auth", "", "", 1, time.Time{}},
		{"auth", "", "", 1, time.Unix(-1, 0)},
		{"rcpt", "main", "", 1, at},
		{"rcpt", " main ", "relay", 1, at},
		{"unknown", "", "", 1, at},
	} {
		if err := store.ConsumeAttempt(t.Context(), tc.kind, tc.namespace, tc.account, tc.limit, tc.now); err == nil {
			t.Fatalf("quota accepted invalid input %+v", tc)
		}
	}
	requireNoControlRows(t, store, "smtp_quota_clock", "smtp_attempt_quota")
}
