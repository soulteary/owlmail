package webhook

import (
	"errors"
	"os"
	"strings"
	"testing"
	"time"
)

func TestRecoverAcceptedWebhooksContinuesAfterOneDirectorySyncFailure(t *testing.T) {
	spool := t.TempDir()
	outbox, err := newDeliveryOutbox(spool)
	if err != nil {
		t.Fatal(err)
	}
	firstAccepted, secondAccepted := "first-mail", "second-mail"
	stageOutboxFixture(t, outbox, "first-job", firstAccepted, time.Unix(1700000000, 0))
	stageOutboxFixture(t, outbox, "second-job", secondAccepted, time.Unix(1700000001, 0))
	firstFence := writeOutboxFixture(t, spool, mailRollbackFencePrefix+firstAccepted+mailRollbackFenceSuffix, mailAcceptedState+"\n")
	secondFence := writeOutboxFixture(t, spool, mailRollbackFencePrefix+secondAccepted+mailRollbackFenceSuffix, mailAcceptedState+"\n")
	firstSyncErr := errors.New("directory sync failed once")
	var syncs int
	outbox.syncDirectory = func(path string) error {
		syncs++
		if syncs == 1 {
			return firstSyncErr
		}
		return syncOutboxDirectory(path)
	}
	service := &Service{outbox: outbox, ctx: t.Context(), outboxWake: make(chan struct{}, 1), memoryQueue: make(chan deliveryJob, 2)}
	if err := service.RecoverAcceptedPending(); !errors.Is(err, firstSyncErr) || !strings.Contains(err.Error(), firstAccepted) {
		t.Fatalf("accepted recovery = %v, want context for the first email", err)
	}
	if _, err := os.Stat(firstFence); err != nil {
		t.Fatalf("failed recovery removed its accepted fence: %v", err)
	}
	if _, err := os.Stat(secondFence); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("recovery did not complete the unaffected email: %v", err)
	}
	if _, tracked := service.promotions.Load(firstAccepted); !tracked {
		t.Fatal("failed promotion was not scheduled for retry")
	}
	service.retryPromotions()
	if _, err := os.Stat(firstFence); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("retry did not finish the first email's fence: %v", err)
	}
	assertRecoveredWebhookDeliveryOrder(t, service, "first-job", "second-job")
}

func assertRecoveredWebhookDeliveryOrder(t *testing.T, service *Service, wantIDs ...string) {
	t.Helper()
	for _, want := range wantIDs {
		available, err := service.flushOutbox()
		if err != nil || !available {
			t.Fatalf("draining recovered delivery %q: available=%t, error=%v", want, available, err)
		}
		select {
		case job := <-service.memoryQueue:
			if job.ID != want {
				t.Fatalf("recovered delivery ID = %q, want %q", job.ID, want)
			}
		default:
			t.Fatal("recovered delivery was not queued")
		}
	}
	if available, err := service.flushOutbox(); available || err != nil {
		t.Fatalf("drained outbox = %t, %v", available, err)
	}
}

func TestRecoverAcceptedWebhooksRefusesUnparseablePendingState(t *testing.T) {
	outbox, err := newDeliveryOutbox(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	const invalid = "{"
	path := writeOutboxFixture(t, outbox.dir, "invalid.pending", invalid)
	service := &Service{outbox: outbox, ctx: t.Context()}
	if err := service.RecoverAcceptedPending(); err == nil || !strings.Contains(err.Error(), "unexpected end") {
		t.Fatalf("recover malformed webhook state = %v", err)
	}
	if state, err := os.ReadFile(path); err != nil || string(state) != invalid {
		t.Fatalf("recovery changed invalid state: %q, %v", state, err)
	}
}
