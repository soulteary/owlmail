package mailserver

import (
	"context"
	"strings"
	"testing"
	"time"
)

func TestStoragePolicyRejectsInvalidLimitsWithoutChangingConfiguredPolicy(t *testing.T) {
	server, err := NewMailServer(1025, "localhost", t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = server.Close() })
	initial := StoragePolicy{MaxMessages: 5, CleanupInterval: time.Hour}
	if err := server.ConfigureStoragePolicy(initial); err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		policy StoragePolicy
		want   string
	}{
		{StoragePolicy{MaxAge: -time.Second, CleanupInterval: time.Second}, "limits cannot be negative"},
		{StoragePolicy{MaxMessages: -1, CleanupInterval: time.Second}, "limits cannot be negative"},
		{StoragePolicy{MaxDiskBytes: -1, CleanupInterval: time.Second}, "limits cannot be negative"},
		{StoragePolicy{MaxMessages: 1}, "cleanup interval must be positive"},
	} {
		if err := server.ConfigureStoragePolicy(tc.policy); err == nil || !strings.Contains(err.Error(), tc.want) {
			t.Fatalf("invalid policy %+v returned %v", tc.policy, err)
		}
	}
	if server.storagePolicy != initial {
		t.Fatalf("invalid updates changed policy to %+v", server.storagePolicy)
	}
}

func TestStoragePolicyEvictsOnScheduleAndCanBeDisabled(t *testing.T) {
	server, err := NewMailServer(1025, "localhost", t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = server.Close() })
	if err := server.ConfigureStoragePolicy(StoragePolicy{MaxMessages: 1, CleanupInterval: 20 * time.Millisecond}); err != nil {
		t.Fatal(err)
	}
	for _, id := range []string{"older", "newer"} {
		if err := server.storeIncomingEmail(id, strings.NewReader("Subject: retention fixture\r\n\r\nfixture body"), nil); err != nil {
			t.Fatal(err)
		}
	}
	ctx, cancel := context.WithTimeout(t.Context(), 5*time.Second)
	defer cancel()
	ticker := time.NewTicker(10 * time.Millisecond)
	defer ticker.Stop()
	for len(server.GetAllEmail()) != 1 {
		select {
		case <-ctx.Done():
			t.Fatal("periodic cleanup did not enforce message limit")
		case <-ticker.C:
		}
	}
	if _, err := server.GetEmail("newer"); err != nil {
		t.Fatalf("newest email was not retained: %v", err)
	}
	if err := server.ConfigureStoragePolicy(StoragePolicy{CleanupInterval: time.Second}); err != nil {
		t.Fatal(err)
	}
	if server.cleanupCancel != nil {
		t.Fatal("disabling storage limits left cleanup running")
	}
}
