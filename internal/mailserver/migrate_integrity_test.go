package mailserver

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

func editMigrationManifest(t *testing.T, destination string, edit func(*MailboxMigrationResult)) {
	t.Helper()
	path := filepath.Join(destination, migrationManifestName)
	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	var manifest MailboxMigrationResult
	if err = json.Unmarshal(data, &manifest); err != nil {
		t.Fatal(err)
	}
	edit(&manifest)
	data, err = json.Marshal(manifest)
	if err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(path, data, 0600); err != nil {
		t.Fatal(err)
	}
}

func TestMailboxMigrationVerifiesCompletedBundleBeforeReuse(t *testing.T) {
	for _, tc := range []struct {
		name, want string
		edit       func(*testing.T, *MailboxMigrationOptions)
	}{
		{"source changed", "does not match", func(t *testing.T, o *MailboxMigrationOptions) {
			writeMigrationTestFile(t, filepath.Join(o.Source, "notes"), "source changed")
		}},
		{"requested subject changed", "does not match", func(_ *testing.T, o *MailboxMigrationOptions) { o.Subject = "stable-bob" }},
		{"manifest removed", "without a completed migration manifest", func(t *testing.T, o *MailboxMigrationOptions) {
			if err := os.Remove(filepath.Join(o.Destination, migrationManifestName)); err != nil {
				t.Fatal(err)
			}
		}},
		{"manifest replaced with directory", "invalid migration manifest", func(t *testing.T, o *MailboxMigrationOptions) {
			path := filepath.Join(o.Destination, migrationManifestName)
			if err := os.Remove(path); err != nil {
				t.Fatal(err)
			}
			if err := os.Mkdir(path, 0700); err != nil {
				t.Fatal(err)
			}
		}},
		{"manifest malformed", "unexpected end of JSON input", func(t *testing.T, o *MailboxMigrationOptions) {
			writeMigrationTestFile(t, filepath.Join(o.Destination, migrationManifestName), "{")
		}},
		{"message edited", "do not match its checksums", func(t *testing.T, o *MailboxMigrationOptions) {
			writeMigrationTestFile(t, filepath.Join(o.Destination, "mail", "source-email.eml"), "unexpected message")
		}},
		{"bundle missing target identity", "has no mailbox identity", func(t *testing.T, o *MailboxMigrationOptions) {
			editMigrationManifest(t, o.Destination, func(m *MailboxMigrationResult) { m.MailboxID = "" })
		}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			source := standaloneMigrationSource(t)
			options := migrationImportOptions(t, source)
			if _, err := MigrateMailbox(t.Context(), options); err != nil {
				t.Fatal(err)
			}
			tc.edit(t, &options)
			before, err := migrationInventory(t.Context(), options.Destination)
			if err != nil {
				t.Fatal(err)
			}
			got, err := MigrateMailbox(t.Context(), options)
			if err == nil || !strings.Contains(err.Error(), tc.want) || got.AlreadyComplete {
				t.Fatalf("retry = %+v, %v, want %q", got, err, tc.want)
			}
			after, err := migrationInventory(t.Context(), options.Destination)
			if err != nil || !reflect.DeepEqual(before, after) {
				t.Fatalf("failed verification changed existing bundle: %v", err)
			}
			if _, err := os.Stat(options.Destination + ".migration-lock"); !errors.Is(err, os.ErrNotExist) {
				t.Fatalf("migration lock leaked: %v", err)
			}
		})
	}
}

func writeMigrationTestFile(t *testing.T, path, content string) {
	t.Helper()
	if err := os.WriteFile(path, []byte(content), 0600); err != nil {
		t.Fatal(err)
	}
}

func TestMailboxMigrationRejectsJournalAndInvalidExportControl(t *testing.T) {
	source := t.TempDir()
	writeMigrationTestFile(t, filepath.Join(source, ownershipMarker), ownershipMarkerContent)
	for _, tc := range []struct {
		name, want string
		control    func(*testing.T) string
	}{
		{"relative control", "must be absolute", func(*testing.T) string { return "control.sqlite" }},
		{"directory control", "must be a regular file", func(t *testing.T) string { return t.TempDir() }},
		{"nonempty journal", "has live journal files", func(t *testing.T) string {
			path := filepath.Join(t.TempDir(), "control.sqlite")
			writeMigrationTestFile(t, path, "offline control")
			writeMigrationTestFile(t, path+"-wal", "pending write")
			return path
		}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			options := MailboxMigrationOptions{Source: source, Destination: filepath.Join(t.TempDir(), "bundle"), Direction: "multiuser-to-standalone", MailboxID: "selected", ControlDatabase: tc.control(t), Offline: true}
			if _, err := MigrateMailbox(t.Context(), options); err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("invalid export = %v, want %q", err, tc.want)
			}
			if _, err := os.Stat(options.Destination); !errors.Is(err, os.ErrNotExist) {
				t.Fatalf("invalid source published a bundle: %v", err)
			}
		})
	}
}
