package mailserver

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/relay"
)

func TestAutomaticRelayRecoveryChecksIntentAndAcknowledgmentIdentity(t *testing.T) {
	for _, tc := range []struct {
		name, want string
		modify     func(*automaticRelayIntent)
	}{
		{"unexpected version", "invalid automatic relay intent", func(intent *automaticRelayIntent) { intent.Version = 2 }},
		{"different email", "invalid automatic relay intent", func(intent *automaticRelayIntent) { intent.EmailID = "different" }},
		{"empty recipient", "empty automatic relay recipient", func(intent *automaticRelayIntent) { intent.Recipients = []string{" "} }},
		{"different job acknowledgment", "invalid automatic relay acknowledgement", func(intent *automaticRelayIntent) {
			intent.State, intent.JobID = automaticRelaySubmitted, relay.RequestID("auto", "other")
		}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			server, path := intentStoreFixture(t)
			intent := automaticRelayIntent{
				Version: 1, EmailID: "fixture", State: automaticRelayPrepared, CreatedAt: time.Now(),
				Recipients: []string{"recipient@example.test"}, Envelope: &Envelope{From: "sender@example.test"},
			}
			tc.modify(&intent)
			raw, err := json.Marshal(intent)
			if err != nil {
				t.Fatal(err)
			}
			file := filepath.Join(path, "fixture.json")
			if err := os.WriteFile(file, raw, 0600); err != nil {
				t.Fatal(err)
			}
			manager, err := newAutomaticRelayManager(server)
			if manager != nil || err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("recover = %v, %v, want %q", manager, err, tc.want)
			}
			if saved, err := os.ReadFile(file); err != nil || string(saved) != string(raw) {
				t.Fatalf("invalid record was changed: %v", err)
			}
		})
	}
}

func TestAutomaticRelayRecoveryIgnoresOnlyItsTemporaryRecordFiles(t *testing.T) {
	server, path := intentStoreFixture(t)
	if err := os.WriteFile(filepath.Join(path, ".intent-test.tmp"), []byte("{"), 0600); err != nil {
		t.Fatal(err)
	}
	manager, err := newAutomaticRelayManager(server)
	if err != nil || manager == nil || len(manager.pending) != 0 {
		t.Fatalf("temporary handoff was recovered: %v, %v", manager, err)
	}
	if err := os.WriteFile(filepath.Join(path, "unexpected.txt"), []byte("fixture"), 0600); err != nil {
		t.Fatal(err)
	}
	manager, err = newAutomaticRelayManager(server)
	if manager != nil || err == nil || !strings.Contains(err.Error(), "unexpected automatic relay intent") {
		t.Fatalf("unexpected spool content was accepted: %v, %v", manager, err)
	}
}

func intentStoreFixture(t *testing.T) (*MailServer, string) {
	t.Helper()
	directory := t.TempDir()
	path := filepath.Join(directory, metadataDirectoryName, relayIntentMetadataDirectoryName)
	if err := os.MkdirAll(path, 0700); err != nil {
		t.Fatal(err)
	}
	return &MailServer{mailDir: directory}, path
}
