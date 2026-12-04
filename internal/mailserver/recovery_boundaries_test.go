package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func writeRecoveryFixture(t *testing.T, path, contents string) {
	t.Helper()
	if err := os.WriteFile(path, []byte(contents), 0600); err != nil {
		t.Fatal(err)
	}
}

func TestStorageRecoveryContinuesPastUnreadableFence(t *testing.T) {
	dir := t.TempDir()
	ms := &MailServer{mailDir: dir}
	if err := os.Mkdir(rollbackFencePath(dir, "first"), 0700); err != nil {
		t.Fatal(err)
	}
	writeRecoveryFixture(t, rollbackFencePath(dir, "interrupted"), activeFenceState+"\n")
	writeRecoveryFixture(t, filepath.Join(dir, "interrupted.eml"), "unaccepted fixture")
	writeRecoveryFixture(t, rollbackFencePath(dir, "accepted"), acceptedFenceState+"\n")
	writeRecoveryFixture(t, filepath.Join(dir, "accepted.eml"), "accepted fixture")
	err := ms.recoverStorageArtifacts()
	if err == nil || !strings.Contains(err.Error(), "read rollback fence for first") {
		t.Fatalf("recovery returned %v", err)
	}
	if _, err := os.Stat(filepath.Join(dir, "interrupted.eml")); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("interrupted email survived recovery: %v", err)
	}
	if state, err := readRollbackFenceState(rollbackFencePath(dir, "interrupted")); err != nil || state != rollbackFenceState {
		t.Fatalf("rollback marker = %q, %v", state, err)
	}
	if state, err := readRollbackFenceState(rollbackFencePath(dir, "accepted")); err != nil || state != acceptedFenceState {
		t.Fatalf("accepted marker = %q, %v", state, err)
	}
	if data, err := os.ReadFile(filepath.Join(dir, "accepted.eml")); err != nil || string(data) != "accepted fixture" {
		t.Fatalf("accepted EML = %q, %v", data, err)
	}
}

func TestQuarantineRestoresAttachmentsWhenSourceCannotMove(t *testing.T) {
	dir := t.TempDir()
	ms := &MailServer{mailDir: dir}
	const id = "fixture"
	attachments := filepath.Join(dir, id)
	if err := os.Mkdir(attachments, 0700); err != nil {
		t.Fatal(err)
	}
	file := filepath.Join(attachments, "attachment.txt")
	writeRecoveryFixture(t, file, "attachment data")
	if err := ms.quarantineEmail(id, filepath.Join(dir, id+".eml"), "corrupt"); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("quarantine returned %v", err)
	}
	if data, err := os.ReadFile(file); err != nil || string(data) != "attachment data" {
		t.Fatalf("attachment after failure = %q, %v", data, err)
	}
	entries, err := os.ReadDir(filepath.Join(dir, quarantineDirName))
	if err != nil || len(entries) != 0 {
		t.Fatalf("partially written quarantine entries = %v, %v", entries, err)
	}
}
