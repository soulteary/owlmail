package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestRoutedRecoveryDiscardsAbandonedStageWithoutJournal(t *testing.T) {
	server, stage, journal := routedJournalFixture(t)
	writeMigrationTestFile(t, filepath.Join(stage, "source.eml"), "unfinished upload")
	installed := filepath.Join(server.mailDir, journal.IDs[0]+".eml")
	writeMigrationTestFile(t, installed, "independent mailbox message")
	if err := server.recoverRoutedIngress(); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(stage); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("abandoned transaction stage remains: %v", err)
	}
	if data, err := os.ReadFile(installed); err != nil || string(data) != "independent mailbox message" {
		t.Fatalf("unrelated message was changed: %q, %v", data, err)
	}
}

func TestRoutedRecoveryRejectsCrossTransactionCommitMarker(t *testing.T) {
	server, stage, journal := routedJournalFixture(t)
	if err := writeIngressJournal(stage, journal); err != nil {
		t.Fatal(err)
	}
	writeMigrationTestFile(t, filepath.Join(stage, ingressCommit), journal.IDs[0]+"\n")
	installed := filepath.Join(server.mailDir, journal.IDs[0]+".eml")
	writeMigrationTestFile(t, installed, "retained for investigation")
	if err := server.recoverRoutedIngress(); err == nil || !strings.Contains(err.Error(), "invalid routed commit marker identity") {
		t.Fatalf("recovery using mismatched marker = %v", err)
	}
	if _, err := os.Stat(filepath.Join(stage, ingressJournal)); err != nil {
		t.Fatalf("recovery removed journal for mismatched marker: %v", err)
	}
	if data, err := os.ReadFile(installed); err != nil || string(data) != "retained for investigation" {
		t.Fatalf("recovery changed a potentially committed message: %q, %v", data, err)
	}
}

func TestRoutedRecoveryDoesNotDiscardObstructedStageRoot(t *testing.T) {
	server := &MailServer{mailDir: t.TempDir(), requireOwnership: true}
	root := filepath.Join(server.mailDir, ingressDirectory)
	writeMigrationTestFile(t, root, "existing operator file")
	if err := server.recoverRoutedIngress(); err == nil {
		t.Fatal("recovery treated an occupied stage root as a directory")
	}
	if data, err := os.ReadFile(root); err != nil || string(data) != "existing operator file" {
		t.Fatalf("recovery changed obstructing root = %q, %v", data, err)
	}
}
