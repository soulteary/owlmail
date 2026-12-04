package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestAutomaticRelayIntentRejectsOversizedRecords(t *testing.T) {
	directory := filepath.Join(t.TempDir(), "intents")
	manager := automaticRelayManager{directory: directory, syncDirectory: syncDirectory}
	intent := automaticRelayIntent{EmailID: "message", RelayTo: strings.Repeat("x", maximumAutomaticRelayIntentBytes)}
	if err := manager.persist(intent); err == nil || !strings.Contains(err.Error(), "durable size limit") {
		t.Fatalf("persist oversized intent returned %v", err)
	}
	if _, err := os.Stat(directory); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("oversized intent touched the spool: %v", err)
	}
}

func TestAutomaticRelayIntentLeavesOccupiedDestinationIntact(t *testing.T) {
	directory := filepath.Join(t.TempDir(), "metadata", "intents")
	manager := automaticRelayManager{directory: directory, syncDirectory: syncDirectory}
	target := filepath.Join(directory, "message.json")
	if err := os.MkdirAll(target, 0700); err != nil {
		t.Fatal(err)
	}
	marker := filepath.Join(target, "original")
	if err := os.WriteFile(marker, []byte("retained"), 0600); err != nil {
		t.Fatal(err)
	}
	intent := automaticRelayIntent{EmailID: "message"}
	if err := manager.persist(intent); err == nil {
		t.Fatal("persist overwrote an occupied destination")
	}
	if data, err := os.ReadFile(marker); err != nil || string(data) != "retained" {
		t.Fatalf("existing artifact = %q, %v", data, err)
	}
	if entries, err := os.ReadDir(directory); err != nil || len(entries) != 1 {
		t.Fatalf("relay spool after failed publish = %v, %v", entries, err)
	}
}

func TestAutomaticRelayIntentStopsBeforePublishingOnSyncFailure(t *testing.T) {
	root := t.TempDir()
	directory := filepath.Join(root, "metadata", "intents")
	syncErr := errors.New("metadata directory sync failed")
	manager := automaticRelayManager{
		directory: directory,
		syncDirectory: func(path string) error {
			if path == filepath.Dir(directory) {
				return syncErr
			}
			return syncDirectory(path)
		},
	}
	if err := manager.persist(automaticRelayIntent{EmailID: "message"}); !errors.Is(err, syncErr) {
		t.Fatalf("persist intent after sync failure = %v", err)
	}
	if entries, err := os.ReadDir(directory); err != nil || len(entries) != 0 {
		t.Fatalf("relay spool after failed sync = %v, %v", entries, err)
	}
}
