package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

func TestMailboxMigrationRebuildsLegacyMetadataWithoutChangingSource(t *testing.T) {
	source := standaloneMigrationSource(t)
	oldMetadata := filepath.Join(source, metadataDirectoryName, "source-email.json")
	if err := os.Remove(oldMetadata); err != nil {
		t.Fatal(err)
	}
	ctx := t.Context()
	before, err := migrationInventory(ctx, source)
	if err != nil {
		t.Fatal(err)
	}
	options := migrationImportOptions(t, source)
	result, err := MigrateMailbox(ctx, options)
	if err != nil {
		t.Fatal(err)
	}
	if result.Emails != 1 || result.Attachments != 1 || result.MailboxID == "" {
		t.Fatalf("recovered inventory = %+v", result)
	}
	destination := &MailServer{mailDir: filepath.Join(options.Destination, "mail"), requireOwnership: true}
	metadata, err := destination.loadEmailMetadata("source-email")
	if err != nil {
		t.Fatal(err)
	}
	if metadata.Ownership == nil || metadata.Ownership.MailboxID != result.MailboxID ||
		len(metadata.Attachments) != 1 || metadata.Attachments[0].ContentSHA256 == "" {
		t.Fatalf("legacy metadata was not rebuilt: %+v", metadata)
	}
	after, err := migrationInventory(ctx, source)
	if err != nil || !reflect.DeepEqual(before, after) {
		t.Fatalf("legacy source changed during migration: %v", err)
	}
	if _, err := os.Stat(oldMetadata); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("legacy source metadata was unexpectedly created: %v", err)
	}
}

func TestMailboxMigrationPreservesExistingLockAndDestination(t *testing.T) {
	for _, tc := range []struct {
		name, suffix, message string
	}{
		{"lock", ".migration-lock", "acquire destination migration lock"},
		{"destination", "", "destination already exists"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			source := standaloneMigrationSource(t)
			options := migrationImportOptions(t, source)
			path := options.Destination + tc.suffix
			const original = "unrelated operator data"
			if err := os.WriteFile(path, []byte(original), 0600); err != nil {
				t.Fatal(err)
			}
			if _, err := MigrateMailbox(t.Context(), options); err == nil || !strings.Contains(err.Error(), tc.message) {
				t.Fatalf("migration error = %v, want %q", err, tc.message)
			}
			got, err := os.ReadFile(path)
			if err != nil || string(got) != original {
				t.Fatalf("existing %s = %q, error = %v", tc.name, got, err)
			}
		})
	}
}

func TestMailboxMigrationDoesNotReplaceDestinationCreatedDuringCopy(t *testing.T) {
	source := standaloneMigrationSource(t)
	options := migrationImportOptions(t, source)
	sourceMessage := filepath.Join(source, "source-email.eml")
	original, err := os.ReadFile(sourceMessage)
	if err != nil {
		t.Fatal(err)
	}
	const externalData = "operator-created file"
	options.afterCopy = func() error {
		return os.WriteFile(options.Destination, []byte(externalData), 0600)
	}
	if _, err := MigrateMailbox(t.Context(), options); err == nil || !strings.Contains(err.Error(), "appeared during copy") {
		t.Fatalf("migration error = %v, want destination collision", err)
	}
	got, err := os.ReadFile(options.Destination)
	if err != nil || string(got) != externalData {
		t.Fatalf("destination = %q, error = %v", got, err)
	}
	current, err := os.ReadFile(sourceMessage)
	if err != nil || string(current) != string(original) {
		t.Fatalf("source message changed: %v", err)
	}
	entries, err := os.ReadDir(filepath.Dir(options.Destination))
	if err != nil || len(entries) != 1 {
		t.Fatalf("migration staged files survived: %v, error = %v", entries, err)
	}
}

func TestMailboxMigrationRejectsCorruptLegacyContent(t *testing.T) {
	for _, tc := range []struct {
		name string
		edit func(*testing.T, string)
		want string
	}{
		{
			name: "attachment bytes changed without size change",
			edit: func(t *testing.T, source string) {
				t.Helper()
				reader := &MailServer{mailDir: source}
				metadata, err := reader.loadEmailMetadata("source-email")
				if err != nil {
					t.Fatal(err)
				}
				path := filepath.Join(source, "source-email", metadata.Attachments[0].GeneratedFileName)
				if err := os.WriteFile(path, []byte("HELLO"), 0600); err != nil {
					t.Fatal(err)
				}
			},
			want: "attachment checksum mismatch",
		},
		{
			name: "invalid saved metadata",
			edit: func(t *testing.T, source string) {
				t.Helper()
				path := filepath.Join(source, metadataDirectoryName, "source-email.json")
				if err := os.WriteFile(path, []byte("{"), 0600); err != nil {
					t.Fatal(err)
				}
			},
			want: "unexpected",
		},
	} {
		t.Run(tc.name, func(t *testing.T) {
			source := standaloneMigrationSource(t)
			tc.edit(t, source)
			options := migrationImportOptions(t, source)
			if _, err := MigrateMailbox(t.Context(), options); err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("migration error = %v, want %q", err, tc.want)
			}
			if _, err := os.Stat(options.Destination); !errors.Is(err, os.ErrNotExist) {
				t.Fatalf("invalid source published a destination: %v", err)
			}
		})
	}
}
