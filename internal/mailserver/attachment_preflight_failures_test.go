package mailserver

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestAttachmentMigrationPreflightRejectsCorruptInventoryBeforeAnyTransfer(t *testing.T) {
	for _, tc := range []struct {
		name, want string
		prepare    func(*testing.T, string, string)
	}{
		{"pending deletion", "pending storage transaction", func(t *testing.T, dir, id string) {
			if err := os.WriteFile(deletionFencePath(dir, id), []byte("fixture pending deletion"), 0600); err != nil {
				t.Fatal(err)
			}
		}},
		{"inconsistent checksum", "metadata and MIME differ", func(t *testing.T, dir, id string) {
			metadata := migrationMetadata(t, dir, id)
			metadata.Attachments[0].ContentSHA256 = strings.Repeat("0", 64)
			if err := persistMigrationMetadata(dir, metadata); err != nil {
				t.Fatal(err)
			}
		}},
		{"inconsistent length", "attachment size verification failed", func(t *testing.T, dir, id string) {
			metadata := migrationMetadata(t, dir, id)
			metadata.Attachments[0].Size++
			if err := persistMigrationMetadata(dir, metadata); err != nil {
				t.Fatal(err)
			}
		}},
		{"unparseable metadata", "load attachment metadata", func(t *testing.T, dir, id string) {
			if err := os.WriteFile(filepath.Join(dir, metadataDirectoryName, id+".json"), []byte("{"), 0600); err != nil {
				t.Fatal(err)
			}
		}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			dir := t.TempDir()
			const healthy, changed = "a-healthy", "z-broken"
			_, goodFile := createLocalMigrationMessage(t, dir, healthy, multipartMessage())
			_, badFile := createLocalMigrationMessage(t, dir, changed, multipartMessage())
			tc.prepare(t, dir, changed)
			remote := newMigrationFakeStore()
			opts := migrationTestOptions()
			opts.DeleteLocal = true
			if _, err := MigrateLocalAttachments(t.Context(), dir, remote, opts); err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("preflight returned %v, want %q", err, tc.want)
			}
			if len(remote.putCalls) != 0 || len(remote.openCalls) != 0 {
				t.Fatalf("preflight failure touched remote store: %+v", remote)
			}
			for _, path := range []string{goodFile, badFile} {
				if _, err := os.Stat(path); err != nil {
					t.Fatalf("preflight removed local data: %v", err)
				}
			}
		})
	}
}
