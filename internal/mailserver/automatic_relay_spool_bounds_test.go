package mailserver

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/soulteary/owlmail/internal/relay"
)

func TestAutomaticRelayStartupRefusesInvalidSpoolArtifacts(t *testing.T) {
	for _, tc := range []struct {
		name, want string
		prepare    func(*testing.T, string)
	}{
		{"spool is a file", "read automatic relay intents", func(t *testing.T, directory string) {
			writeMigrationTestFile(t, directory, "unrelated file")
		}},
		{"invalid email ID", "invalid automatic relay intent ID", func(t *testing.T, directory string) {
			writeMigrationTestFile(t, filepath.Join(directory, "not a mail ID.json"), "{}")
		}},
		{"oversized intent", "not a bounded regular file", func(t *testing.T, directory string) {
			writeMigrationTestFile(t, filepath.Join(directory, "message.json"), strings.Repeat("x", maximumAutomaticRelayIntentBytes+1))
		}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			root := t.TempDir()
			directory := filepath.Join(root, metadataDirectoryName, relayIntentMetadataDirectoryName)
			if err := os.MkdirAll(filepath.Dir(directory), 0700); err != nil {
				t.Fatal(err)
			}
			if tc.name != "spool is a file" {
				if err := os.Mkdir(directory, 0700); err != nil {
					t.Fatal(err)
				}
			}
			tc.prepare(t, directory)
			manager, err := newAutomaticRelayManager(&MailServer{mailDir: root})
			if manager != nil || err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("startup = %+v, %v, want %q", manager, err, tc.want)
			}
		})
	}
}

func TestAutomaticRelayPendingPromotionReportsFailureBeforeRetrying(t *testing.T) {
	server := automaticTestServer(t, t.TempDir(), true)
	const id = "promotion-recovery"
	automaticStore(t, server, id)
	manager := server.automaticRelay.Load()
	fence := rollbackFencePath(server.mailDir, id)
	backup := fence + ".saved"
	if err := os.Rename(fence, backup); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(fence, 0700); err != nil {
		t.Fatal(err)
	}
	manager.promotePending()
	if !manager.unhealthy.Load() || manager.pendingCount.Load() != 1 {
		t.Fatalf("failed promotion state = unhealthy %t, pending %d", manager.unhealthy.Load(), manager.pendingCount.Load())
	}
	jobID := relay.RequestID("auto", id)
	if _, exists := server.RelayService().Get(jobID); exists {
		t.Fatal("failed promotion created a job without an acceptance decision")
	}
	if err := os.Remove(fence); err != nil {
		t.Fatal(err)
	}
	if err := os.Rename(backup, fence); err != nil {
		t.Fatal(err)
	}
	manager.promotePending()
	if job, exists := server.RelayService().Get(jobID); !exists || job.Status != relay.Queued {
		t.Fatalf("repaired promotion = %+v, exists %t", job, exists)
	}
	if manager.unhealthy.Load() || manager.pendingCount.Load() != 0 {
		t.Fatalf("repaired promotion state = unhealthy %t, pending %d", manager.unhealthy.Load(), manager.pendingCount.Load())
	}
}
