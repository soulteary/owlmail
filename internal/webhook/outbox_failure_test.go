package webhook

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/types"
)

func writeOutboxFixture(t *testing.T, dir, name, content string) string {
	t.Helper()
	path := filepath.Join(dir, name)
	if err := os.WriteFile(path, []byte(content), 0600); err != nil {
		t.Fatal(err)
	}
	return path
}

func stageOutboxFixture(t *testing.T, outbox *deliveryOutbox, id, email string, stamp time.Time) {
	t.Helper()
	if err := outbox.Store(deliveryJob{ID: id, Email: &types.Email{ID: email}, EnqueuedAt: stamp}); err != nil {
		t.Fatal(err)
	}
}

func TestOutboxRecoveryPromotesOnlyDurablyAcceptedEmailIDs(t *testing.T) {
	spool := t.TempDir()
	outbox, err := newDeliveryOutbox(spool)
	if err != nil {
		t.Fatal(err)
	}
	stamp := time.Unix(1700000000, 0)
	stageOutboxFixture(t, outbox, "job-1", "older", stamp)
	stageOutboxFixture(t, outbox, "job-2", "older", stamp.Add(time.Second))
	stageOutboxFixture(t, outbox, "job-3", "unproven", stamp.Add(2*time.Second))
	stageOutboxFixture(t, outbox, "job-4", "newer", stamp.Add(3*time.Second))
	for _, id := range []string{"older", "newer"} {
		writeOutboxFixture(t, spool, mailRollbackFencePrefix+id+mailRollbackFenceSuffix, mailAcceptedState+"\n")
	}
	ids, err := outbox.AcceptedPendingEmailIDs()
	if err != nil || !reflect.DeepEqual(ids, []string{"newer", "older"}) {
		t.Fatalf("recoverable IDs = %v, %v", ids, err)
	}
	for _, id := range ids {
		if err := outbox.Commit(id); err != nil {
			t.Fatal(err)
		}
	}
	queued, err := outbox.List()
	if err != nil || len(queued) != 3 || queued[0].job.ID != "job-1" || queued[1].job.ID != "job-2" || queued[2].job.ID != "job-4" {
		t.Fatalf("delivery order = %+v, %v", queued, err)
	}
	if _, err := os.Stat(filepath.Join(outbox.dir, "job-3.pending")); err != nil {
		t.Fatalf("unproven job was removed: %v", err)
	}
	for _, id := range ids {
		if _, err := os.Stat(filepath.Join(spool, mailRollbackFencePrefix+id+mailRollbackFenceSuffix)); !errors.Is(err, os.ErrNotExist) {
			t.Fatalf("accepted fence still present: %v", err)
		}
	}
}

func TestOutboxRecoveryPreservesMalformedPendingFilesForInspection(t *testing.T) {
	for _, tc := range []struct{ name, content, detail string }{
		{"malformed JSON", "{", "unexpected end of JSON input"},
		{"missing email identity", `{"id":"job","email":{}}`, "invalid email ID"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			outbox, err := newDeliveryOutbox(t.TempDir())
			if err != nil {
				t.Fatal(err)
			}
			path := writeOutboxFixture(t, outbox.dir, "bad.pending", tc.content)
			if ids, err := outbox.AcceptedPendingEmailIDs(); len(ids) != 0 || err == nil || !strings.Contains(err.Error(), tc.detail) {
				t.Fatalf("corrupt jobs returned %v, %v", ids, err)
			}
			if err := outbox.PruneRejectedPending(); err == nil || !strings.Contains(err.Error(), tc.detail) {
				t.Fatalf("prune returned %v", err)
			}
			if got, err := os.ReadFile(path); err != nil || string(got) != tc.content {
				t.Fatalf("malformed pending record changed: %q, %v", got, err)
			}
			if jobs, err := outbox.List(); err != nil || len(jobs) != 0 {
				t.Fatalf("pending record was available for delivery: %v, %v", jobs, err)
			}
		})
	}
}

func TestOutboxReportsStorageCollisionWithoutRemovingExistingData(t *testing.T) {
	spool := t.TempDir()
	outbox, err := newDeliveryOutbox(spool)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(filepath.Join(outbox.dir, "collision.pending"), 0700); err != nil {
		t.Fatal(err)
	}
	job := deliveryJob{ID: "collision", Email: &types.Email{ID: "message"}}
	if err := outbox.Store(job); err == nil || !strings.Contains(err.Error(), "commit webhook outbox job") {
		t.Fatalf("write over a directory returned %v", err)
	}
	entries, err := os.ReadDir(outbox.dir)
	if err != nil || len(entries) != 1 || !entries[0].IsDir() {
		t.Fatalf("collision left staging files: %v, %v", entries, err)
	}
	outside := writeOutboxFixture(t, spool, "unrelated.json", `{"original":true}`)
	if err := outbox.Remove(outside); err == nil {
		t.Fatal("outbox removed a file outside its spool")
	}
	if data, err := os.ReadFile(outside); err != nil || !json.Valid(data) {
		t.Fatalf("stored file changed: %q, %v", data, err)
	}
}
