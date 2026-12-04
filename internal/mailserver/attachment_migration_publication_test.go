package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestAttachmentMigrationRetainsLocalDataWhenMetadataCannotBePublished(t *testing.T) {
	directory := t.TempDir()
	const id = "metadata-publication"
	_, local := createLocalMigrationMessage(t, directory, id, multipartMessage())
	store := newMigrationFakeStore()
	metadata := (&MailServer{mailDir: directory}).metadataPath(id)
	backup := metadata + ".original"
	opts := migrationTestOptions()
	opts.DeleteLocal = true
	opts.afterRemoteVerified = func(_, _ string) error {
		if err := os.Rename(metadata, backup); err != nil {
			return err
		}
		return os.Mkdir(metadata, 0700)
	}
	summary, err := MigrateLocalAttachments(t.Context(), directory, store, opts)
	if err == nil || !strings.Contains(err.Error(), "commit migration metadata") || summary.Verified != 1 || summary.Failed != 1 || summary.LocalFilesDeleted != 0 {
		t.Fatalf("publishing metadata through occupied path = %+v, %v", summary, err)
	}
	if _, err := os.Stat(local); err != nil {
		t.Fatalf("failed metadata publication removed local attachment: %v", err)
	}
	if err := os.Remove(metadata); err != nil {
		t.Fatal(err)
	}
	if err := os.Rename(backup, metadata); err != nil {
		t.Fatal(err)
	}

	opts.afterRemoteVerified = nil
	summary, err = MigrateLocalAttachments(t.Context(), directory, store, opts)
	if err != nil || summary.LocalFilesDeleted != 1 {
		t.Fatalf("retry after clearing metadata path = %+v, %v", summary, err)
	}
}

func TestAttachmentMigrationReportsLocalCleanupFailureAfterPublication(t *testing.T) {
	directory := t.TempDir()
	const id = "local-cleanup"
	_, local := createLocalMigrationMessage(t, directory, id, multipartMessage())
	store := newMigrationFakeStore()
	original := local + ".original"
	marker := filepath.Join(local, "retained")
	opts := migrationTestOptions()
	opts.DeleteLocal = true
	opts.afterMetadataCommit = func(_, _ string) error {
		if err := os.Rename(local, original); err != nil {
			return err
		}
		if err := os.Mkdir(local, 0700); err != nil {
			return err
		}
		return os.WriteFile(marker, []byte("unrelated data"), 0600)
	}
	summary, err := MigrateLocalAttachments(t.Context(), directory, store, opts)
	if err == nil || !strings.Contains(err.Error(), "delete migrated local attachment") || summary.Failed != 1 {
		t.Fatalf("local cleanup with occupied path = %+v, %v", summary, err)
	}
	if got := migrationMetadata(t, directory, id).Attachments[0].Storage; got != attachmentStorageS3 {
		t.Fatalf("metadata backend = %s after local cleanup failure", got)
	}
	if data, err := os.ReadFile(marker); err != nil || string(data) != "unrelated data" {
		t.Fatalf("cleanup modified occupied attachment path = %q, %v", data, err)
	}
	restoreMigrationAttachment(t, marker, local, original)

	opts.afterMetadataCommit = nil
	summary, err = MigrateLocalAttachments(t.Context(), directory, store, opts)
	if err != nil || summary.AlreadyMigrated != 1 || summary.LocalFilesDeleted != 1 {
		t.Fatalf("cleanup retry = %+v, %v", summary, err)
	}
	if _, err := os.Stat(local); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("completed cleanup retained attachment: %v", err)
	}
}

func restoreMigrationAttachment(t *testing.T, marker, path, original string) {
	t.Helper()
	for _, entry := range []string{marker, path} {
		if err := os.Remove(entry); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.Rename(original, path); err != nil {
		t.Fatal(err)
	}
}
