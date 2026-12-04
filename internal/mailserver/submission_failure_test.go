package mailserver

import (
	"errors"
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/emersion/go-smtp"
)

type interruptedSubmission struct{ err error }

func (r interruptedSubmission) Read([]byte) (int, error) { return 0, r.err }

func sendRoutedFixture(t *testing.T, ms *MailServer, session *Session, message io.Reader, code int) {
	t.Helper()
	var smtpErr *smtp.SMTPError
	if err := ms.storeRoutedIncoming(message, session); !errors.As(err, &smtpErr) || smtpErr.Code != code {
		t.Fatalf("routed submission returned %v, want SMTP %d", err, code)
	}
	if len(ms.GetAllEmail()) != 0 {
		t.Fatal("failed routed submission published mail")
	}
	assertNoCommittedOrTemporaryArtifacts(t, ms.mailDir)
}

func TestRoutedSubmissionLeavesNoCopiesOnInputOrStageFailure(t *testing.T) {
	options, _ := routedOptions(t)
	for _, name := range []string{"oversized DATA", "interrupted DATA", "route absent at DATA", "staging path occupied"} {
		t.Run(name, func(t *testing.T) {
			server := newRoutedTestServer(t, t.TempDir(), options)
			session := routedTestSession(t, server, "stage@example.com")
			message := io.Reader(strings.NewReader(routedMessage))
			want := 451
			root := filepath.Join(server.mailDir, ingressDirectory)
			switch name {
			case "oversized DATA":
				server.maxMessageBytes = 100
				want = 552
			case "interrupted DATA":
				message = interruptedSubmission{errors.New("incomplete input")}
			case "route absent at DATA":
				clear(session.rcptRoutes)
			case "staging path occupied":
				if err := os.RemoveAll(root); err != nil {
					t.Fatal(err)
				}
				writeMigrationTestFile(t, root, "preserve this file")
			}
			sendRoutedFixture(t, server, session, message, want)
			if name == "staging path occupied" {
				data, err := os.ReadFile(root)
				if err != nil || string(data) != "preserve this file" {
					t.Fatalf("staging path changed: %q, %v", data, err)
				}
				return
			}
			entries, err := os.ReadDir(root)
			if err != nil || len(entries) != 0 {
				t.Fatalf("routed staging entries = %v, %v", entries, err)
			}
		})
	}
}

func TestStandaloneSubmissionPreservesExistingMessageAndFences(t *testing.T) {
	for _, tc := range []struct {
		name, want string
		prepare    func(*testing.T, *MailServer, string) io.Reader
	}{
		{"interrupted input", "write temporary email", func(_ *testing.T, _ *MailServer, _ string) io.Reader {
			return interruptedSubmission{errors.New("broken input")}
		}},
		{"message already exists", "email already exists", func(t *testing.T, ms *MailServer, id string) io.Reader {
			writeMigrationTestFile(t, filepath.Join(ms.mailDir, id+".eml"), "already committed")
			return strings.NewReader(routedMessage)
		}},
		{"rollback fence already exists", "create email rollback fence", func(t *testing.T, ms *MailServer, id string) io.Reader {
			writeMigrationTestFile(t, rollbackFencePath(ms.mailDir, id), rollbackFenceState+"\n")
			return strings.NewReader(routedMessage)
		}},
		{"attachment destination occupied", "commit attachments", func(t *testing.T, ms *MailServer, id string) io.Reader {
			writeMigrationTestFile(t, filepath.Join(ms.mailDir, id), "existing local data")
			return strings.NewReader(routedMessage)
		}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			const id = "test-message"
			server, err := NewMailServer(1025, "localhost", t.TempDir())
			if err != nil {
				t.Fatal(err)
			}
			t.Cleanup(func() { _ = server.Close() })
			message := tc.prepare(t, server, id)
			before, err := migrationInventory(t.Context(), server.mailDir)
			if err != nil {
				t.Fatal(err)
			}
			if err = server.storeIncomingEmail(id, message, nil); err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("submission returned %v, want %q", err, tc.want)
			}
			if len(server.GetAllEmail()) != 0 {
				t.Fatal("failed submission published mail")
			}
			after, err := migrationInventory(t.Context(), server.mailDir)
			if err != nil {
				t.Fatal(err)
			}
			for _, old := range before {
				found := false
				for _, current := range after {
					if current == old {
						found = true
						break
					}
				}
				if !found {
					t.Fatalf("existing artifact changed: %s", old.Path)
				}
			}
			for _, item := range after {
				if !strings.HasPrefix(item.Path, storageTempPrefix) {
					continue
				}
				if fenceID, ok := rollbackFenceID(item.Path); !ok || fenceID != id {
					t.Fatalf("temporary file survived: %s", item.Path)
				}
			}
		})
	}
}
