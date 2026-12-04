package relay

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestRelayRecoveryValidatesTheWholeStoredRecord(t *testing.T) {
	for _, tc := range []struct {
		name, detail string
		edit         func(persistedRelayJob) (persistedRelayJob, []byte)
	}{
		{"additional record", "exactly one JSON value", func(job persistedRelayJob) (persistedRelayJob, []byte) {
			return job, []byte("\n{}\n")
		}},
		{"invalid identifier", "invalid relay job file", func(job persistedRelayJob) (persistedRelayJob, []byte) {
			job.ID = strings.Repeat("z", 32)
			return job, nil
		}},
		{"completed state needs a completion time", "invalid relay job file", func(job persistedRelayJob) (persistedRelayJob, []byte) {
			job.Status = Succeeded
			return job, nil
		}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			mailDir := t.TempDir()
			store, err := newPersistentRelayJobStore(mailDir)
			if err != nil {
				t.Fatal(err)
			}
			job, err := store.create("message", "")
			if err != nil {
				t.Fatal(err)
			}
			record, suffix := tc.edit(diskJob(job))
			data, err := json.Marshal(record)
			if err != nil {
				t.Fatal(err)
			}
			data = append(data, suffix...)
			path := filepath.Join(store.directory, record.ID+".json")
			if err := os.WriteFile(path, data, 0600); err != nil {
				t.Fatal(err)
			}
			if reopened, err := newPersistentRelayJobStore(mailDir); reopened != nil || err == nil || !strings.Contains(err.Error(), tc.detail) {
				t.Fatalf("restart with invalid job = store %t, error %v", reopened != nil, err)
			}
			if got, err := os.ReadFile(path); err != nil || !bytes.Equal(got, data) {
				t.Fatalf("invalid relay journal was modified: error %v", err)
			}
		})
	}
}
