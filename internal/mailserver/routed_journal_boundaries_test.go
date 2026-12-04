package mailserver

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/google/uuid"
)

func TestRoutedRecoveryLeavesOwnedFilesUntouchedWhenJournalIsInvalid(t *testing.T) {
	for _, tc := range []struct {
		name, want string
		configure  func(*testing.T, string, *routedJournal)
	}{
		{"wrong version", "invalid routed journal identity", func(_ *testing.T, _ string, j *routedJournal) { j.Version = 9 }},
		{"duplicate IDs", "invalid routed journal email ID", func(_ *testing.T, _ string, j *routedJournal) { j.IDs = append(j.IDs, j.IDs[0]) }},
		{"mismatched directory", "invalid routed journal identity", func(_ *testing.T, _ string, j *routedJournal) { j.TransactionID = uuid.NewString() }},
		{"nonfile marker", "invalid routed commit marker", func(t *testing.T, stage string, _ *routedJournal) {
			t.Helper()
			if err := os.Mkdir(filepath.Join(stage, ingressCommit), 0700); err != nil {
				t.Fatal(err)
			}
		}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			server, stage, journal := routedJournalFixture(t)
			rawPath := filepath.Join(server.mailDir, journal.IDs[0]+".eml")
			writeMigrationTestFile(t, rawPath, "committed fixture body")
			tc.configure(t, stage, &journal)
			if err := writeIngressJournal(stage, journal); err != nil {
				t.Fatal(err)
			}
			err := server.recoverRoutedIngress()
			if err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("recovery = %v, want %q", err, tc.want)
			}
			if data, err := os.ReadFile(rawPath); err != nil || string(data) != "committed fixture body" {
				t.Fatalf("recovery changed installed data: %q, %v", data, err)
			}
			if _, err := os.Stat(filepath.Join(stage, ingressJournal)); err != nil {
				t.Fatalf("recovery erased the journal: %v", err)
			}
		})
	}
}

func TestRoutedRecoveryRefusesToRollBackCommittedCopy(t *testing.T) {
	server, stage, journal := routedJournalFixture(t)
	if err := writeIngressJournal(stage, journal); err != nil {
		t.Fatal(err)
	}
	writeMigrationTestFile(t, filepath.Join(stage, ingressCommit), journal.TransactionID+"\n")
	rawPath := filepath.Join(server.mailDir, journal.IDs[0]+".eml")
	writeMigrationTestFile(t, rawPath, "committed fixture body")
	if err := server.rollbackRoutedJournal(stage); err == nil || !strings.Contains(err.Error(), "cannot roll back a committed") {
		t.Fatalf("rollback committed message = %v", err)
	}
	if err := server.recoverRoutedIngress(); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(stage); !os.IsNotExist(err) {
		t.Fatalf("completed journal was not cleaned: %v", err)
	}
	if data, err := os.ReadFile(rawPath); err != nil || string(data) != "committed fixture body" {
		t.Fatalf("cleanup changed committed mail: %q, %v", data, err)
	}
}

func routedJournalFixture(t *testing.T) (*MailServer, string, routedJournal) {
	t.Helper()
	root := t.TempDir()
	transaction := uuid.NewString()
	stage := filepath.Join(root, ingressDirectory, transaction)
	if err := os.MkdirAll(stage, 0700); err != nil {
		t.Fatal(err)
	}
	return &MailServer{mailDir: root, requireOwnership: true}, stage, routedJournal{
		Version: 1, TransactionID: transaction, IDs: []string{uuid.NewString()},
	}
}
