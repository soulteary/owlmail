package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestMailboxMigrationReleasesStageAfterOwnerBindingFails(t *testing.T) {
	source := standaloneMigrationSource(t)
	options := migrationImportOptions(t, source)
	options.Subject = " invalid "
	_, err := MigrateMailbox(t.Context(), options)
	if err == nil || !strings.Contains(err.Error(), "invalid identity") {
		t.Fatalf("migration accepted invalid owner: %v", err)
	}
	entries, err := os.ReadDir(filepath.Dir(options.Destination))
	if err != nil || len(entries) != 0 {
		t.Fatalf("failed migration left lock or stage: %v, %v", entries, err)
	}
	options.Subject = "valid-owner"
	result, err := MigrateMailbox(t.Context(), options)
	if err != nil || result.MailboxID == "" || result.Emails != 1 || result.Attachments != 1 {
		t.Fatalf("retry with valid owner = %+v, %v", result, err)
	}
}

func TestMailboxMigrationRejectsInvalidDestinationAndIncompleteAuthority(t *testing.T) {
	for _, tc := range []struct {
		name, want string
		edit       func(*testing.T, *MailboxMigrationOptions)
	}{
		{"missing destination parent", "", func(_ *testing.T, o *MailboxMigrationOptions) {
			o.Destination = filepath.Join(filepath.Dir(o.Destination), "missing", "bundle")
		}},
		{"incomplete import owner", "import requires explicit namespace", func(_ *testing.T, o *MailboxMigrationOptions) { o.Namespace = "" }},
		{"incomplete export authority", "requires exactly one mailbox ID", func(_ *testing.T, o *MailboxMigrationOptions) { o.Direction = "multiuser-to-standalone" }},
		{"invalid direction", "invalid migration direction", func(_ *testing.T, o *MailboxMigrationOptions) { o.Direction = "invalid" }},
		{"source is a file", "source must be a real directory", func(_ *testing.T, o *MailboxMigrationOptions) {
			o.Source = filepath.Join(o.Source, "source-email.eml")
		}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			source := standaloneMigrationSource(t)
			options := migrationImportOptions(t, source)
			tc.edit(t, &options)
			_, err := MigrateMailbox(t.Context(), options)
			if tc.want == "" {
				if !errors.Is(err, os.ErrNotExist) {
					t.Fatalf("missing parent returned %v", err)
				}
			} else if err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("invalid migration returned %v, want %q", err, tc.want)
			}
			if _, err := os.Stat(options.Destination + ".migration-lock"); !errors.Is(err, os.ErrNotExist) {
				t.Fatalf("preflight unexpectedly left a lock: %v", err)
			}
			if _, err := os.Stat(filepath.Join(source, "source-email.eml")); err != nil {
				t.Fatalf("preflight changed source: %v", err)
			}
		})
	}
}
