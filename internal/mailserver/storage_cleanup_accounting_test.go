package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"runtime"
	"testing"
	"time"
)

func TestStorageCleanupStopsWhenUsageCannotBeDetermined(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("self-referencing symbolic links require additional Windows privileges")
	}
	server := storageAccountingServer(t)
	storeAccountingMessage(t, server, "unreadable", time.Now().Add(-time.Hour))
	source := filepath.Join(server.mailDir, "unreadable.eml")
	if err := os.Remove(source); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(filepath.Base(source), source); err != nil {
		t.Fatal(err)
	}
	server.storagePolicy = StoragePolicy{MaxAge: time.Nanosecond}
	if err := server.CleanupStorage(); err == nil {
		t.Fatal("cleanup treated unreadable usage as zero")
	}
	if _, err := server.mailboxDiskUsage(); err == nil {
		t.Fatal("mailbox usage hid the unreadable source")
	}
	if got := server.GetMailboxMetrics().Storage; got.CleanupRuns != 1 || got.DeletedMessages != 0 || got.ReclaimedBytes != 0 || got.LastCleanupError == "" {
		t.Fatalf("failed scan reported inconsistent metrics: %+v", got)
	}
	requireStoredAccountingMessage(t, server, "unreadable")
}

func TestStorageCleanupAccountsForCommittedDeletionBeforeFailure(t *testing.T) {
	server := storageAccountingServer(t)
	received := time.Now().UTC().Add(-time.Hour)
	for _, id := range []string{"bravo", "alpha", "charlie"} {
		storeAccountingMessage(t, server, id, received)
	}
	failed := errors.New("temporary deletion failure")
	server.beforeEmailDelete = func(id string) error {
		if id == "bravo" {
			return failed
		}
		return nil
	}
	server.storagePolicy = StoragePolicy{MaxAge: time.Nanosecond}
	firstSize, err := server.emailDiskUsage("alpha")
	if err != nil {
		t.Fatal(err)
	}
	if err := server.CleanupStorage(); !errors.Is(err, failed) {
		t.Fatalf("cleanup = %v, want deletion failure", err)
	}
	if got := server.GetMailboxMetrics().Storage; got.DeletedMessages != 1 || got.ReclaimedBytes != uint64(firstSize) || got.LastCleanupError == "" {
		t.Fatalf("partial cleanup metrics = %+v, want only the committed deletion counted", got)
	}
	for _, id := range []string{"bravo", "charlie"} {
		requireStoredAccountingMessage(t, server, id)
	}
	server.beforeEmailDelete = nil
	if err := server.CleanupStorage(); err != nil {
		t.Fatal(err)
	}
	if got := server.GetMailboxMetrics().Storage; got.DeletedMessages != 3 || got.LastCleanupError != "" {
		t.Fatalf("retry metrics = %+v, want all three removals and cleared error", got)
	}
}

func storageAccountingServer(t *testing.T) *MailServer {
	t.Helper()
	server, err := NewMailServer(1025, "localhost", t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = server.Close() })
	return server
}

func storeAccountingMessage(t *testing.T, server *MailServer, id string, received time.Time) {
	t.Helper()
	if err := os.WriteFile(filepath.Join(server.mailDir, id+".eml"), []byte(governanceTestMessage), 0600); err != nil {
		t.Fatal(err)
	}
	if err := server.SaveEmailToStore(id, false, &Envelope{}, &Email{Subject: id}); err != nil {
		t.Fatal(err)
	}
	server.storeMutex.Lock()
	server.receivedAtByID[id] = received
	server.storeMutex.Unlock()
}

func requireStoredAccountingMessage(t *testing.T, server *MailServer, id string) {
	t.Helper()
	if _, err := server.GetEmail(id); err != nil {
		t.Fatalf("expected %s to remain in the mailbox: %v", id, err)
	}
}
