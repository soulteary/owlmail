package mailserver

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestMailMetadataRejectsInconsistentOwnershipAndReceipts(t *testing.T) {
	now := time.Now().UTC()
	zero := time.Time{}
	for _, test := range []struct {
		name, want string
		edit       func(*emailMetadata)
	}{
		{"wrong message", "invalid metadata", func(m *emailMetadata) { m.ID = "another" }},
		{"owner missing", "missing ownership metadata", func(m *emailMetadata) { m.Version = ownershipMetadataVersion }},
		{"owner on old schema", "ownership requires metadata v4", func(m *emailMetadata) { m.Ownership = sampleOwnership() }},
		{"receipt lacks recipients", "invalid relay receipt metadata", func(m *emailMetadata) { m.RelayedAt = &now }},
		{"receipt timestamp is zero", "invalid relay receipt metadata", func(m *emailMetadata) {
			m.RelayedAt, m.RelayedTo = &zero, []string{"recipient@example.com"}
		}},
		{"recipient lacks receipt", "relay recipients without acceptance time", func(m *emailMetadata) { m.RelayedTo = []string{"recipient@example.com"} }},
		{"unknown attachment storage", "invalid attachment storage", func(m *emailMetadata) {
			m.Attachments = []attachmentMetadata{{GeneratedFileName: "attachment.txt", Storage: "unset-store"}}
		}},
	} {
		t.Run(test.name, func(t *testing.T) {
			server := &MailServer{mailDir: t.TempDir()}
			metadata := emailMetadata{ID: "message", Version: currentMetadataVersion, Sequence: now}
			test.edit(&metadata)
			writeMailMetadataFixture(t, server, "message", metadata)
			got, err := server.loadEmailMetadata("message")
			if got.ID != "" || err == nil || !strings.Contains(err.Error(), test.want) {
				t.Fatalf("metadata = %+v, %v; want %q", got, err, test.want)
			}
		})
	}
}

func writeMailMetadataFixture(t *testing.T, server *MailServer, id string, metadata emailMetadata) {
	t.Helper()
	body, err := json.Marshal(metadata)
	if err != nil {
		t.Fatal(err)
	}
	path := server.metadataPath(id)
	if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, body, 0600); err != nil {
		t.Fatal(err)
	}
}
