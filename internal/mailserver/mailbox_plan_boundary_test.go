package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestMailboxMigrationRejectsInconsistentLocalAttachmentSources(t *testing.T) {
	for _, tc := range []struct {
		name, want string
		edit       func(*testing.T, string, *emailMetadata)
	}{
		{"remote objects", "must be materialized", func(_ *testing.T, _ string, meta *emailMetadata) {
			meta.Attachments[0].Storage = attachmentStorageS3
		}},
		{"missing local file", "<missing>", func(t *testing.T, path string, _ *emailMetadata) {
			if err := os.Remove(path); err != nil {
				t.Fatal(err)
			}
		}},
		{"wrong local size", "attachment size or type mismatch", func(t *testing.T, path string, _ *emailMetadata) {
			writeMigrationTestFile(t, path, "")
		}},
		{"local bytes differ from original message", "differs from original MIME", func(t *testing.T, path string, meta *emailMetadata) {
			meta.Attachments[0].ContentSHA256 = ""
			writeMigrationTestFile(t, path, strings.Repeat("z", int(meta.Attachments[0].Size)))
		}},
		{"extra attachment metadata", "metadata counts differ", func(_ *testing.T, _ string, meta *emailMetadata) {
			meta.Attachments = append(meta.Attachments, meta.Attachments[0])
		}},
		{"unreferenced local attachment", "is not referenced", func(t *testing.T, path string, _ *emailMetadata) {
			writeMigrationTestFile(t, filepath.Join(filepath.Dir(path), "extra.txt"), "keep")
		}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			root := t.TempDir()
			source := filepath.Join(root, "source")
			const id = "mail"
			_, path := createLocalMigrationMessage(t, source, id, multipartMessage())
			meta := migrationMetadata(t, source, id)
			tc.edit(t, path, &meta)
			if err := persistMigrationMetadata(source, meta); err != nil {
				t.Fatal(err)
			}
			options := migrationImportOptions(t, source)
			_, err := MigrateMailbox(t.Context(), options)
			if tc.want == "<missing>" {
				if !errors.Is(err, os.ErrNotExist) {
					t.Fatalf("migration returned %v, want missing local attachment", err)
				}
			} else if err == nil || !strings.Contains(strings.ToLower(err.Error()), strings.ToLower(tc.want)) {
				t.Fatalf("migration returned %v, want %q", err, tc.want)
			}
			if _, err := os.Stat(options.Destination); !errors.Is(err, os.ErrNotExist) {
				t.Fatalf("invalid source produced an output: %v", err)
			}
			if raw, err := os.ReadFile(filepath.Join(source, id+".eml")); err != nil || string(raw) != string(multipartMessage()) {
				t.Fatalf("invalid migration changed source email: %v", err)
			}
		})
	}
}
