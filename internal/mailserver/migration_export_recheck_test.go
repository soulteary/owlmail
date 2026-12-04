package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestMailboxExportAbortsWhenAuthorityChangesDuringCopy(t *testing.T) {
	for _, test := range []struct {
		name   string
		suffix string
		want   string
	}{
		{"control hash changed", "", "source control database changed during export"},
		{"new SQLite sidecar", "-wal", "has live journal files"},
	} {
		t.Run(test.name, func(t *testing.T) {
			options := prepareAuthorityRecheckExport(t)
			options.afterCopy = func() error {
				if test.suffix != "" {
					return os.WriteFile(options.ControlDatabase+test.suffix, []byte("new writer"), 0600)
				}
				return appendExportAuthorityChange(options.ControlDatabase)
			}

			if _, err := MigrateMailbox(t.Context(), options); err == nil || !strings.Contains(err.Error(), test.want) {
				t.Fatalf("export result = %v, want %q", err, test.want)
			}
			entries, err := os.ReadDir(filepath.Dir(options.Destination))
			if err != nil || len(entries) != 0 {
				t.Fatalf("aborted export left destination, stage, or lock: %v, %v", entries, err)
			}
		})
	}
}

func prepareAuthorityRecheckExport(t *testing.T) MailboxMigrationOptions {
	t.Helper()
	in := migrationImportOptions(t, standaloneMigrationSource(t))
	migrated, err := MigrateMailbox(t.Context(), in)
	if err != nil {
		t.Fatal(err)
	}
	return MailboxMigrationOptions{
		Source:          filepath.Join(in.Destination, "mail"),
		Destination:     filepath.Join(t.TempDir(), "export"),
		Direction:       "multiuser-to-standalone",
		MailboxID:       migrated.MailboxID,
		ControlDatabase: filepath.Join(in.Destination, "control.sqlite"),
		Offline:         true,
	}
}

func appendExportAuthorityChange(path string) error {
	file, err := os.OpenFile(path, os.O_APPEND|os.O_WRONLY, 0600)
	if err != nil {
		return err
	}
	_, writeErr := file.WriteString("changed after initial snapshot")
	return errors.Join(writeErr, file.Close())
}
