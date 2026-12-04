package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestBulkDeletionPreservesOperationalState(t *testing.T) {
	dir := t.TempDir()
	server, err := NewMailServer(0, "127.0.0.1", dir)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = server.Close() })
	if err := server.storeIncomingEmail("delivered", strings.NewReader("Subject: message\r\n\r\nbody"), nil); err != nil {
		t.Fatal(err)
	}
	const content = "keep"
	paths := []string{
		filepath.Join(dir, runtimeReadinessPrefix+"pending"),
		filepath.Join(dir, quarantineDirName, "recoverable"),
		filepath.Join(dir, metadataDirectoryName, "webhook-history", "history"),
		filepath.Join(dir, metadataDirectoryName, relayJobMetadataDirectoryName, "job"),
	}
	for _, path := range paths {
		if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
			t.Fatal(err)
		}
		writeMigrationTestFile(t, path, content)
	}
	if err := server.DeleteAllEmail(); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(filepath.Join(dir, "delivered.eml")); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("delivered email remained: %v", err)
	}
	for _, path := range paths {
		if got, err := os.ReadFile(path); err != nil || string(got) != content {
			t.Fatalf("operational state %s changed: %q, %v", path, got, err)
		}
	}
}

func TestBulkDeletionReturnsInventoryErrorBeforeRemovingMessages(t *testing.T) {
	dir := t.TempDir()
	server, err := NewMailServer(0, "127.0.0.1", dir)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = server.Close() })
	if err := server.storeIncomingEmail("retained", strings.NewReader("Subject: retained\r\n\r\nfixture"), nil); err != nil {
		t.Fatal(err)
	}
	hidden := filepath.Join(filepath.Dir(dir), filepath.Base(dir)+"-backup")
	if err := os.Rename(dir, hidden); err != nil {
		t.Fatal(err)
	}
	defer func() {
		if err := os.Rename(hidden, dir); err != nil {
			t.Error(err)
		}
	}()
	err = server.DeleteAllEmail()
	if !errors.Is(err, os.ErrNotExist) || !strings.Contains(err.Error(), "list emails for deletion") {
		t.Fatalf("delete-all result = %v", err)
	}
	if _, err := server.GetEmail("retained"); err != nil {
		t.Fatalf("failed inventory affected live message: %v", err)
	}
	if _, err := os.Stat(filepath.Join(hidden, "retained.eml")); err != nil {
		t.Fatalf("failed inventory affected persisted message: %v", err)
	}
}
