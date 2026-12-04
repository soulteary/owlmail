package relay

import (
	"errors"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
)

func TestRelayStoreStartupReportsDirectorySyncFailure(t *testing.T) {
	for _, metadataExists := range []bool{false, true} {
		name := "new metadata directory"
		if metadataExists {
			name = "existing metadata directory"
		}
		t.Run(name, func(t *testing.T) {
			mailDir := t.TempDir()
			metadata := filepath.Join(mailDir, ".owlmail-meta")
			target := mailDir
			want := "sync relay metadata directory creation"
			if metadataExists {
				if err := os.Mkdir(metadata, 0700); err != nil {
					t.Fatal(err)
				}
				target = metadata
				want = "sync relay job directory creation"
			}
			assertRelayStartupSyncFailure(t, mailDir, target, want)
		})
	}
}

func assertRelayStartupSyncFailure(t *testing.T, mailDir, target, want string) {
	t.Helper()
	cause := errors.New("directory unavailable for sync")
	var attempted []string
	store, err := newPersistentRelayJobStoreWithOptions(mailDir, Options{
		SyncDirectory: func(path string) error {
			attempted = append(attempted, path)
			if path == target {
				return cause
			}
			return nil
		},
	})
	if store != nil || !errors.Is(err, cause) || !strings.Contains(err.Error(), want) || !slices.Contains(attempted, target) {
		t.Fatalf("startup store = %v, error = %v, synced = %v", store, err, attempted)
	}
	store, err = newPersistentRelayJobStore(mailDir)
	if err != nil || store == nil {
		t.Fatalf("startup after restoring sync = %v, %v", store, err)
	}
	if _, err := store.create("mail-after-recovery", ""); err != nil {
		t.Fatalf("create after restoring sync: %v", err)
	}
}

func TestRelayStoreStartupRejectsInvalidMetadataPath(t *testing.T) {
	mailDir := t.TempDir()
	path := filepath.Join(mailDir, ".owlmail-meta")
	if err := os.WriteFile(path, []byte("existing metadata"), 0600); err != nil {
		t.Fatal(err)
	}
	if store, err := newPersistentRelayJobStore(mailDir); err == nil || store != nil {
		t.Fatalf("startup with metadata file = %v, %v", store, err)
	}
	if data, err := os.ReadFile(path); err != nil || string(data) != "existing metadata" {
		t.Fatalf("unexpected change to metadata: %q, %v", data, err)
	}
}
