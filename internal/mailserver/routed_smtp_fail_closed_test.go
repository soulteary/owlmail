package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/emersion/go-smtp"
)

func TestRoutedDataRejectsLostRecipientSnapshot(t *testing.T) {
	options, _ := routedOptions(t)
	server := newRoutedTestServer(t, t.TempDir(), options)
	session := routedTestSession(t, server, "alice@example.com")
	delete(session.rcptRoutes, "alice@example.com")

	requireTemporaryRoutedFailure(t, server.storeRoutedIncoming(strings.NewReader(routedMessage), session))
	assertEmptyRoutedDataStage(t, server)
	if emails := server.GetAllEmail(); len(emails) != 0 {
		t.Fatalf("missing route snapshot published %d emails", len(emails))
	}
}

func TestRoutedDataDoesNotReplaceAnObstructedStagingRoot(t *testing.T) {
	options, _ := routedOptions(t)
	server := newRoutedTestServer(t, t.TempDir(), options)
	session := routedTestSession(t, server, "alice@example.com")
	root := filepath.Join(server.mailDir, ingressDirectory)
	if err := os.WriteFile(root, []byte("existing operator artifact"), 0600); err != nil {
		t.Fatal(err)
	}

	requireTemporaryRoutedFailure(t, server.storeRoutedIncoming(strings.NewReader(routedMessage), session))
	contents, err := os.ReadFile(root)
	if err != nil || string(contents) != "existing operator artifact" {
		t.Fatalf("staging obstruction changed: %q, %v", contents, err)
	}
	if len(server.GetAllEmail()) != 0 {
		t.Fatal("could not stage mail but published it in memory")
	}
}

func requireTemporaryRoutedFailure(t *testing.T, err error) {
	t.Helper()
	var reply *smtp.SMTPError
	if !errors.As(err, &reply) || reply.Code != 451 {
		t.Fatalf("DATA = %v, want SMTP 451", err)
	}
}

func assertEmptyRoutedDataStage(t *testing.T, server *MailServer) {
	t.Helper()
	entries, err := os.ReadDir(filepath.Join(server.mailDir, ingressDirectory))
	if err != nil || len(entries) != 0 {
		t.Fatalf("temporary rejection left staging: %v, %v", entries, err)
	}
}
