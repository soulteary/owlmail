package mailserver

import (
	"context"
	"crypto/sha256"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestLegacyAttachmentRestoreRefusesIncompleteMetadataWithoutPartialAssignment(t *testing.T) {
	root := t.TempDir()
	server := &MailServer{mailDir: root}
	directory := filepath.Join(root, "fixture")
	if err := os.Mkdir(directory, 0700); err != nil {
		t.Fatal(err)
	}
	for name, body := range map[string]string{"saved-first.txt": "first", "saved-last.txt": "last"} {
		if err := os.WriteFile(filepath.Join(directory, name), []byte(body), 0600); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.Mkdir(filepath.Join(directory, "ignored-directory"), 0700); err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		name, want string
		last       *Attachment
	}{
		{"absent metadata", "metadata is incomplete", nil},
		{"absent digest", "content digest is missing", &Attachment{FileName: "last.txt", Size: 4}},
		{"mismatched extension", "cannot be uniquely matched", &Attachment{FileName: "last.pdf", Size: 4, ContentSHA256: fmt.Sprintf("%x", sha256.Sum256([]byte("last")))}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			first := &Attachment{FileName: "first.txt", Size: 5, ContentSHA256: fmt.Sprintf("%x", sha256.Sum256([]byte("first")))}
			err := server.restoreLegacyLocalAttachmentMetadataContext(t.Context(), "fixture", []*Attachment{first, tc.last})
			if err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("legacy mapping returned %v, want %q", err, tc.want)
			}
			if first.GeneratedFileName != "" || first.Transformed {
				t.Fatalf("failed mapping changed earlier metadata: %+v", first)
			}
		})
	}
}

func TestLegacyAttachmentRestoreDoesNotStartWhenCancelled(t *testing.T) {
	server := &MailServer{mailDir: t.TempDir()}
	ctx, cancel := context.WithCancel(t.Context())
	cancel()
	err := server.restoreLegacyLocalAttachmentMetadataContext(ctx, "missing", []*Attachment{{FileName: "fixture.txt"}})
	if !errors.Is(err, context.Canceled) {
		t.Fatalf("cancelled attachment scan returned %v", err)
	}
	if _, err := attachmentFileSHA256Context(ctx, filepath.Join(server.mailDir, "missing")); !errors.Is(err, context.Canceled) {
		t.Fatalf("cancelled attachment hashing returned %v", err)
	}
}
