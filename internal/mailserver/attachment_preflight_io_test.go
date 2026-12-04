package mailserver

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestAttachmentPreflightKeepsUnmigratedFilesOnInvalidInput(t *testing.T) {
	for _, tc := range []struct {
		name, want string
		setup      func(*testing.T, string)
	}{
		{"invalid ID", "invalid email filename", func(t *testing.T, dir string) {
			writeMigrationTestFile(t, filepath.Join(dir, "invalid example.eml"), "keep this")
		}},
		{"dangling input", "open email dangling", func(t *testing.T, dir string) {
			if err := os.Symlink(filepath.Join(dir, "missing"), filepath.Join(dir, "dangling.eml")); err != nil {
				t.Fatal(err)
			}
		}},
		{"malformed email", "parse email malformed", func(t *testing.T, dir string) {
			writeMigrationTestFile(t, filepath.Join(dir, "malformed.eml"), "invalid header\r\n\r\n")
		}},
		{"unreadable metadata format", "load attachment metadata", func(t *testing.T, dir string) {
			createMigrationMessageWithoutAttachments(t, dir, "badmetadata")
			writeMigrationTestFile(t, filepath.Join(dir, metadataDirectoryName, "badmetadata.json"), "{")
		}},
		{"pending transaction", "pending storage transaction", func(t *testing.T, dir string) {
			createMigrationMessageWithoutAttachments(t, dir, "pending")
			writeMigrationTestFile(t, rollbackFencePath(dir, "pending"), activeFenceState)
		}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			dir := t.TempDir()
			tc.setup(t, dir)
			before, err := os.ReadDir(dir)
			if err != nil {
				t.Fatal(err)
			}
			store := newMigrationFakeStore()
			_, err = MigrateLocalAttachments(t.Context(), dir, store, migrationTestOptions())
			if err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("migration returned %v, want %q", err, tc.want)
			}
			if len(store.putCalls) != 0 || len(store.openCalls) != 0 {
				t.Fatalf("invalid input reached the remote attachment store: %v, %v", store.putCalls, store.openCalls)
			}
			after, err := os.ReadDir(dir)
			if err != nil || !sameMigrationEntries(before, after) {
				t.Fatalf("preflight changed source entries from %v to %v: %v", before, after, err)
			}
		})
	}
}

func sameMigrationEntries(before, after []os.DirEntry) bool {
	if len(before) != len(after) {
		return false
	}
	for i, entry := range before {
		if entry.Name() != after[i].Name() || entry.Type() != after[i].Type() {
			return false
		}
	}
	return true
}

func TestIncomingStorageReportsUnusableDirectory(t *testing.T) {
	dir := t.TempDir()
	server := &MailServer{mailDir: filepath.Join(dir, "missing")}
	err := server.storeIncomingEmail("valid-id", strings.NewReader("input"), nil)
	if err == nil || !strings.Contains(err.Error(), "create temporary email") {
		t.Fatalf("storage error = %v", err)
	}

	writeMigrationTestFile(t, filepath.Join(dir, "file"), "preserve")
	server.mailDir = filepath.Join(dir, "file")
	err = server.storeIncomingEmail("valid-id", strings.NewReader("input"), nil)
	if err == nil || !strings.Contains(err.Error(), "check final email path") {
		t.Fatalf("storage error = %v", err)
	}
}
