package mailserver

import (
	"bytes"
	"errors"
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/emersion/go-smtp"
	"github.com/google/uuid"
)

type failingMessageReader struct{ err error }

func (r failingMessageReader) Read([]byte) (int, error) { return 0, r.err }

func TestMessagePersistenceKeepsOriginalOnDuplicateAndDropsPartialInput(t *testing.T) {
	dir := t.TempDir()
	server, err := NewMailServer(1025, "localhost", dir)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = server.Close() })
	interrupted := errors.New("input interrupted")
	partial := io.MultiReader(strings.NewReader("Subject: partial\r\n"), failingMessageReader{interrupted})
	if err := server.storeIncomingEmail("partial", partial, nil); !errors.Is(err, interrupted) {
		t.Fatalf("interrupted message returned %v", err)
	}
	assertNoCommittedOrTemporaryArtifacts(t, dir)
	if err := server.storeIncomingEmail("broken", strings.NewReader("malformed header\r\n\r\n"), nil); err == nil {
		t.Fatal("malformed message was accepted")
	}
	assertNoCommittedOrTemporaryArtifacts(t, dir)
	original := validMessage("original")
	if err := server.storeIncomingEmail("duplicate", bytes.NewReader(original), nil); err != nil {
		t.Fatal(err)
	}
	err = server.storeIncomingEmail("duplicate", bytes.NewReader(validMessage("replacement")), nil)
	if err == nil || !strings.Contains(err.Error(), "email already exists") {
		t.Fatalf("duplicate write returned %v", err)
	}
	committed, err := os.ReadFile(filepath.Join(dir, "duplicate.eml"))
	if err != nil || !bytes.Equal(committed, original) {
		t.Fatalf("duplicate changed original message: %q, %v", committed, err)
	}
}

func TestAcceptedHandoffFenceDoesNotOverwriteRejectedDelivery(t *testing.T) {
	dir := t.TempDir()
	server := &MailServer{mailDir: dir}
	if err := server.createAcceptedHandoffFence("accepted"); err != nil {
		t.Fatal(err)
	}
	if err := server.createAcceptedHandoffFence("accepted"); err != nil {
		t.Fatalf("repeated acceptance returned %v", err)
	}
	if err := server.createRollbackFence("rejected"); err != nil {
		t.Fatal(err)
	}
	if err := server.createAcceptedHandoffFence("rejected"); !errors.Is(err, os.ErrExist) {
		t.Fatalf("accepting an owned rollback fence returned %v", err)
	}
	state, err := readRollbackFenceState(rollbackFencePath(dir, "rejected"))
	if err != nil || state != activeFenceState {
		t.Fatalf("rejection fence changed: %q, %v", state, err)
	}
}

func TestRoutedDataRejectsIncompleteAndOversizeInputBeforePublishing(t *testing.T) {
	options, _ := routedOptions(t)
	dir := t.TempDir()
	server := newRoutedTestServer(t, dir, options)
	session := routedTestSession(t, server, "alice@example.com")
	interrupted := errors.New("DATA read interrupted")
	part := io.MultiReader(strings.NewReader("Subject: partial\r\n"), failingMessageReader{interrupted})
	assertRoutedError(t, server.storeRoutedIncoming(part, session), 451)
	server.maxMessageBytes = 20
	assertRoutedError(t, server.storeRoutedIncoming(strings.NewReader(routedMessage), session), 552)
	server.maxMessageBytes = 1024 * 1024
	delete(session.rcptRoutes, "alice@example.com")
	assertRoutedError(t, server.storeRoutedIncoming(strings.NewReader(routedMessage), session), 451)
	if emails := server.GetAllEmail(); len(emails) != 0 {
		t.Fatalf("invalid input published %d emails", len(emails))
	}
	entries, err := os.ReadDir(filepath.Join(dir, ingressDirectory))
	if err != nil || len(entries) != 0 {
		t.Fatalf("invalid input left transaction staging: %v, %v", entries, err)
	}
}

func assertRoutedError(t *testing.T, err error, code int) {
	t.Helper()
	var smtpErr *smtp.SMTPError
	if !errors.As(err, &smtpErr) || smtpErr.Code != code {
		t.Fatalf("routed DATA returned %v, want SMTP %d", err, code)
	}
}

func TestRoutedRecoveryDiscardsIncompleteStageAndRetainsAmbiguousCommit(t *testing.T) {
	root := filepath.Join(t.TempDir(), ingressDirectory)
	abandoned := filepath.Join(root, uuid.NewString())
	if err := os.MkdirAll(abandoned, 0700); err != nil {
		t.Fatal(err)
	}
	server := &MailServer{mailDir: filepath.Dir(root), requireOwnership: true}
	if err := server.recoverRoutedIngress(); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(abandoned); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("incomplete transaction was retained: %v", err)
	}
	for _, tc := range []struct{ name, journal, marker, want string }{
		{"malformed journal", "{", "marker", "unexpected end"},
		{"mismatched marker", "valid", "other transaction", "invalid routed commit marker identity"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			id := uuid.NewString()
			stage := filepath.Join(root, id)
			if err := os.Mkdir(stage, 0700); err != nil {
				t.Fatal(err)
			}
			t.Cleanup(func() { _ = os.RemoveAll(stage) })
			journal := tc.journal
			if journal == "valid" {
				journal = `{"version":1,"transactionId":"` + id + `","ids":["` + uuid.NewString() + `"]}`
			}
			writeMigrationTestFile(t, filepath.Join(stage, ingressJournal), journal)
			writeMigrationTestFile(t, filepath.Join(stage, ingressCommit), tc.marker)
			err := server.recoverRoutedIngress()
			if err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("recovery returned %v, want %q", err, tc.want)
			}
			if _, err := os.Stat(filepath.Join(stage, ingressJournal)); err != nil {
				t.Fatalf("ambiguous recovery removed its journal: %v", err)
			}
		})
	}
}
