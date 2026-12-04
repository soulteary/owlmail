package mailserver

import (
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestBoundedRawReadReportsInvalidLimitAndDirectoryAtMessagePath(t *testing.T) {
	server := storageAccountingServer(t)
	const id = "raw-fixture"
	path := filepath.Join(server.mailDir, id+".eml")
	writeMigrationTestFile(t, path, "Subject: raw source\r\n\r\nfixture")
	if _, _, _, err := server.GetRawEmailContentLimit(id, 0); err == nil || !strings.Contains(err.Error(), "positive") {
		t.Fatalf("zero byte limit = %v", err)
	}
	if _, _, _, err := server.GetRawEmailContentLimit("missing", 4); err == nil || !strings.Contains(err.Error(), "not found") {
		t.Fatalf("missing message = %v", err)
	}
	if data, size, truncated, err := server.GetRawEmailContentLimit(id, 7); err != nil || string(data) != "Subject" || size <= 7 || !truncated {
		t.Fatalf("bounded source read = %q size=%d truncated=%t error=%v", data, size, truncated, err)
	}
	if err := os.Remove(path); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(path, 0700); err != nil {
		t.Fatal(err)
	}
	if data, _, _, err := server.GetRawEmailContentLimit(id, 7); data != nil || err == nil || !strings.Contains(err.Error(), "failed to read email file") {
		t.Fatalf("message directory read = %q, %v", data, err)
	}
}

func TestRemoteAttachmentOpenKeepsLocalSpoolErrorsVisible(t *testing.T) {
	const id = "attachment-source"
	remote := newMemoryAttachmentStore()
	server, err := NewMailServerWithOptions(1025, "localhost", t.TempDir(), ServerOptions{AttachmentStore: remote})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = server.Close() })
	if err := server.storeIncomingEmail(id, strings.NewReader(migrationTestMIME), nil); err != nil {
		t.Fatal(err)
	}
	mail, err := server.GetEmail(id)
	if err != nil || len(mail.Attachments) != 1 {
		t.Fatalf("stored message attachments: %+v, %v", mail, err)
	}
	name := mail.Attachments[0].GeneratedFileName
	attachmentDir := filepath.Join(server.mailDir, id)
	writeMigrationTestFile(t, attachmentDir, "occupied attachment directory")
	if reader, err := server.OpenEmailAttachment(id, name); reader != nil || err == nil || !strings.Contains(err.Error(), "open attachment") {
		t.Fatalf("attachment read through blocked local path = %+v, %v", reader, err)
	}
	if err := os.Remove(attachmentDir); err != nil {
		t.Fatal(err)
	}
	reader, err := server.OpenEmailAttachment(id, name)
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = reader.Body.Close() }()
	if bytes, err := io.ReadAll(reader.Body); err != nil || string(bytes) != "hello" {
		t.Fatalf("remote attachment after local repair = %q, %v", bytes, err)
	}
}
