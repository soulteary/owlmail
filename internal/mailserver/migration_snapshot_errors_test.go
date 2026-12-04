package mailserver

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestMigrationInventoryReportsMissingRootAndCancellation(t *testing.T) {
	root := t.TempDir()
	if files, err := migrationInventory(t.Context(), filepath.Join(root, "missing")); len(files) != 0 || !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("missing migration inventory = %v, %v", files, err)
	}
	ctx, cancel := context.WithCancel(t.Context())
	cancel()
	if files, err := migrationInventory(ctx, root); len(files) != 0 || !errors.Is(err, context.Canceled) {
		t.Fatalf("canceled migration inventory = %v, %v", files, err)
	}
}

func TestMigrationCopyRefusesChangedAndOccupiedPaths(t *testing.T) {
	source := t.TempDir()
	destination := t.TempDir()
	path := filepath.Join(source, "message.eml")
	writeMigrationTestFile(t, path, "original")
	inventory, err := migrationInventory(t.Context(), source)
	if err != nil {
		t.Fatal(err)
	}
	writeMigrationTestFile(t, path, "changed after inventory")
	if err := copyMigrationInventory(t.Context(), source, destination, inventory); err == nil || !strings.Contains(err.Error(), "source changed") {
		t.Fatalf("changed source returned %v", err)
	}
	existing := filepath.Join(destination, "occupied.eml")
	writeMigrationTestFile(t, existing, "existing destination")
	if err := copyMigrationFile(t.Context(), path, existing); !errors.Is(err, os.ErrExist) {
		t.Fatalf("occupied destination returned %v", err)
	}
	if data, err := os.ReadFile(existing); err != nil || string(data) != "existing destination" {
		t.Fatalf("occupied destination changed to %q, %v", data, err)
	}
}

func TestMigrationCopyRejectsNonFileSourcesAndBlockedParents(t *testing.T) {
	source, destination := t.TempDir(), t.TempDir()
	incompatible := filepath.Join(destination, "as-file")
	writeMigrationTestFile(t, incompatible, "occupied parent")
	for _, item := range []migrationFile{
		{Path: "as-file", Kind: "directory"},
		{Path: "as-file/mail.eml", Kind: "file"},
		{Path: "missing.eml", Kind: "file"},
	} {
		if err := copyMigrationInventory(t.Context(), source, destination, []migrationFile{item}); err == nil {
			t.Fatalf("copied incompatible inventory item %+v", item)
		}
	}
	if err := copyMigrationFile(t.Context(), source, filepath.Join(destination, "file")); err == nil || !strings.Contains(err.Error(), "must be regular") {
		t.Fatalf("copying source directory as a file returned %v", err)
	}
}
