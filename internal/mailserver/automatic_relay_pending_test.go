package mailserver

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/outgoing"
	"github.com/soulteary/owlmail/internal/relay"
)

func TestAutomaticRelayPrepareKeepsExistingDeliveryDecision(t *testing.T) {
	server := automaticTestServer(t, t.TempDir(), true)
	cfg := server.GetOutgoingConfig()
	cfg.AutoRelayAddr = "override@example.test"
	if err := server.SetOutgoingConfig(cfg); err != nil {
		t.Fatal(err)
	}
	manager := server.automaticRelay.Load()
	message := &Email{ID: "mail", Envelope: &Envelope{From: "sender@example.test", To: []string{"envelope@example.test"}, SMTPTransaction: true}}
	if prepared, err := manager.prepare(message); err != nil || !prepared {
		t.Fatalf("prepare: %v, %v", prepared, err)
	}
	intent := assertPendingRelayDecision(t, manager, message, cfg.AutoRelayAddr)

	intent.State = automaticRelaySubmitted
	intent.JobID = relay.RequestID("auto", message.ID)
	if err := manager.persist(intent); err != nil {
		t.Fatal(err)
	}
	if repeated, err := manager.prepare(message); repeated || err != nil {
		t.Fatalf("submitted delivery was restaged: %v, %v", repeated, err)
	}
	if err := manager.Close(); err != nil {
		t.Fatal(err)
	}
	if prepared, err := manager.prepare(&Email{ID: "later", Envelope: message.Envelope}); prepared || err == nil || !strings.Contains(err.Error(), "closed") {
		t.Fatalf("closed manager accepted delivery: %v, %v", prepared, err)
	}
}

func assertPendingRelayDecision(t *testing.T, manager *automaticRelayManager, message *Email, recipient string) automaticRelayIntent {
	t.Helper()
	intent, err := manager.read(message.ID)
	if err != nil || intent.Envelope == nil || !intent.Envelope.SMTPTransaction {
		t.Fatalf("prepared SMTP state = %+v, %v", intent, err)
	}
	if !slices.Equal(intent.Recipients, []string{recipient}) || intent.RelayTo != recipient {
		t.Fatalf("prepared recipients = %+v", intent)
	}
	if repeated, err := manager.prepare(message); repeated || err == nil || !strings.Contains(err.Error(), "already pending") {
		t.Fatalf("duplicate staged delivery: %v, %v", repeated, err)
	}
	return intent
}

func TestAutomaticRelayIntentRejectsIncompleteAndMismatchedAcknowledgements(t *testing.T) {
	manager := &automaticRelayManager{directory: t.TempDir()}
	for _, tc := range []struct {
		name, want string
		change     func(*automaticRelayIntent)
	}{
		{"missing envelope", "invalid automatic relay intent", func(intent *automaticRelayIntent) { intent.Envelope = nil }},
		{"wrong delivery job", "invalid automatic relay acknowledgement", func(intent *automaticRelayIntent) {
			intent.State = automaticRelaySubmitted
			intent.JobID = relay.RequestID("auto", "other-source")
		}},
		{"blank recipient", "empty automatic relay recipient", func(intent *automaticRelayIntent) { intent.Recipients = []string{" "} }},
	} {
		t.Run(tc.name, func(t *testing.T) {
			intent := automaticRelayIntent{
				Version: 1, EmailID: "mail", State: automaticRelayPrepared, CreatedAt: time.Now(),
				Envelope: &Envelope{From: "sender@example.test"}, Recipients: []string{"to@example.test"},
			}
			tc.change(&intent)
			data, err := json.Marshal(intent)
			if err != nil {
				t.Fatal(err)
			}
			if err := os.WriteFile(filepath.Join(manager.directory, "mail.json"), data, 0600); err != nil {
				t.Fatal(err)
			}
			if _, err := manager.read("mail"); err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("read intent returned %v, want %q", err, tc.want)
			}
		})
	}
}

func TestAutomaticRelayRejectsIntentWhenFinalDirectorySyncFails(t *testing.T) {
	server := automaticTestServer(t, t.TempDir(), true)
	manager := server.automaticRelay.Load()
	unavailable := errors.New("intent directory sync failed")
	manager.syncDirectory = func(path string) error {
		if path == manager.directory {
			return unavailable
		}
		return nil
	}
	message := &Email{ID: "sync-failed", Envelope: &Envelope{To: []string{"to@example.test"}}}
	if prepared, err := manager.prepare(message); prepared || !errors.Is(err, unavailable) {
		t.Fatalf("prepare returned %v, %v", prepared, err)
	}
	if manager.pendingCount.Load() != 0 || !manager.unhealthy.Load() {
		t.Fatal("failed sync left an admitted intent or appeared healthy")
	}
	if _, err := os.Stat(filepath.Join(manager.directory, message.ID+".json")); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("failed intent survived: %v", err)
	}
	if err := server.SetOutgoingConfig(&outgoing.OutgoingConfig{}); err != nil {
		t.Fatal(err)
	}
	if prepared, err := manager.prepare(message); prepared || err != nil {
		t.Fatalf("disabled relay prepared work: %v, %v", prepared, err)
	}
}
