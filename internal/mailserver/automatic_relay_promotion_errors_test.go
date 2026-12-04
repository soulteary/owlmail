package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"testing"

	"github.com/soulteary/owlmail/internal/relay"
)

func TestAutomaticRelayPreservesPreparedIntentWhenAcceptanceFenceIsUnreadable(t *testing.T) {
	server := automaticTestServer(t, t.TempDir(), true)
	const id = "waiting-for-fence"
	automaticStore(t, server, id)
	manager := server.automaticRelay.Load()
	intent, err := manager.read(id)
	if err != nil {
		t.Fatal(err)
	}
	fence := rollbackFencePath(server.mailDir, id)
	if err := os.Rename(fence, fence+".backup"); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(fence, 0700); err != nil {
		t.Fatal(err)
	}

	if err := manager.promote(intent); err == nil {
		t.Fatal("accepted an unreadable mail transaction fence")
	}
	if got, err := manager.read(id); err != nil || got.State != automaticRelayPrepared {
		t.Fatalf("failed decision changed prepared intent: %+v, %v", got, err)
	}
	if _, exists := server.RelayService().Get(relay.RequestID("auto", id)); exists {
		t.Fatal("created an outbound job without a readable acceptance decision")
	}
}

func TestAutomaticRelayAbortsIntentWhenSourceIsGone(t *testing.T) {
	server := automaticTestServer(t, t.TempDir(), true)
	const id = "missing-relay-source"
	automaticStore(t, server, id)
	manager := server.automaticRelay.Load()
	intent, err := manager.read(id)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.Remove(filepath.Join(server.mailDir, id+".eml")); err != nil {
		t.Fatal(err)
	}

	if err := manager.promote(intent); err != nil {
		t.Fatal(err)
	}
	if count := manager.pendingCount.Load(); count != 0 {
		t.Fatalf("missing source left %d pending intents", count)
	}
	if _, exists := server.RelayService().Get(relay.RequestID("auto", id)); exists {
		t.Fatal("created an outbound job for a missing source")
	}
	if _, err := manager.read(id); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("discarded intent = %v, want file removed", err)
	}
}
