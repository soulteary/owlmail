package mailserver

import (
	"context"
	"errors"
	"testing"
	"time"
)

func TestStandaloneDeliveryWaitCapacityAndMailboxShutdown(t *testing.T) {
	server := storageAccountingServer(t)
	ctx, cancel := context.WithTimeout(t.Context(), 5*time.Second)
	defer cancel()
	cursor := server.DeliveryCursor()
	const limit = 64
	results := make(chan error, limit)
	for range limit {
		go func() {
			_, err := server.WaitDeliveries(ctx, cursor, DeliveryFilter{}, 1, time.Minute)
			results <- err
		}()
	}
	waitForStandaloneWaiterCount(t, ctx, server, limit)
	if _, err := server.WaitDeliveries(ctx, cursor, DeliveryFilter{}, 1, time.Minute); !errors.Is(err, ErrWaitCapacity) {
		t.Fatalf("over-capacity wait = %v", err)
	}
	if err := server.Close(); err != nil {
		t.Fatal(err)
	}
	for range limit {
		select {
		case err := <-results:
			if !errors.Is(err, ErrMailboxClosed) {
				t.Fatalf("wait after shutdown = %v", err)
			}
		case <-ctx.Done():
			t.Fatal("a waiter did not wake on shutdown")
		}
	}
	waitForStandaloneWaiterCount(t, ctx, server, 0)
	if _, err := server.WaitDeliveries(ctx, cursor, DeliveryFilter{}, 1, time.Minute); !errors.Is(err, ErrMailboxClosed) {
		t.Fatalf("new wait after shutdown = %v", err)
	}
}

func waitForStandaloneWaiterCount(t *testing.T, ctx context.Context, server *MailServer, want int) {
	t.Helper()
	ticker := time.NewTicker(time.Millisecond)
	defer ticker.Stop()
	for {
		server.storeMutex.RLock()
		got := server.deliveryWaiters
		server.storeMutex.RUnlock()
		if got == want {
			return
		}
		select {
		case <-ctx.Done():
			t.Fatalf("waiter count = %d, want %d", got, want)
		case <-ticker.C:
		}
	}
}
