package mailserver

import (
	"bytes"
	"context"
	"errors"
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/attachmentstore"
)

func TestReadEmailAttachmentLocal(t *testing.T) {
	ms, err := NewMailServer(1025, "localhost", t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = ms.Close() })
	const id = "duplicates"
	message := bytes.ReplaceAll(twoTextAttachmentMessage("data", "more"), []byte("second.txt"), []byte("first.txt"))
	if err := ms.storeIncomingEmail(id, bytes.NewReader(message), nil); err != nil {
		t.Fatal(err)
	}
	email, err := ms.GetEmail(id)
	if err != nil || len(email.Attachments) != 2 {
		t.Fatalf("fixture: %v, %v", email, err)
	}
	first, second := email.Attachments[0], email.Attachments[1]
	if first.FileName != second.FileName || first.GeneratedFileName == second.GeneratedFileName {
		t.Fatal("expected duplicate original names with distinct storage names")
	}
	for _, item := range email.Attachments {
		got, err := ms.ReadEmailAttachment(t.Context(), id, item.GeneratedFileName, 4)
		if err != nil || got.SHA256 != item.ContentSHA256 || got.ContentType != item.ContentType || len(got.Content) != 4 {
			t.Fatalf("exact limit read: %+v, %v", got, err)
		}
		if partial, err := ms.ReadEmailAttachment(t.Context(), id, item.GeneratedFileName, 3); partial != nil || !errors.Is(err, ErrAttachmentTooLarge) {
			t.Fatalf("oversized: %+v, %v", partial, err)
		}
	}
	path := filepath.Join(ms.GetMailDir(), id, first.GeneratedFileName)
	if err := os.WriteFile(path, []byte("oops"), 0600); err != nil {
		t.Fatal(err)
	}
	if got, err := ms.ReadEmailAttachment(t.Context(), id, first.GeneratedFileName, 4); err == nil || got != nil {
		t.Fatal("accepted attachment with invalid checksum")
	}
	if err := os.Remove(path); err != nil {
		t.Fatal(err)
	}
	if got, err := ms.ReadEmailAttachment(t.Context(), id, first.GeneratedFileName, 4); err == nil || got != nil {
		t.Fatal("missing local file returned data")
	}
	if err := ms.DeleteEmail(id); err != nil {
		t.Fatalf("leaked source lease: %v", err)
	}
}

func newAttachmentReaderFixture(t *testing.T, store attachmentstore.Store) *MailServer {
	t.Helper()
	ms, err := NewMailServerWithOptions(1025, "localhost", t.TempDir(), ServerOptions{AttachmentStore: store})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = ms.Close() })
	email := &Email{Attachments: []*Attachment{{FileName: "sample", GeneratedFileName: "object", Storage: "s3"}}}
	if err := ms.SaveEmailToStore("sample", false, &Envelope{}, email); err != nil {
		t.Fatal(err)
	}
	return ms
}

func TestReadEmailAttachmentChecksRemoteStreamLength(t *testing.T) {
	for _, tc := range []struct {
		name      string
		size      int64
		content   string
		wantError bool
	}{
		{"empty", 0, "", false},
		{"unknown length", -1, "data", false},
		{"larger than declared", 2, "data", true},
		{"shorter than declared", 4, "ab", true},
		{"advertised overflow", 5, "abcde", true},
		{"unknown overflow", -1, "abcdefghijkl", true},
		{"understated overflow", 1, "abcdefghijkl", true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			reader := strings.NewReader(tc.content)
			store := &missingAttachmentBodyStore{memoryAttachmentStore: newMemoryAttachmentStore(), result: &attachmentstore.Object{Body: io.NopCloser(reader), Size: tc.size}}
			ms := newAttachmentReaderFixture(t, store)
			got, err := ms.ReadEmailAttachment(t.Context(), "sample", "object", 4)
			if (err != nil) != tc.wantError || (got == nil) != tc.wantError || (got != nil && string(got.Content) != tc.content) {
				t.Fatalf("data %+v, error %v", got, err)
			}
			if read := len(tc.content) - reader.Len(); read > 5 || (tc.size > 4 && read != 0) {
				t.Fatalf("unexpected stream consumption %d", read)
			}
			if len(tc.content) > 4 && !errors.Is(err, ErrAttachmentTooLarge) {
				t.Fatalf("size refusal: %v", err)
			}
			if err := ms.DeleteEmail("sample"); err != nil {
				t.Fatal(err)
			}
		})
	}
}

type blockedAttachmentBody struct {
	reading chan struct{}
	closed  chan struct{}
}

func (body *blockedAttachmentBody) Read([]byte) (int, error) {
	close(body.reading)
	<-body.closed
	return 0, io.ErrClosedPipe
}

func (body *blockedAttachmentBody) Close() error {
	close(body.closed)
	return nil
}

func TestReadEmailAttachmentCancellationAndSourceLease(t *testing.T) {
	body := &blockedAttachmentBody{reading: make(chan struct{}), closed: make(chan struct{})}
	store := &missingAttachmentBodyStore{memoryAttachmentStore: newMemoryAttachmentStore(), result: &attachmentstore.Object{Body: body, Size: -1}}
	ms := newAttachmentReaderFixture(t, store)
	ctx, cancel := context.WithCancel(t.Context())
	defer cancel()
	done := make(chan error, 1)
	go func() {
		_, err := ms.ReadEmailAttachment(ctx, "sample", "object", 4)
		done <- err
	}()
	select {
	case <-body.reading:
	case <-time.After(3 * time.Second):
		t.Fatal("read did not start")
	}
	if err := ms.DeleteEmail("sample"); !errors.Is(err, ErrEmailSourceInUse) {
		t.Fatalf("concurrent delete: %v", err)
	}
	cancel()
	select {
	case err := <-done:
		if !errors.Is(err, context.Canceled) {
			t.Fatalf("canceled read: %v", err)
		}
	case <-time.After(3 * time.Second):
		t.Fatal("canceled read did not finish")
	}
	if err := ms.DeleteEmail("sample"); err != nil {
		t.Fatalf("delete after cancellation: %v", err)
	}
}

func TestReadEmailAttachmentPropagatesOpenDeadline(t *testing.T) {
	store := newMemoryAttachmentStore()
	store.blockOpen = true
	ms := newAttachmentReaderFixture(t, store)
	ms.attachmentOpenTimeout = 2 * time.Second
	ctx, cancel := context.WithTimeout(t.Context(), 50*time.Millisecond)
	defer cancel()
	start := time.Now()
	if _, err := ms.ReadEmailAttachment(ctx, "sample", "object", 4); !errors.Is(err, context.DeadlineExceeded) || time.Since(start) >= time.Second {
		t.Fatalf("caller deadline did not reach the remote store: %v", err)
	}
	if err := ms.DeleteEmail("sample"); err != nil {
		t.Fatalf("delete after timeout: %v", err)
	}
}

func TestReadEmailAttachmentHardLimit(t *testing.T) {
	data := bytes.Repeat([]byte("z"), MaximumAttachmentReadBytes+1)
	store := &missingAttachmentBodyStore{memoryAttachmentStore: newMemoryAttachmentStore(), result: &attachmentstore.Object{Body: io.NopCloser(bytes.NewReader(data[:MaximumAttachmentReadBytes])), Size: -1}}
	ms := newAttachmentReaderFixture(t, store)
	got, err := ms.ReadEmailAttachment(t.Context(), "sample", "object", MaximumAttachmentReadBytes)
	if err != nil || len(got.Content) != MaximumAttachmentReadBytes {
		t.Fatalf("exact limit: %v", err)
	}
	store.result.Body = io.NopCloser(bytes.NewReader(data))
	if partial, err := ms.ReadEmailAttachment(t.Context(), "sample", "object", MaximumAttachmentReadBytes); partial != nil || !errors.Is(err, ErrAttachmentTooLarge) {
		t.Fatalf("expected rejection above the hard limit: %v", err)
	}
}
