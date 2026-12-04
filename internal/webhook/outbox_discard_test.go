package webhook

import (
	"errors"
	"os"
	"path/filepath"
	"slices"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/types"
)

func TestDiscardOnlyRemovesStagedJobsForSelectedMail(t *testing.T) {
	outbox, err := newDeliveryOutbox(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	accepted := testEmail()
	accepted.ID = "accepted-mail"
	discarded := testEmail()
	discarded.ID = "discarded-mail"
	other := testEmail()
	other.ID = "other-mail"

	for id, mail := range map[string]*types.Email{"accepted": accepted, "discard-me": discarded, "other": other} {
		if err := outbox.Store(deliveryJob{ID: id, Email: mail, EnqueuedAt: time.Now()}); err != nil {
			t.Fatal(err)
		}
	}
	if err := outbox.Commit(accepted.ID); err != nil {
		t.Fatal(err)
	}
	var synced []string
	outbox.syncDirectory = func(path string) error {
		synced = append(synced, path)
		return nil
	}
	if err := outbox.Discard(discarded.ID); err != nil {
		t.Fatal(err)
	}
	if err := outbox.Discard(discarded.ID); err != nil {
		t.Fatalf("retry discard = %v", err)
	}
	if !slices.Equal(synced, []string{outbox.dir}) {
		t.Fatalf("directory syncs = %v", synced)
	}
	if _, err := os.Stat(filepath.Join(outbox.dir, "discard-me.pending")); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("discarded entry still present: %v", err)
	}
	if _, err := os.Stat(filepath.Join(outbox.dir, "other.pending")); err != nil {
		t.Fatalf("unrelated staging removed: %v", err)
	}
	entries, err := outbox.List()
	if err != nil || len(entries) != 1 || entries[0].job.ID != "accepted" {
		t.Fatalf("consumable entries = %+v, %v", entries, err)
	}
}
