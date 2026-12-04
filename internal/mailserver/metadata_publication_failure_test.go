package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestMetadataPublicationFailsWithoutReplacingExistingPath(t *testing.T) {
	server := storageAccountingServer(t)
	const id = "pending-metadata"
	path := server.metadataPath(id)
	if err := os.MkdirAll(path, 0700); err != nil {
		t.Fatal(err)
	}
	member := filepath.Join(path, "keep")
	writeMigrationTestFile(t, member, "previous artifact")
	mail := &Email{ID: id, Subject: "metadata"}
	received := time.Unix(1800000000, 78).UTC()
	if err := server.persistEmailMetadataAt(mail, received); err == nil {
		t.Fatal("metadata publication succeeded over a directory")
	}
	entries, err := filepath.Glob(filepath.Join(filepath.Dir(path), ".state-*.tmp"))
	if err != nil || len(entries) != 0 {
		t.Fatalf("failed publication left %v, %v", entries, err)
	}
	if body, err := os.ReadFile(member); err != nil || string(body) != "previous artifact" {
		t.Fatalf("existing artifact changed: %q, %v", body, err)
	}
	if err := os.RemoveAll(path); err != nil {
		t.Fatal(err)
	}
	if err := server.persistEmailMetadataAt(mail, received); err != nil {
		t.Fatalf("publication retry: %v", err)
	}
	meta, err := server.loadEmailMetadata(id)
	if err != nil || !meta.Sequence.Equal(received) || meta.ID != id {
		t.Fatalf("restored metadata = %+v, %v", meta, err)
	}
}

func TestMetadataPublicationRejectsUnavailableParentAndAcceptsNil(t *testing.T) {
	parent := t.TempDir()
	blocked := filepath.Join(parent, "spool")
	writeMigrationTestFile(t, blocked, "not a spool directory")
	server := &MailServer{mailDir: blocked}
	if err := server.persistEmailMetadataAt(nil, time.Time{}); err != nil {
		t.Fatalf("nil metadata must not touch storage: %v", err)
	}
	if err := server.persistEmailMetadataAt(&Email{ID: "fixture"}, time.Now()); err == nil || errors.Is(err, os.ErrNotExist) {
		t.Fatalf("blocked parent metadata returned %v", err)
	}
	if body, err := os.ReadFile(blocked); err != nil || string(body) != "not a spool directory" {
		t.Fatalf("blocked spool changed: %q, %v", body, err)
	}
}
