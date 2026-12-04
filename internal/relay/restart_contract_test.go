package relay

import (
	"encoding/json"
	"errors"
	"fmt"
	"net/textproto"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/outgoing"
	"github.com/soulteary/owlmail/internal/types"
)

func TestRelayRestartResumesTemporaryFailureThenRepairsDurableReceipt(t *testing.T) {
	directory := t.TempDir()
	mailbox := newFakeMailbox(directory)
	mailbox.config = &outgoing.OutgoingConfig{Host: "relay.example.test", Port: 25}
	mailbox.emails["message"] = &types.Email{ID: "message", Envelope: &types.Envelope{To: []string{"target@example.test"}, SMTPTransaction: true}}
	clock := time.Now().Add(-time.Minute)
	options := Options{Now: func() time.Time { return clock }}
	open := func() *Service {
		t.Helper()
		service := NewWithOptions(mailbox, directory, options)
		if err := service.PersistenceError(); err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { _ = service.Close() })
		return service
	}
	attempts := 0
	mailbox.send = func(_ *types.Email, recipients []string, callback func(error)) error {
		attempts++
		if !slices.Equal(recipients, []string{"target@example.test"}) {
			t.Fatalf("delivery addresses = %v", recipients)
		}
		if attempts == 1 {
			callback(&textproto.Error{Code: 451, Msg: "temporary fixture failure"})
		} else {
			callback(nil)
		}
		return nil
	}
	first := open()
	job, err := first.Submit(Request{EmailID: "message"})
	if err != nil {
		t.Fatal(err)
	}
	first.dispatch()
	queued := assertRelayQueuedAfterTemporaryFailure(t, first, job.ID, attempts, clock)
	if err := first.Close(); err != nil {
		t.Fatal(err)
	}
	if closed, err := first.Wait(t.Context(), job.ID); !errors.Is(err, outgoing.ErrClosed) || closed.Status != Queued {
		t.Fatalf("closed owner waiter = %+v, %v", closed, err)
	}

	second := open()
	resumed, ok := second.Get(job.ID)
	if !ok || resumed.NextAttemptAt == nil || !resumed.NextAttemptAt.Equal(*queued.NextAttemptAt) {
		t.Fatalf("restart omitted persisted retry state: %+v", resumed)
	}
	second.dispatch()
	assertRelayCompletedAfterRestart(t, second, job.ID, attempts)
	if err := second.Close(); err != nil {
		t.Fatal(err)
	}

	third := open()
	if third.Snapshot().Ready() {
		t.Fatal("unrepaired durable receipt reported ready")
	}
	third.repairReceipts()
	assertRelayReceiptRepaired(t, third, job.ID, attempts)
}

func assertRelayQueuedAfterTemporaryFailure(t *testing.T, service *Service, jobID string, attempts int, clock time.Time) Job {
	t.Helper()
	queued, ok := service.Get(jobID)
	if !ok || queued.Status != Queued || queued.ErrorCategory != "temporary_smtp" || queued.Attempts != 1 ||
		queued.NextAttemptAt == nil || !queued.NextAttemptAt.After(clock) || attempts != 1 {
		t.Fatalf("temporary failure did not leave a durable retry: %+v, attempts=%d", queued, attempts)
	}
	return queued
}

func assertRelayCompletedAfterRestart(t *testing.T, service *Service, jobID string, attempts int) {
	t.Helper()
	completed, err := service.Wait(t.Context(), jobID)
	if err != nil || completed.Status != Succeeded || !completed.ReceiptPending || completed.Attempts != 2 || attempts != 2 {
		t.Fatalf("retried delivery = %+v, error=%v, attempts=%d", completed, err, attempts)
	}
}

func assertRelayReceiptRepaired(t *testing.T, service *Service, jobID string, attempts int) {
	t.Helper()
	final, err := service.Wait(t.Context(), jobID)
	if err != nil || final.Status != Succeeded || final.ReceiptPending || attempts != 2 {
		t.Fatalf("receipt repair = %+v, error=%v, attempts=%d", final, err, attempts)
	}
	diskJobs, err := readPersistedRelayJobs(service.store.directory)
	if err != nil || len(diskJobs) != 1 || diskJobs[0].ReceiptPending || diskJobs[0].Status != Succeeded {
		t.Fatalf("repaired receipt was not persisted: %+v, %v", diskJobs, err)
	}
}

func TestRelayUnusableRecoveryJournalDoesNotSendOrRemoveSources(t *testing.T) {
	service, mailbox := serviceFixture(t)
	job, err := service.Submit(Request{EmailID: "mail"})
	if err != nil {
		t.Fatal(err)
	}
	if err := service.Close(); err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(service.store.directory, job.ID+".json")
	original, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	encoded := writeUnsupportedRelayRecord(t, path, original)
	broken := New(mailbox, mailbox.GetMailDir())
	t.Cleanup(func() { _ = broken.Close() })
	if err := broken.PersistenceError(); err == nil || !strings.Contains(err.Error(), "invalid relay job file") {
		t.Fatalf("broken journal was accepted: %v", err)
	}
	if _, err := broken.Submit(Request{EmailID: "mail"}); !errors.Is(err, ErrPersistence) {
		t.Fatalf("admission with broken journal = %v", err)
	}
	if err := broken.ProtectSourceDeletion([]string{"mail"}, func() error { t.Fatal("source removal was called"); return nil }); !errors.Is(err, ErrSourceInUse) {
		t.Fatalf("deletion with broken journal = %v", err)
	}
	if contents, err := os.ReadFile(path); err != nil || !slices.Equal(contents, encoded) {
		t.Fatalf("recovery modified the suspect journal: %v", err)
	}
	if err := os.WriteFile(path, original, 0600); err != nil {
		t.Fatal(err)
	}
	restored := New(mailbox, mailbox.GetMailDir())
	t.Cleanup(func() { _ = restored.Close() })
	if current, ok := restored.Get(job.ID); !ok || current.Status != Queued || restored.PersistenceError() != nil {
		t.Fatalf("restored journal = %+v, present=%t, error=%v", current, ok, restored.PersistenceError())
	}
}

func writeUnsupportedRelayRecord(t *testing.T, path string, original []byte) []byte {
	t.Helper()
	var unsupported persistedRelayJob
	if err := json.Unmarshal(original, &unsupported); err != nil {
		t.Fatal(err)
	}
	unsupported.Status = "future-status"
	encoded, err := json.Marshal(unsupported)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, encoded, 0600); err != nil {
		t.Fatal(err)
	}
	return encoded
}

func TestRelayRestartDropsExpiredRecordsBeforeEnforcingNewCapacity(t *testing.T) {
	directory := t.TempDir()
	now := time.Now().UTC()
	ids := 0
	options := Options{
		TTL: time.Minute, MinimumRetention: time.Second, Now: func() time.Time { return now },
		NewID: func() (string, error) { ids++; return fmt.Sprintf("%032x", ids), nil },
	}
	store, err := newPersistentRelayJobStoreWithOptions(directory, options)
	if err != nil {
		t.Fatal(err)
	}
	old, err := store.create("finished", "")
	if err != nil {
		t.Fatal(err)
	}
	store.complete(old.ID, errors.New("permanent fixture failure"))
	pending, err := store.create("pending", "")
	if err != nil {
		t.Fatal(err)
	}
	options.Limit = 1
	if recovered, err := newPersistentRelayJobStoreWithOptions(directory, options); recovered != nil || err == nil || !strings.Contains(err.Error(), "exceed limit 1") {
		t.Fatalf("restart discarded retained jobs to meet a smaller limit: %v, %v", recovered != nil, err)
	}
	now = now.Add(2 * time.Minute)
	recovered, err := newPersistentRelayJobStoreWithOptions(directory, options)
	if err != nil {
		t.Fatal(err)
	}
	if jobs := recovered.queued(); len(jobs) != 1 || jobs[0].ID != pending.ID {
		t.Fatalf("recovered pending jobs = %+v", jobs)
	}
	if _, err := os.Stat(filepath.Join(store.directory, old.ID+".json")); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("expired terminal record remains on disk: %v", err)
	}
}
