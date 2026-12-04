package mailserver

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"
	"github.com/soulteary/owlmail/internal/types"
)

func TestMarkReadRollsBackWhenMetadataPublicationFails(t *testing.T) {
	server := storageAccountingServer(t)
	const id = "unread-on-failure"
	if err := server.storeIncomingEmail(id, strings.NewReader("Subject: unread\r\n\r\nmessage"), nil); err != nil {
		t.Fatal(err)
	}
	path := server.metadataPath(id)
	original := path + ".original"
	if err := os.Rename(path, original); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(path, 0700); err != nil {
		t.Fatal(err)
	}
	if err := server.ReadEmail(id); err == nil || !strings.Contains(err.Error(), "persist read state") {
		t.Fatalf("mark read with occupied metadata = %v", err)
	}
	if mail, err := server.GetEmail(id); err != nil || mail.Read {
		t.Fatalf("failed mark read changed runtime state: %+v, %v", mail, err)
	}
	if err := os.Remove(path); err != nil {
		t.Fatal(err)
	}
	if err := os.Rename(original, path); err != nil {
		t.Fatal(err)
	}
	if err := server.ReadEmail(id); err != nil {
		t.Fatal(err)
	}
	if metadata, err := server.loadEmailMetadata(id); err != nil || !metadata.Read {
		t.Fatalf("successful retry did not persist read state: %+v, %v", metadata, err)
	}
}

func TestStandaloneMailboxReloadRefusesOwnedMessageMetadata(t *testing.T) {
	server := storageAccountingServer(t)
	const id = "owned-message"
	raw := filepath.Join(server.mailDir, id+".eml")
	writeMigrationTestFile(t, raw, "Subject: private mailbox\r\n\r\nowned message")
	owner := &MailServer{mailDir: server.mailDir, requireOwnership: true}
	email := &Email{
		ID: id,
		Ownership: &types.Ownership{
			MailboxID: uuid.NewString(), TransactionID: uuid.NewString(), IngestAccountID: "fixture-owner",
			MatchedRecipients: []string{"owner@example.test"}, RouteRevisions: []int64{1},
		},
	}
	if err := owner.persistEmailMetadataAt(email, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	err := server.LoadMailsFromDirectory()
	if err == nil || !strings.Contains(err.Error(), "cannot be loaded in standalone mode") {
		t.Fatalf("standalone reload = %v", err)
	}
	if emails := server.GetAllEmail(); len(emails) != 0 {
		t.Fatalf("standalone runtime exposed %d owned messages", len(emails))
	}
	if _, err := os.Stat(raw); err != nil {
		t.Fatalf("standalone reload changed the owned message: %v", err)
	}
}
