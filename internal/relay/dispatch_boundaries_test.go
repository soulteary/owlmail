package relay

import (
	"errors"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/types"
)

func TestRelayDispatchDoesNotSendWithoutPersistedAttempt(t *testing.T) {
	service, mailbox := serviceFixture(t)
	job, err := service.Submit(Request{EmailID: "mail"})
	if err != nil {
		t.Fatal(err)
	}
	var sends int
	mailbox.send = func(_ *types.Email, _ []string, callback func(error)) error {
		sends++
		callback(nil)
		return nil
	}
	originalSync := service.store.syncDirectory
	service.store.syncDirectory = func(string) error { return errors.New("attempt sync failed") }
	service.dispatch()
	got, ok := service.Get(job.ID)
	if !ok || got.Status != Queued || got.Attempts != 0 || sends != 0 || service.active[job.ID] {
		t.Fatalf("failed persistence changed queued job: %#v, sends = %d", got, sends)
	}
	service.store.syncDirectory = originalSync
	service.dispatch()
	got, ok = service.Get(job.ID)
	if !ok || got.Status != Succeeded || got.Attempts != 1 || sends != 1 {
		t.Fatalf("retry after persistence recovery = %#v, sends = %d", got, sends)
	}
}

func TestRelayDispatchHonorsRetryDelayAndInFlightOwnership(t *testing.T) {
	service, mailbox := serviceFixture(t)
	job, err := service.Submit(Request{EmailID: "mail"})
	if err != nil {
		t.Fatal(err)
	}
	if _, err := service.store.beginAttempt(job.ID); err != nil {
		t.Fatal(err)
	}
	if _, ok := service.store.queueRetry(job.ID, errors.New("fixture transport failure"), time.Hour); !ok {
		t.Fatal("failed to schedule delayed attempt")
	}
	var sends int
	var finish func(error)
	mailbox.send = func(_ *types.Email, _ []string, callback func(error)) error {
		sends++
		finish = callback
		return nil
	}
	service.dispatch()
	if sends != 0 {
		t.Fatalf("job dispatched before retry deadline: %d", sends)
	}
	service.store.mu.Lock()
	due := service.store.jobs[job.ID]
	at := time.Now().Add(-time.Minute)
	due.NextAttemptAt = &at
	service.store.jobs[job.ID] = due
	service.store.mu.Unlock()
	service.dispatch()
	service.dispatch()
	if sends != 1 || finish == nil {
		t.Fatalf("multiple in-flight attempts for same job: %d", sends)
	}
	finish(nil)
	got, ok := service.Get(job.ID)
	if !ok || got.Status != Succeeded || got.Attempts != 2 {
		t.Fatalf("completed retry = %#v", got)
	}
}

func TestRelayDispatchRejectsExpiredOrUnrecoverableQueueEntries(t *testing.T) {
	for _, tc := range []struct {
		name, id   string
		exhausted  bool
		recipients bool
	}{
		{"source no longer exists", "missing", false, false},
		{"no recovered recipients", "mail", false, false},
		{"attempt budget exhausted", "mail", true, true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			service, mailbox := serviceFixture(t)
			if !tc.recipients {
				mailbox.emails["mail"].Envelope.To = nil
			}
			job, err := service.store.create(tc.id, "")
			if err != nil {
				t.Fatal(err)
			}
			if tc.exhausted {
				for i := 0; i < defaultRelayMaxAttempts; i++ {
					if _, err := service.store.beginAttempt(job.ID); err != nil {
						t.Fatal(err)
					}
				}
			}
			mailbox.send = func(*types.Email, []string, func(error)) error {
				t.Fatal("invalid queue entry reached relay transport")
				return nil
			}
			service.dispatch()
			got, ok := service.Get(job.ID)
			if !ok || got.Status != Failed || got.CompletedAt == nil {
				t.Fatalf("invalid queue entry did not become terminal: %#v", got)
			}
		})
	}
}
