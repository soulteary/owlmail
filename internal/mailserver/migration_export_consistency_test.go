package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestMailboxExportRefusesControlDatabaseChangesBeforePublishing(t *testing.T) {
	for _, tc := range []struct {
		name, want string
		edit       func(*testing.T, string)
	}{
		{"control content changed", "source control database changed", appendMigrationFixtureByte},
		{"writer sidecar appeared", "has live journal files", func(t *testing.T, source string) {
			writeMigrationTestFile(t, source+"-wal", "fixture WAL appeared")
		}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			ctx := t.Context()
			original := standaloneMigrationSource(t)
			importOptions := migrationImportOptions(t, original)
			imported, err := MigrateMailbox(ctx, importOptions)
			if err != nil {
				t.Fatal(err)
			}
			control := filepath.Join(importOptions.Destination, "control.sqlite")
			destination := filepath.Join(t.TempDir(), "export")
			opts := MailboxMigrationOptions{
				Direction: "multiuser-to-standalone",
				Source:    filepath.Join(importOptions.Destination, "mail"), Destination: destination,
				ControlDatabase: control, MailboxID: imported.MailboxID, Offline: true,
				afterCopy: func() error { tc.edit(t, control); return nil },
			}
			if _, err := MigrateMailbox(ctx, opts); err == nil || !strings.Contains(strings.ToLower(err.Error()), strings.ToLower(tc.want)) {
				t.Fatalf("export returned %v, want %q", err, tc.want)
			}
			if _, err := os.Stat(destination); !errors.Is(err, os.ErrNotExist) {
				t.Fatalf("export published incomplete output: %v", err)
			}
			entries, err := os.ReadDir(filepath.Dir(destination))
			if err != nil || len(entries) != 0 {
				t.Fatalf("temporary export contents remained: %v, %v", entries, err)
			}
		})
	}
}

func appendMigrationFixtureByte(t *testing.T, source string) {
	t.Helper()
	old, err := os.ReadFile(source)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(source, append(old, 'x'), 0600); err != nil {
		t.Fatal(err)
	}
}
