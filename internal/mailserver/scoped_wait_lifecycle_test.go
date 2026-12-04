package mailserver

import (
	"context"
	"errors"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"
)

func TestScopedWaitRejectsInvalidParametersBeforeRegistering(t *testing.T) {
	server := isolatedServer(t, t.TempDir())
	view, err := server.MailboxView(uuid.NewString())
	if err != nil {
		t.Fatal(err)
	}
	cursor, err := view.Cursor()
	if err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		name   string
		filter DeliveryFilter
		count  int
		wait   time.Duration
		text   string
	}{
		{"invalid filter", DeliveryFilter{RunID: "invalid run"}, 1, time.Second, "run_id"},
		{"invalid count", DeliveryFilter{}, 101, time.Second, "count or timeout"},
		{"invalid timeout", DeliveryFilter{}, 1, 121 * time.Second, "count or timeout"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if result, err := view.Wait(t.Context(), cursor, tc.filter, tc.count, tc.wait); err == nil || !strings.Contains(err.Error(), tc.text) || len(result.Emails) != 0 {
				t.Fatalf("wait result = %+v, error = %v", result, err)
			}
		})
	}
	server.storeMutex.RLock()
	waiters := server.deliveryWaiters
	server.storeMutex.RUnlock()
	if waiters != 0 {
		t.Fatalf("bad requests registered %d waiter(s)", waiters)
	}
}

func TestScopedWaitWakesOnCancellationAndMailboxClose(t *testing.T) {
	for _, reason := range []string{"cancel", "close"} {
		t.Run(reason, func(t *testing.T) {
			server := isolatedServer(t, t.TempDir())
			view, err := server.MailboxView(uuid.NewString())
			if err != nil {
				t.Fatal(err)
			}
			cursor, err := view.Cursor()
			if err != nil {
				t.Fatal(err)
			}
			ctx, cancel := context.WithTimeout(t.Context(), 5*time.Second)
			defer cancel()
			finished := make(chan error, 1)
			go func() {
				_, waitErr := view.Wait(ctx, cursor, DeliveryFilter{}, 1, time.Minute)
				finished <- waitErr
			}()
			waitForScopedWaiter(t, ctx, server, view.id)
			want := context.Canceled
			if reason == "close" {
				if err := server.Close(); err != nil {
					t.Fatal(err)
				}
				want = ErrMailboxClosed
			} else {
				cancel()
			}
			select {
			case err := <-finished:
				if !errors.Is(err, want) {
					t.Fatalf("wait error = %v, want %v", err, want)
				}
			case <-time.After(3 * time.Second):
				t.Fatal("waiter did not stop")
			}
			server.storeMutex.RLock()
			count := server.scopedWaiters[view.id]
			server.storeMutex.RUnlock()
			if count != 0 {
				t.Fatalf("waiter count after shutdown = %d", count)
			}
		})
	}
}

func waitForScopedWaiter(t *testing.T, ctx context.Context, server *MailServer, id string) {
	t.Helper()
	tick := time.NewTicker(time.Millisecond)
	defer tick.Stop()
	for {
		server.storeMutex.RLock()
		registered := server.scopedWaiters[id] == 1
		server.storeMutex.RUnlock()
		if registered {
			return
		}
		select {
		case <-ctx.Done():
			t.Fatal("waiter did not register")
		case <-tick.C:
		}
	}
}
