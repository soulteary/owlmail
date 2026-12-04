package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestOwnershipDirectoryPreservesUnrecognizedOrNonregularMarkers(t *testing.T) {
	for _, tc := range []struct {
		name, expected string
		create         func(*testing.T, string)
	}{
		{"directory marker", "invalid multiuser directory marker", func(t *testing.T, path string) {
			t.Helper()
			if err := os.Mkdir(path, 0700); err != nil {
				t.Fatal(err)
			}
		}},
		{"future format", "unsupported multiuser directory format", func(t *testing.T, path string) {
			t.Helper()
			writeMigrationTestFile(t, path, "future-format")
		}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			dir := t.TempDir()
			path := filepath.Join(dir, ownershipMarker)
			tc.create(t, path)
			original, err := os.Lstat(path)
			if err != nil {
				t.Fatal(err)
			}
			if err := prepareOwnershipDirectory(dir, true); err == nil || !strings.Contains(err.Error(), tc.expected) {
				t.Fatalf("unexpected marker was accepted: %v", err)
			}
			current, err := os.Lstat(path)
			if err != nil || !os.SameFile(original, current) || current.Size() != original.Size() {
				t.Fatalf("failed validation replaced a marker: %v, %v", current, err)
			}
		})
	}
}

func TestOwnershipDirectoryDoesNotCreateMissingSpool(t *testing.T) {
	dir := filepath.Join(t.TempDir(), "absent")
	if err := prepareOwnershipDirectory(dir, true); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("opening missing ownership directory = %v", err)
	}
	if _, err := os.Stat(dir); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("ownership validation created a spool: %v", err)
	}
}
