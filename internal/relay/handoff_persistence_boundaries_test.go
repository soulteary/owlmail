package relay

import (
	"errors"
	"os"
	"path/filepath"
	"testing"

	"github.com/soulteary/owlmail/internal/outgoing"
)

func TestRelaySubmissionReleasesSourceWhenSpoolSyncFails(t *testing.T) {
	service, mailbox := serviceFixture(t)
	originalSync := service.store.syncDirectory
	syncs := 0
	service.store.syncDirectory = func(path string) error {
		syncs++
		if syncs == 1 {
			return errors.New("fixture could not sync submitted job")
		}
		return originalSync(path)
	}
	job, err := service.Submit(Request{EmailID: "mail", Key: "first"})
	if !errors.Is(err, ErrPersistence) || job.ID != "" || mailbox.leases != 0 {
		t.Fatalf("rejected submission = %+v, %v, source leases=%d", job, err, mailbox.leases)
	}
	if jobs, _ := service.List("", "", 10); len(jobs) != 0 {
		t.Fatalf("failed submission created %+v", jobs)
	}
	if _, err := os.Stat(filepath.Join(service.store.directory, RequestID("native", "first")+".json")); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("rejected submission left a persisted job: %v", err)
	}
	if retry, err := service.Submit(Request{EmailID: "mail", Key: "first"}); err != nil || retry.ID == "" || mailbox.leases != 1 {
		t.Fatalf("retry = %+v, %v, source leases=%d", retry, err, mailbox.leases)
	}
}

func TestRelayHandoffKeepsJobHeldUntilCommitIsPersisted(t *testing.T) {
	service, _ := serviceFixture(t)
	if err := service.CommitHandoff("missing"); !errors.Is(err, ErrNotFound) {
		t.Fatalf("missing commit = %v", err)
	}
	job, err := service.Submit(Request{EmailID: "mail", Key: "handoff", DeferDispatch: true})
	if err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(service.store.directory, job.ID+".json")
	saved := path + ".saved"
	blockRelayJobReplacement(t, path, saved)
	if err := service.CommitHandoff(job.ID); err == nil {
		t.Fatal("handoff reported success without persisting it")
	}
	if got, ok := service.Get(job.ID); !ok || !got.HandoffPending || got.Status != Queued {
		t.Fatalf("failed commit changed job: %+v", got)
	}
	if err := os.Remove(path); err != nil {
		t.Fatal(err)
	}
	if err := os.Rename(saved, path); err != nil {
		t.Fatal(err)
	}
	if err := service.CommitHandoff(job.ID); err != nil {
		t.Fatal(err)
	}
	persisted, err := readPersistedRelayJobs(service.store.directory)
	if err != nil || len(persisted) != 1 || persisted[0].ID != job.ID || persisted[0].HandoffPending {
		t.Fatalf("retry persisted unexpected jobs %+v: %v", persisted, err)
	}
}

func blockRelayJobReplacement(t *testing.T, path, saved string) {
	t.Helper()
	if err := os.Rename(path, saved); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(path, 0700); err != nil {
		t.Fatal(err)
	}
}

func TestRelaySubmissionAfterCloseDoesNotAcquireSource(t *testing.T) {
	service, mailbox := serviceFixture(t)
	if err := service.Close(); err != nil {
		t.Fatal(err)
	}
	if job, err := service.Submit(Request{EmailID: "mail"}); !errors.Is(err, outgoing.ErrClosed) || job.ID != "" || mailbox.leases != 0 {
		t.Fatalf("closed submission = %+v, %v, source leases=%d", job, err, mailbox.leases)
	}
}
