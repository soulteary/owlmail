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

func TestMailboxMigrationRejectsInconsistentAttachmentMetadata(t *testing.T) {
	for _, tc := range []struct {
		name, want string
		edit       func(*testing.T, string, *emailMetadata)
	}{
		{"missing attachment", "no such file", func(t *testing.T, path string, _ *emailMetadata) {
			if err := os.Remove(path); err != nil {
				t.Fatal(err)
			}
		}},
		{"wrong attachment size", "attachment size or type mismatch", func(t *testing.T, path string, _ *emailMetadata) {
			writeMigrationTestFile(t, path, "a different length")
		}},
		{"different MIME body", "local attachment differs from original MIME", func(t *testing.T, path string, info *emailMetadata) {
			writeMigrationTestFile(t, path, "world")
			hash, err := migrationHashFile(t.Context(), path)
			if err != nil {
				t.Fatal(err)
			}
			info.Attachments[0].ContentSHA256 = hash
		}},
		{"stray attachment", "not referenced by metadata", func(t *testing.T, path string, _ *emailMetadata) {
			writeMigrationTestFile(t, filepath.Join(filepath.Dir(path), "stray.txt"), "unmapped")
		}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			source := standaloneMigrationSource(t)
			server := &MailServer{mailDir: source}
			info, err := server.loadEmailMetadata("source-email")
			if err != nil {
				t.Fatal(err)
			}
			attachment := filepath.Join(source, info.ID, info.Attachments[0].GeneratedFileName)
			tc.edit(t, attachment, &info)
			data, err := json.Marshal(info)
			if err != nil {
				t.Fatal(err)
			}
			writeMigrationTestFile(t, server.metadataPath(info.ID), string(data))
			options := migrationImportOptions(t, source)
			before, err := migrationInventory(t.Context(), source)
			if err != nil {
				t.Fatal(err)
			}
			if _, err := MigrateMailbox(t.Context(), options); err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("migration returned %v, want %q", err, tc.want)
			}
			after, err := migrationInventory(t.Context(), source)
			if err != nil || !reflect.DeepEqual(before, after) {
				t.Fatalf("rejected migration changed its source: %v", err)
			}
			if _, err := os.Stat(options.Destination); !errors.Is(err, os.ErrNotExist) {
				t.Fatalf("rejected migration published an output directory: %v", err)
			}
		})
	}
}
