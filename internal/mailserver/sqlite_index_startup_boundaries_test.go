package mailserver

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestSQLiteIndexRejectsObstructedPathsWithoutChangingExistingFiles(t *testing.T) {
	root := t.TempDir()
	existing := filepath.Join(root, "existing-data")
	writeMigrationTestFile(t, existing, "unrelated data")
	for _, test := range []struct{ name, path, want string }{
		{"empty path", " ", "path cannot be empty"},
		{"parent blocked", filepath.Join(existing, "index.sqlite"), "create SQLite mailbox index directory"},
		{"target is directory", root, "create SQLite mailbox index"},
		{"target not a database", existing, "initialize SQLite mailbox index"},
	} {
		t.Run(test.name, func(t *testing.T) {
			index, err := NewSQLiteMailboxIndex(test.path)
			if index != nil {
				_ = index.Close()
				t.Fatal("opened index on an invalid path")
			}
			if err == nil || !strings.Contains(err.Error(), test.want) {
				t.Fatalf("index startup = %v, want %q", err, test.want)
			}
		})
	}
	raw, err := os.ReadFile(existing)
	if err != nil || string(raw) != "unrelated data" {
		t.Fatalf("index startup modified existing data: %q, %v", raw, err)
	}
}
