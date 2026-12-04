package attachmentstore

import (
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestAttachmentHealthMonitorRejectsIncompleteConfiguration(t *testing.T) {
	for _, tc := range []struct {
		name              string
		store             Store
		interval, timeout time.Duration
		message           string
	}{
		{"missing store", nil, time.Second, time.Second, "store cannot be nil"},
		{"missing interval", newS3Store(newFakeS3Client(), "attachments", ""), 0, time.Second, "interval must be positive"},
		{"negative timeout", newS3Store(newFakeS3Client(), "attachments", ""), time.Second, -time.Second, "timeout must be positive"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			monitor, err := NewHealthMonitor(tc.store, tc.interval, tc.timeout)
			if monitor != nil || err == nil || !strings.Contains(err.Error(), tc.message) {
				t.Fatalf("NewHealthMonitor = %v, %v", monitor != nil, err)
			}
		})
	}
}

func TestS3AttachmentsRejectInvalidObjectNamesBeforeAccess(t *testing.T) {
	client := newFakeS3Client()
	store := newS3Store(client, "attachments", "inbox")
	for _, tc := range []struct{ emailID, filename, want string }{
		{"", "preview.txt", "invalid S3 attachment email ID"},
		{"message", ".", "invalid S3 attachment filename"},
	} {
		if err := store.Put(t.Context(), tc.emailID, tc.filename, "text/plain", strings.NewReader("content"), 7); err == nil || !strings.Contains(err.Error(), tc.want) {
			t.Fatalf("put with invalid object name = %v", err)
		}
		if object, err := store.Open(t.Context(), tc.emailID, tc.filename); object != nil || err == nil || !strings.Contains(err.Error(), tc.want) {
			t.Fatalf("open with invalid object name = %v, %v", object, err)
		}
	}
	if len(client.objects) != 0 {
		t.Fatalf("invalid names created %d objects", len(client.objects))
	}
	if err := store.Put(t.Context(), "message", "preview.txt", "text/plain", strings.NewReader("content"), 7); err != nil {
		t.Fatal(err)
	}
	object, err := store.Open(t.Context(), "message", "preview.txt")
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = object.Body.Close() }()
	if data, err := io.ReadAll(object.Body); err != nil || string(data) != "content" || object.Size != 7 {
		t.Fatalf("valid attachment = %q, size=%d, err=%v", data, object.Size, err)
	}
}

func TestS3AttachmentReportsMalformedSharedConfiguration(t *testing.T) {
	dir := t.TempDir()
	configFile := filepath.Join(dir, "config")
	if err := os.WriteFile(configFile, []byte("[malformed\n [not a profile\n"), 0600); err != nil {
		t.Fatal(err)
	}
	t.Setenv("AWS_CONFIG_FILE", configFile)
	t.Setenv("AWS_SHARED_CREDENTIALS_FILE", filepath.Join(dir, "credentials"))
	t.Setenv("AWS_PROFILE", "default")
	store, err := NewS3(t.Context(), S3Config{Region: "us-east-1", Bucket: "attachments", AccessKeyID: "fixture", SecretAccessKey: "fixture-secret"})
	if store != nil || err == nil || !strings.Contains(err.Error(), "load S3 configuration") {
		t.Fatalf("malformed shared configuration was accepted: %t, %v", store != nil, err)
	}
}
