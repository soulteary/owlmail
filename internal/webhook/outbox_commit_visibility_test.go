package webhook

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestOutboxCannotCommitOverExistingDeliveryDirectory(t *testing.T) {
	outbox, err := newDeliveryOutbox(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	stageOutboxFixture(t, outbox, "owned", "accepted-email", time.Unix(1700000000, 0))
	stageOutboxFixture(t, outbox, "unrelated", "other-email", time.Unix(1700000001, 0))
	conflict := filepath.Join(outbox.dir, "owned.json")
	if err := os.Mkdir(conflict, 0700); err != nil {
		t.Fatal(err)
	}
	writeOutboxFixture(t, conflict, "keep", "operator data")
	if err := outbox.Commit("accepted-email"); err == nil || !strings.Contains(err.Error(), "commit pending webhook outbox job") {
		t.Fatalf("commit returned %v", err)
	}
	assertOutboxPending(t, outbox, "owned")
	assertOutboxPending(t, outbox, "unrelated")
	if got, err := os.ReadFile(filepath.Join(conflict, "keep")); err != nil || string(got) != "operator data" {
		t.Fatalf("commit altered existing directory: %q, %v", got, err)
	}
}

func TestOutboxCommitAndDiscardPreserveMalformedPendingRecord(t *testing.T) {
	outbox, err := newDeliveryOutbox(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	const content = "{"
	path := writeOutboxFixture(t, outbox.dir, "corrupt.pending", content)
	for _, action := range []func(string) error{outbox.Commit, outbox.Discard} {
		if err := action("mail"); err == nil || !strings.Contains(err.Error(), "unexpected end of JSON") {
			t.Fatalf("pending mutation returned %v", err)
		}
		if got, err := os.ReadFile(path); err != nil || string(got) != content {
			t.Fatalf("pending mutation altered malformed evidence: %q, %v", got, err)
		}
	}
	if got, err := outbox.List(); len(got) != 0 || err != nil {
		t.Fatalf("malformed pending file became deliverable: %+v, %v", got, err)
	}
}

func TestOutboxDiscardOnlyRemovesMatchingPendingDelivery(t *testing.T) {
	outbox, err := newDeliveryOutbox(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	stageOutboxFixture(t, outbox, "reject", "rejected-mail", time.Unix(1700000000, 0))
	stageOutboxFixture(t, outbox, "keep", "keep-mail", time.Unix(1700000001, 0))
	if err := outbox.Discard("rejected-mail"); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(filepath.Join(outbox.dir, "reject.pending")); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("discard left rejected pending job: %v", err)
	}
	assertOutboxPending(t, outbox, "keep")
}

func assertOutboxPending(t *testing.T, outbox *deliveryOutbox, id string) {
	t.Helper()
	if _, err := os.Stat(filepath.Join(outbox.dir, id+".pending")); err != nil {
		t.Fatalf("pending job %q was not preserved: %v", id, err)
	}
}
