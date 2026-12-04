package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestReadOnlyObserverRetainsSnapshotWhenPublicationInventoryFails(t *testing.T) {
	root := t.TempDir()
	dir := filepath.Join(root, "mail")
	if err := os.Mkdir(dir, 0700); err != nil {
		t.Fatal(err)
	}
	writeMigrationTestFile(t, filepath.Join(dir, "stable.eml"), "Subject: stable\r\n\r\nfixture")
	observer, err := NewMailServerWithOptions(0, "127.0.0.1", dir, ServerOptions{ReadOnly: true})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = observer.Close() })
	if err := observer.RefreshReadOnlyMailbox(); err != nil {
		t.Fatal(err)
	}
	writeMigrationTestFile(t, filepath.Join(dir, "fresh.eml"), "Subject: fresh\r\n\r\nfixture")
	moved := filepath.Join(root, "moved")
	observer.beforeReadOnlyPublish = func(string) {
		observer.beforeReadOnlyPublish = nil
		if err := os.Rename(dir, moved); err != nil {
			t.Fatal(err)
		}
	}
	err = observer.RefreshReadOnlyMailbox()
	var partial *ReadOnlyRefreshPartialError
	if !errors.As(err, &partial) || !errors.Is(err, os.ErrNotExist) || !strings.Contains(err.Error(), "rescan mail directory") {
		t.Fatalf("refresh result = %v", err)
	}
	if snapshot := observer.GetAllEmail(); len(snapshot) != 1 || snapshot[0].ID != "stable" {
		t.Fatalf("unverified inventory changed snapshot: %v", snapshot)
	}
	if err := os.Rename(moved, dir); err != nil {
		t.Fatal(err)
	}
	if err := observer.RefreshReadOnlyMailbox(); err != nil {
		t.Fatal(err)
	}
	if _, err := observer.GetEmail("fresh"); err != nil {
		t.Fatalf("valid new message remained hidden after inventory recovery: %v", err)
	}
}

func TestReadOnlyObserverReportsInvalidMessagesAlongsideValidNewMail(t *testing.T) {
	dir := t.TempDir()
	observer, err := NewMailServerWithOptions(0, "127.0.0.1", dir, ServerOptions{ReadOnly: true})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = observer.Close() })
	for name, content := range map[string]string{
		"valid.eml":         "Subject: valid\r\n\r\nfixture",
		"invalid email.eml": "Subject: ignored\r\n\r\nfixture",
		"malformed.eml":     "invalid header\r\n\r\n",
	} {
		writeMigrationTestFile(t, filepath.Join(dir, name), content)
	}
	if err := os.Symlink(filepath.Join(dir, "missing"), filepath.Join(dir, "unavailable.eml")); err != nil {
		t.Fatal(err)
	}
	err = observer.RefreshReadOnlyMailbox()
	var partial *ReadOnlyRefreshPartialError
	if !errors.As(err, &partial) {
		t.Fatalf("observer returned %v, want partial error", err)
	}
	for _, expected := range []string{"ignore invalid email filename", "parse email malformed", "open email unavailable"} {
		if !strings.Contains(err.Error(), expected) {
			t.Fatalf("partial error %v is missing %q", err, expected)
		}
	}
	if messages := observer.GetAllEmail(); len(messages) != 1 || messages[0].ID != "valid" {
		t.Fatalf("observer published unexpected messages: %v", messages)
	}
}
