package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestReadOnlyRefreshPreservesValidMailAlongsideUnreadableSources(t *testing.T) {
	directory := t.TempDir()
	server, err := NewMailServerWithOptions(1025, "localhost", directory, ServerOptions{ReadOnly: true})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = server.Close() })
	writeMigrationTestFile(t, filepath.Join(directory, "valid.eml"), "Subject: valid\r\n\r\nmessage")
	writeMigrationTestFile(t, filepath.Join(directory, "corrupt.eml"), "This is not an RFC 5322 header\r\n")
	writeMigrationTestFile(t, filepath.Join(directory, "has space.eml"), "Subject: invalid ID\r\n\r\nmessage")

	err = server.RefreshReadOnlyMailbox()
	var partial *ReadOnlyRefreshPartialError
	if !errors.As(err, &partial) || !strings.Contains(err.Error(), "parse email corrupt") || !strings.Contains(err.Error(), "ignore invalid email filename") {
		t.Fatalf("observer refresh = %v, want both normalization and parse errors", err)
	}
	if got := server.GetAllEmail(); len(got) != 1 || got[0].ID != "valid" {
		t.Fatalf("observer published unexpected messages: %+v", got)
	}
	if data, err := os.ReadFile(filepath.Join(directory, "corrupt.eml")); err != nil || string(data) != "This is not an RFC 5322 header\r\n" {
		t.Fatalf("observer changed corrupt source: %q, %v", data, err)
	}
}
