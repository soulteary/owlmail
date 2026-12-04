package mailserver

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/mailbox"
)

func TestPendingRetentionRejectsInvalidStorageAndMailbox(t *testing.T) {
	server := isolatedServer(t, t.TempDir())
	item := mailbox.PendingRetention{MailboxID: sampleOwnership().MailboxID, Cutoff: time.Now().UTC()}
	for _, test := range []struct {
		name string
		item mailbox.PendingRetention
		want string
	}{
		{"missing cutoff", mailbox.PendingRetention{MailboxID: item.MailboxID}, "requires writable isolated storage and cutoff"},
		{"malformed mailbox", mailbox.PendingRetention{MailboxID: "invalid", Cutoff: item.Cutoff}, "invalid pending mailbox identifier"},
		{"noncanonical mailbox", mailbox.PendingRetention{MailboxID: "{" + item.MailboxID + "}", Cutoff: item.Cutoff}, "invalid pending mailbox identifier"},
	} {
		t.Run(test.name, func(t *testing.T) {
			requirePendingRetentionError(t, server, test.item, test.want)
		})
	}

	for _, server := range []*MailServer{{requireOwnership: true, readOnly: true}, {}} {
		requirePendingRetentionError(t, server, item, "requires writable isolated storage and cutoff")
	}
}

func requirePendingRetentionError(t *testing.T, server *MailServer, item mailbox.PendingRetention, want string) {
	t.Helper()
	result, complete, err := server.RetainPendingBatch(t.Context(), item, 4)
	if err == nil || !strings.Contains(err.Error(), want) || complete || result.Deleted != 0 {
		t.Fatalf("retention = %+v, %t, %v; want %q and no deletion", result, complete, err, want)
	}
}

func TestPendingRetentionChecksEveryTimestampBeforeDeleting(t *testing.T) {
	server := isolatedServer(t, t.TempDir())
	item := mailbox.PendingRetention{MailboxID: sampleOwnership().MailboxID, Cutoff: time.Now().UTC()}
	received := item.Cutoff.Add(-time.Hour)
	retainedMessage(t, server, "older", item.MailboxID, received)
	retainedMessage(t, server, "missing-date", item.MailboxID, received)
	server.storeMutex.Lock()
	delete(server.receivedAtByID, "missing-date")
	server.storeMutex.Unlock()

	requirePendingRetentionError(t, server, item, "pending message missing-date has no durable received time")
	if _, err := server.GetEmail("older"); err != nil {
		t.Fatalf("retention removed the first message before validating the batch: %v", err)
	}
}

func TestPendingRetentionRetriesAfterCancellationOrDeleteHookFailure(t *testing.T) {
	server := isolatedServer(t, t.TempDir())
	item := mailbox.PendingRetention{MailboxID: sampleOwnership().MailboxID, Cutoff: time.Now().UTC()}
	retainedMessage(t, server, "older", item.MailboxID, item.Cutoff)
	canceled, cancel := context.WithCancel(t.Context())
	cancel()
	if result, complete, err := server.RetainPendingBatch(canceled, item, 4); !errors.Is(err, context.Canceled) || complete || result.Deleted != 0 {
		t.Fatalf("canceled retention = %+v, %t, %v", result, complete, err)
	}

	retryable := errors.New("deletion temporarily unavailable")
	server.beforeEmailDelete = func(string) error { return retryable }
	if result, complete, err := server.RetainPendingBatch(t.Context(), item, 4); !errors.Is(err, retryable) || complete || result.Deleted != 0 {
		t.Fatalf("failed retention = %+v, %t, %v", result, complete, err)
	}
	if _, err := os.Stat(filepath.Join(server.mailDir, "older.eml")); err != nil {
		t.Fatalf("retry source unavailable: %v", err)
	}
	server.beforeEmailDelete = nil
	if result, complete, err := server.RetainPendingBatch(t.Context(), item, 4); err != nil || !complete || result.Deleted != 1 {
		t.Fatalf("retried retention = %+v, %t, %v", result, complete, err)
	}
}
