package mailserver

import (
	"errors"
	"strings"
	"testing"
)

func TestAttachmentUploadValidationCleansRemotePrefixAndPreservesCleanupFailure(t *testing.T) {
	cleanupFailure := errors.New("remote cleanup unavailable")
	for _, tc := range []struct {
		name, want string
		attachment *Attachment
		cleanupErr error
	}{
		{"missing metadata", "metadata is incomplete", nil, nil},
		{"missing filename", "metadata is incomplete", &Attachment{}, cleanupFailure},
		{"outside staging directory", "validate staged attachment path", &Attachment{GeneratedFileName: "../outside"}, nil},
		{"missing staged file", "open staged attachment", &Attachment{GeneratedFileName: "missing.bin"}, cleanupFailure},
	} {
		t.Run(tc.name, func(t *testing.T) {
			store := newMemoryAttachmentStore()
			store.objects["fixture/already-uploaded"] = []byte("payload")
			store.deleteErr = tc.cleanupErr
			server := &MailServer{attachmentStore: store}
			err := server.uploadAttachments("fixture", t.TempDir(), []*Attachment{tc.attachment})
			if err == nil || !strings.Contains(err.Error(), tc.want) || (tc.cleanupErr != nil && !errors.Is(err, tc.cleanupErr)) {
				t.Fatalf("upload validation = %v, want %q and cleanup error %v", err, tc.want, tc.cleanupErr)
			}
			if _, retained := store.objects["fixture/already-uploaded"]; retained != (tc.cleanupErr != nil) {
				t.Fatalf("remote prefix retained=%t, cleanup error=%v", retained, tc.cleanupErr)
			}
		})
	}
}

func TestGetEmailWithReceivedAtReturnsDetachedMessageAndAssignedTime(t *testing.T) {
	server := storageAccountingServer(t)
	if email, received, err := server.GetEmailWithReceivedAt("missing"); email != nil || !received.IsZero() || !errors.Is(err, ErrEmailNotFound) {
		t.Fatalf("missing message = %+v, %v, %v", email, received, err)
	}
	const id = "received-fixture"
	if err := server.storeIncomingEmail(id, strings.NewReader("Subject: stored subject\r\n\r\nfixture"), nil); err != nil {
		t.Fatal(err)
	}
	assigned, ok := server.GetEmailReceivedAt(id)
	email, received, err := server.GetEmailWithReceivedAt(id)
	if err != nil || !ok || !received.Equal(assigned) || email.Subject != "stored subject" {
		t.Fatalf("snapshot = %+v, %v, %v", email, received, err)
	}
	email.Subject = "detached"
	if next, _, err := server.GetEmailWithReceivedAt(id); err != nil || next.Subject != "stored subject" {
		t.Fatalf("modifying snapshot changed persisted message: %+v, %v", next, err)
	}
}
