package webhook

import (
	"errors"
	"os"
	"path/filepath"
	"testing"
)

func TestAbortReleasesStagedHandoffEvenWhenDiscardFails(t *testing.T) {
	outbox, err := newDeliveryOutbox(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	service := &Service{outbox: outbox, accepting: true, outboxWake: make(chan struct{}, 1)}
	email := testEmail()
	if err := service.Enqueue(email); err != nil {
		t.Fatal(err)
	}
	invalid := writeOutboxFixture(t, outbox.dir, "000-invalid.pending", "{")
	if err := service.Abort(email.ID); err == nil {
		t.Fatal("discard of unreadable pending records succeeded")
	}
	handoffCount := 0
	service.stagedHandoffs.Range(func(_, _ any) bool {
		handoffCount++
		return true
	})
	if handoffCount != 0 {
		t.Fatalf("discard failure left %d retained handoffs", handoffCount)
	}
	if err := os.Remove(invalid); err != nil {
		t.Fatal(err)
	}
	if err := service.Abort(email.ID); err != nil {
		t.Fatalf("discard retry failed: %v", err)
	}
	if entries, err := os.ReadDir(outbox.dir); err != nil || len(entries) != 0 {
		t.Fatalf("aborted handoff left outbox entries: %v, %v", entries, err)
	}
}

func TestOutboxReportsUnusableSpoolParent(t *testing.T) {
	path := writeOutboxFixture(t, t.TempDir(), "unusable", "existing spool marker")
	if outbox, err := newDeliveryOutbox(path); outbox != nil || err == nil {
		t.Fatalf("outbox at a file returned %v, %v", outbox, err)
	}
	missing := filepath.Join(t.TempDir(), "missing", "outbox")
	outbox := &deliveryOutbox{dir: missing}
	if err := outbox.Discard("mail"); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("discard from missing spool returned %v", err)
	}
}
