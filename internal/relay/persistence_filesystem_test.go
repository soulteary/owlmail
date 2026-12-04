package relay

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestRelayPersistenceRemovesTemporaryRecordWhenRenameFails(t *testing.T) {
	store, err := newPersistentRelayJobStore(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	job, err := store.create("mail", "")
	if err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(store.directory, job.ID+".json")
	if err := os.Remove(path); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(path, 0700); err != nil {
		t.Fatal(err)
	}
	err = store.persistJobLocked(job)
	if err == nil || !strings.Contains(err.Error(), "commit relay job") {
		t.Fatalf("rename over directory = %v", err)
	}
	assertRelayRenameFailureCleanup(t, store.directory, path)
	if err := os.Remove(path); err != nil {
		t.Fatal(err)
	}
	if err := store.persistJobLocked(job); err != nil {
		t.Fatalf("persistence after removing conflict = %v", err)
	}
	reloaded, err := readPersistedRelayJobs(store.directory)
	if err != nil || len(reloaded) != 1 || reloaded[0].ID != job.ID {
		t.Fatalf("recovered relay records = %+v, %v", reloaded, err)
	}
}

func assertRelayRenameFailureCleanup(t *testing.T, directory, path string) {
	t.Helper()
	temporary, err := filepath.Glob(filepath.Join(directory, ".relay-job-*"))
	if err != nil || len(temporary) != 0 {
		t.Fatalf("temporary records = %v, %v", temporary, err)
	}
	info, err := os.Stat(path)
	if err != nil || !info.IsDir() {
		t.Fatalf("conflicting directory was modified: %v", err)
	}
}

func TestRelayPersistenceReportsMissingSpoolForWriteAndRead(t *testing.T) {
	directory := filepath.Join(t.TempDir(), "unavailable")
	store := &relayJobStore{directory: directory}
	err := store.persistJobLocked(relayJob{ID: "message"})
	if !errors.Is(err, os.ErrNotExist) || !strings.Contains(err.Error(), "create relay job temporary file") {
		t.Fatalf("write without a spool = %v", err)
	}
	if _, err := readPersistedRelayJobs(directory); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("read without a spool = %v", err)
	}
}

func TestRelayJobRestoreRejectsOversizedRecordAndPreservesSpool(t *testing.T) {
	directory := t.TempDir()
	path := filepath.Join(directory, "record.json")
	data := []byte(strings.Repeat(" ", maximumRelayJobFileBytes+1))
	if err := os.WriteFile(path, data, 0600); err != nil {
		t.Fatal(err)
	}
	got, err := readPersistedRelayJobs(directory)
	if len(got) != 0 || err == nil || !strings.Contains(err.Error(), "exceeds") {
		t.Fatalf("oversized relay record = %+v, %v", got, err)
	}
	info, err := os.Stat(path)
	if err != nil || info.Size() != int64(len(data)) {
		t.Fatalf("failed restore altered the spool: %v", err)
	}
}
