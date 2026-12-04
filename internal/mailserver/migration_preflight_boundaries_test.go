package mailserver

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestMailboxMigrationDoesNotCreateDestinationForInvalidImportParameters(t *testing.T) {
	options := migrationImportOptions(t, standaloneMigrationSource(t))
	for _, test := range []struct {
		name, want string
		edit       func(*MailboxMigrationOptions)
	}{
		{"relative source", "must be absolute", func(opts *MailboxMigrationOptions) { opts.Source = "relative-source" }},
		{"incomplete identity", "explicit namespace/subject", func(opts *MailboxMigrationOptions) { opts.Subject = "" }},
		{"unexpected control file", "no source control database", func(opts *MailboxMigrationOptions) { opts.ControlDatabase = "unexpected" }},
		{"incomplete export", "exactly one mailbox ID", func(opts *MailboxMigrationOptions) { opts.Direction = "multiuser-to-standalone" }},
	} {
		t.Run(test.name, func(t *testing.T) {
			current := options
			test.edit(&current)
			_, err := MigrateMailbox(t.Context(), current)
			if err == nil || !strings.Contains(err.Error(), test.want) {
				t.Fatalf("migration = %v, want %q", err, test.want)
			}
			assertNoMigrationPublication(t, current.Destination)
		})
	}
}

func TestMailboxExportRejectsRelativeControlDatabase(t *testing.T) {
	options := prepareAuthorityRecheckExport(t)
	options.ControlDatabase = "relative.sqlite"
	_, err := MigrateMailbox(t.Context(), options)
	if err == nil || !strings.Contains(err.Error(), "source control database must be absolute") {
		t.Fatalf("export = %v, want absolute database path", err)
	}
	assertNoMigrationPublication(t, options.Destination)
}

func TestMailboxExportRejectsUnreadableSourceOwnerMetadata(t *testing.T) {
	options := prepareAuthorityRecheckExport(t)
	metadata := (&MailServer{mailDir: options.Source}).metadataPath("source-email")
	if err := os.Remove(metadata); err != nil {
		t.Fatal(err)
	}
	_, err := MigrateMailbox(t.Context(), options)
	if !os.IsNotExist(err) {
		t.Fatalf("export = %v, want missing source metadata", err)
	}
	assertNoMigrationPublication(t, options.Destination)
	if _, err := os.Stat(filepath.Join(options.Source, "source-email.eml")); err != nil {
		t.Fatalf("export changed source mail: %v", err)
	}
}

func assertNoMigrationPublication(t *testing.T, destination string) {
	t.Helper()
	entries, err := os.ReadDir(filepath.Dir(destination))
	if err != nil || len(entries) != 0 {
		t.Fatalf("invalid export left destination, lock or temporary bundle: %v, %v", entries, err)
	}
}
