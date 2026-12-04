package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/emersion/go-smtp"
)

func TestRoutedSubmissionRejectsCorruptQuotaEvidenceBeforePreparingCopies(t *testing.T) {
	options, _ := routedOptions(t)
	server := newRoutedTestServer(t, t.TempDir(), options)
	session := routedTestSession(t, server, "alice@example.com")
	if err := server.storeRoutedIncoming(strings.NewReader(routedMessage), session); err != nil {
		t.Fatal(err)
	}
	existing := server.GetAllEmail()
	if len(existing) != 1 {
		t.Fatalf("seeded %d messages, want one", len(existing))
	}
	metadata := server.metadataPath(existing[0].ID)
	if err := os.Rename(metadata, metadata+".backup"); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(metadata, 0700); err != nil {
		t.Fatal(err)
	}

	server.beforeStoreCommit = func(*Email) error {
		t.Error("corrupt durable usage allowed a new copy to be prepared")
		return nil
	}
	err := server.storeRoutedIncoming(strings.NewReader(routedMessage), session)
	var smtpErr *smtp.SMTPError
	if !errors.As(err, &smtpErr) || smtpErr.Code != 451 {
		t.Fatalf("DATA = %v, want temporary rejection", err)
	}
	if got := server.GetAllEmail(); len(got) != 1 || got[0].ID != existing[0].ID {
		t.Fatalf("rejected submission changed existing mail: %+v", got)
	}
	entries, err := os.ReadDir(filepath.Join(server.mailDir, ingressDirectory))
	if err != nil || len(entries) != 0 {
		t.Fatalf("rejected submission left transaction files: %v, %v", entries, err)
	}
}

func TestRoutedQuotaUsageRejectsMissingMetadata(t *testing.T) {
	root := t.TempDir()
	writeMigrationTestFile(t, filepath.Join(root, "message.eml"), "Subject: pending\r\n\r\nbody")
	got, err := routedDiskUsage(root, "message")
	if got != 0 || !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("routed usage = %d, %v; want missing durable metadata", got, err)
	}
}
