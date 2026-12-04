package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestWebhookAcceptanceFenceIsIdempotentOnlyForAcceptedState(t *testing.T) {
	server := storageAccountingServer(t)
	const accepted = "accepted-mail"
	if err := server.createAcceptedHandoffFence(accepted); err != nil {
		t.Fatal(err)
	}
	if err := server.createAcceptedHandoffFence(accepted); err != nil {
		t.Fatalf("repeat accepted handoff: %v", err)
	}
	if got, err := readRollbackFenceState(rollbackFencePath(server.mailDir, accepted)); err != nil || got != acceptedFenceState {
		t.Fatalf("accepted handoff state = %q, %v", got, err)
	}
	const active = "uncommitted-mail"
	if err := server.createRollbackFence(active); err != nil {
		t.Fatal(err)
	}
	if err := server.createAcceptedHandoffFence(active); !errors.Is(err, os.ErrExist) {
		t.Fatalf("accepting conflicting handoff = %v, want existing fence", err)
	}
	if got, err := readRollbackFenceState(rollbackFencePath(server.mailDir, active)); err != nil || got != activeFenceState {
		t.Fatalf("conflicting handoff changed fence: %q, %v", got, err)
	}
}

func TestWebhookFenceStateWriteCleansStagingOnRenameFailure(t *testing.T) {
	server := storageAccountingServer(t)
	const id = "occupied-fence"
	path := rollbackFencePath(server.mailDir, id)
	if err := os.Mkdir(path, 0700); err != nil {
		t.Fatal(err)
	}
	writeMigrationTestFile(t, filepath.Join(path, "original"), "existing entry")

	if err := server.writeRollbackFenceState(id, acceptedFenceState); err == nil {
		t.Fatal("replaced an existing directory")
	}
	entries, err := os.ReadDir(server.mailDir)
	if err != nil {
		t.Fatal(err)
	}
	for _, entry := range entries {
		if strings.HasPrefix(entry.Name(), storageTempPrefix+"fence-") {
			t.Fatalf("fence rename failure left %s", entry.Name())
		}
	}
	if data, err := os.ReadFile(filepath.Join(path, "original")); err != nil || string(data) != "existing entry" {
		t.Fatalf("conflicting write altered existing entry: %q, %v", data, err)
	}
}
