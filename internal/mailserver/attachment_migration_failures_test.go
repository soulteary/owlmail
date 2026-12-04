package mailserver

import (
	"context"
	"crypto/sha256"
	"errors"
	"fmt"
	"io"
	"strings"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/attachmentstore"
)

func TestAttachmentMigrationRejectsInvalidOperationBeforePreflight(t *testing.T) {
	valid := AttachmentMigrationOptions{AttemptTimeout: time.Second}
	store := newMemoryAttachmentStore()
	for _, tc := range []struct {
		name, directory, want string
		store                 attachmentstore.Store
		options               AttachmentMigrationOptions
	}{
		{"no directory", "", "mail directory is required", store, valid},
		{"no destination", "fixture", "attachment store is required", nil, valid},
		{"negative retry count", "fixture", "retries cannot be negative", store, AttachmentMigrationOptions{Retries: -1}},
		{"no attempt limit", "fixture", "attempt timeout must be positive", store, AttachmentMigrationOptions{}},
		{"negative retry delay", "fixture", "retry delay cannot be negative", store, AttachmentMigrationOptions{AttemptTimeout: time.Second, RetryDelay: -time.Second}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			summary, err := MigrateLocalAttachments(t.Context(), tc.directory, tc.store, tc.options)
			if summary != (AttachmentMigrationSummary{}) || err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("preflight returned %+v, %v, want %q", summary, err, tc.want)
			}
		})
	}
}

type migrationReadResult struct {
	*memoryAttachmentStore
	object *attachmentstore.Object
}

func (m migrationReadResult) Open(context.Context, string, string) (*attachmentstore.Object, error) {
	return m.object, nil
}

func TestAttachmentMigrationVerifiesStreamLengthAndChecksum(t *testing.T) {
	item := attachmentMigrationItem{filename: "test.txt", size: 4, sha256: fmt.Sprintf("%x", sha256.Sum256([]byte("good")))}
	for _, tc := range []struct {
		name, body, want string
		length           int64
	}{
		{"declared length differs", "good", "size mismatch", 5},
		{"actual length differs", "small", "size mismatch", -1},
		{"checksum differs", "bad!", "SHA-256 mismatch", 4},
		{"unknown size with valid data", "good", "", -1},
	} {
		t.Run(tc.name, func(t *testing.T) {
			body := &migrationTrackingBody{Reader: strings.NewReader(tc.body)}
			store := migrationReadResult{memoryAttachmentStore: newMemoryAttachmentStore(), object: &attachmentstore.Object{Body: body, Size: tc.length}}
			err := verifyRemoteMigrationAttachment(t.Context(), store, "fixture", item)
			if !body.closed {
				t.Fatal("verification failed to close the object")
			}
			if tc.want == "" {
				if err != nil {
					t.Fatal(err)
				}
			} else if err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("verification returned %v, want %q", err, tc.want)
			}
		})
	}
}

type migrationTrackingBody struct {
	io.Reader
	closed bool
}

func (r *migrationTrackingBody) Close() error {
	r.closed = true
	return nil
}

func TestAttachmentMigrationDoesNotRetryAfterCancellation(t *testing.T) {
	store := newMemoryAttachmentStore()
	initial := errors.New("remote temporarily unavailable")
	store.openErr = initial
	ctx, cancel := context.WithCancel(t.Context())
	defer cancel()
	options := AttachmentMigrationOptions{
		Retries: 3, AttemptTimeout: time.Second, RetryDelay: time.Hour,
		Progress: func(p AttachmentMigrationProgress) {
			if p.Status == "retrying" {
				cancel()
			}
		},
	}
	attempts, err := retryAttachmentMigration(ctx, options, attachmentMigrationItem{filename: "fixture.txt"}, "fixture", false, store)
	if attempts != 1 || !errors.Is(err, initial) || !errors.Is(err, context.Canceled) {
		t.Fatalf("canceled migration = %d attempts, %v", attempts, err)
	}
}
