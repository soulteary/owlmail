package webhook

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestDeliveryHistoryPreservesOversizedRecordsForInspection(t *testing.T) {
	overCount, err := json.Marshal(make([]DeliveryRecord, 1001))
	if err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		name, want string
		raw        []byte
	}{
		{"byte budget", "exceeds 2 MiB", []byte(strings.Repeat(" ", (2<<20)+1))},
		{"entry budget", "exceeds record limit", overCount},
	} {
		t.Run(tc.name, func(t *testing.T) {
			spool := t.TempDir()
			original, err := newDeliveryHistory(spool)
			if err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(original.path, tc.raw, 0600); err != nil {
				t.Fatal(err)
			}
			got, err := newDeliveryHistory(spool)
			if err == nil || !strings.Contains(err.Error(), tc.want) || len(got.records) != 0 {
				t.Fatalf("restored history returned %d records, %v", len(got.records), err)
			}
			matches, err := filepath.Glob(original.path + ".corrupt-*")
			if err != nil || len(matches) != 1 {
				t.Fatalf("oversized fixture preservation = %v, %v", matches, err)
			}
			saved, err := os.Stat(matches[0])
			if err != nil || saved.Size() != int64(len(tc.raw)) {
				t.Fatalf("quarantined file changed: %v, %v", saved, err)
			}
		})
	}
}

func TestDeliveryHistoryReportsMissingStorageAndLeavesNoScratchFile(t *testing.T) {
	history, err := newDeliveryHistory(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	parent := filepath.Dir(history.path)
	if err := os.Remove(parent); err != nil {
		t.Fatal(err)
	}
	if err := history.persist(); !os.IsNotExist(err) {
		t.Fatalf("write with no history directory returned %v", err)
	}
	if err := os.Mkdir(parent, 0700); err != nil {
		t.Fatal(err)
	}
	if err := history.persist(); err != nil {
		t.Fatalf("write after reopening directory: %v", err)
	}
	if entries, err := os.ReadDir(parent); err != nil || len(entries) != 1 || entries[0].Name() != "history.json" {
		t.Fatalf("history directory entries = %v, %v", entries, err)
	}
}
