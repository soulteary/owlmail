package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestMailDeletionKeepsDurableFenceUntilMetadataCleanupSucceeds(t *testing.T) {
	server := storageAccountingServer(t)
	const id = "recovery-delete"
	if err := server.storeIncomingEmail(id, strings.NewReader("Subject: retained fence\r\n\r\nmessage"), nil); err != nil {
		t.Fatal(err)
	}
	metadata := server.metadataPath(id)
	if err := os.Remove(metadata); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(metadata, 0700); err != nil {
		t.Fatal(err)
	}
	obstruction := filepath.Join(metadata, "local-artifact")
	writeMigrationTestFile(t, obstruction, "temporary metadata obstruction")

	err := server.DeleteEmail(id)
	if err == nil || !strings.Contains(err.Error(), "delete email metadata") {
		t.Fatalf("delete = %v, want metadata failure", err)
	}
	fence := deletionFencePath(server.mailDir, id)
	if _, err := os.Stat(fence); err != nil {
		t.Fatalf("incomplete deletion lost its durable fence: %v", err)
	}
	if err := os.Remove(obstruction); err != nil {
		t.Fatal(err)
	}
	if err := server.DeleteEmail(id); err != nil {
		t.Fatalf("retry failed despite repaired metadata: %v", err)
	}
	if _, err := os.Stat(fence); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("completed deletion retained fence: %v", err)
	}
	if _, err := server.GetEmail(id); !errors.Is(err, ErrEmailNotFound) {
		t.Fatalf("completed deletion retained runtime message: %v", err)
	}
}

func TestDeletionFenceRejectsInvalidSourceAndUnavailableStorage(t *testing.T) {
	server := &MailServer{mailDir: filepath.Join(t.TempDir(), "missing directory")}
	if err := server.ensureDeletionFence("../outside"); err == nil {
		t.Fatal("invalid mail ID recorded a deletion fence")
	}
	if err := server.ensureDeletionFence("missing"); !errors.Is(err, os.ErrNotExist) || !strings.Contains(err.Error(), "create email deletion fence") {
		t.Fatalf("fencing unavailable storage = %v", err)
	}
}
