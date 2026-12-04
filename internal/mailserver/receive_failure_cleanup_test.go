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
)

type interruptedDelivery struct {
	err error
}

func (r interruptedDelivery) Read([]byte) (int, error) {
	return 0, r.err
}

func TestIncomingStoragePreservesOriginalOnDuplicate(t *testing.T) {
	server := isolatedServer(t, t.TempDir())
	session := &Session{mailServer: server, ownership: sampleOwnership()}
	id := "duplicate"
	input := validMessage("original")
	if err := server.storeIncomingEmail(id, bytes.NewReader(input), session); err != nil {
		t.Fatal(err)
	}
	err := server.storeIncomingEmail(id, bytes.NewReader(validMessage("replacement")), session)
	if err == nil || !strings.Contains(err.Error(), "email already exists") {
		t.Fatalf("duplicate result = %v", err)
	}
	raw, err := os.ReadFile(filepath.Join(server.mailDir, id+".eml"))
	if err != nil || !bytes.Equal(raw, input) {
		t.Fatalf("duplicate changed stored message: %q, %v", raw, err)
	}
}

func TestIncomingStorageCleansStagingAfterInputFailure(t *testing.T) {
	server := isolatedServer(t, t.TempDir())
	shutdown := errors.New("reader disconnected")
	reader := io.MultiReader(bytes.NewReader(validMessage("partial")), interruptedDelivery{shutdown})
	session := &Session{mailServer: server, ownership: sampleOwnership()}
	err := server.storeIncomingEmail("interrupted", reader, session)
	if !errors.Is(err, shutdown) {
		t.Fatalf("input failure = %v, want original I/O error", err)
	}
	assertNoCommittedOrTemporaryArtifacts(t, server.mailDir)
	if _, err := server.GetEmail("interrupted"); !errors.Is(err, ErrEmailNotFound) {
		t.Fatalf("interrupted input published a message: %v", err)
	}
}

func TestIncomingStoragePreservesExistingAttachmentDestination(t *testing.T) {
	server := isolatedServer(t, t.TempDir())
	id := "occupied"
	destination := filepath.Join(server.mailDir, id)
	if err := os.WriteFile(destination, []byte("existing artifact"), 0600); err != nil {
		t.Fatal(err)
	}
	session := &Session{mailServer: server, ownership: sampleOwnership()}
	err := server.storeIncomingEmail(id, bytes.NewReader(multipartMessage()), session)
	if err == nil || !strings.Contains(err.Error(), "commit attachments") {
		t.Fatalf("attachment destination conflict = %v", err)
	}
	data, err := os.ReadFile(destination)
	if err != nil || string(data) != "existing artifact" {
		t.Fatalf("conflict damaged existing artifact: %q, %v", data, err)
	}
	assertNoCommittedOrTemporaryArtifacts(t, server.mailDir)
}

func TestRoutedDataCleansStagingOnRejectedInput(t *testing.T) {
	options, _ := routedOptions(t)
	server := newRoutedTestServer(t, t.TempDir(), options)
	session := routedTestSession(t, server, "alice@example.com")
	server.maxMessageBytes = int64(len(routedMessage) - 1)

	for _, test := range []struct {
		name   string
		reader io.Reader
		code   int
	}{
		{"too large", strings.NewReader(routedMessage), 552},
		{"disconnected", interruptedDelivery{errors.New("connection closed")}, 451},
	} {
		t.Run(test.name, func(t *testing.T) {
			err := server.storeRoutedIncoming(test.reader, session)
			var smtpErr *smtp.SMTPError
			if !errors.As(err, &smtpErr) || smtpErr.Code != test.code {
				t.Fatalf("DATA rejection = %v, want SMTP %d", err, test.code)
			}
			entries, err := os.ReadDir(filepath.Join(server.mailDir, ingressDirectory))
			if err != nil || len(entries) != 0 {
				t.Fatalf("rejected message left staging: %v, %v", entries, err)
			}
		})
	}
	if got := server.GetAllEmail(); len(got) != 0 {
		t.Fatalf("published %d rejected messages", len(got))
	}
}
