package main

import (
	"errors"
	"slices"
	"strings"
	"testing"

	"github.com/soulteary/owlmail/internal/mailserver"
)

type recoveryWebhookFixture struct {
	failingWebhookHandoffService
	recoverErr error
	commitErr  error
	committed  []string
}

func (f *recoveryWebhookFixture) RecoverAcceptedPending() error { return f.recoverErr }
func (f *recoveryWebhookFixture) Commit(id string) error {
	f.committed = append(f.committed, id)
	return f.commitErr
}

func TestRegisterWebhookStopsWhenAcceptedOutboxRecoveryFails(t *testing.T) {
	server := mailboxWithStoredWebhookSource(t)
	cause := errors.New("accepted jobs unavailable")
	service := &recoveryWebhookFixture{recoverErr: cause}
	err := registerWebhookService(server, service)
	if !errors.Is(err, cause) || !strings.Contains(err.Error(), "recover accepted webhook queue handoffs") || len(service.committed) != 0 {
		t.Fatalf("registration recovered %v and returned %v", service.committed, err)
	}
}

func TestRegisterWebhookPreservesReplayFailureForStoredSource(t *testing.T) {
	server := mailboxWithStoredWebhookSource(t)
	cause := errors.New("cannot promote stored message")
	service := &recoveryWebhookFixture{commitErr: cause}
	err := registerWebhookService(server, service)
	if !errors.Is(err, cause) || !strings.Contains(err.Error(), "stored-source") || !slices.Equal(service.committed, []string{"stored-source"}) {
		t.Fatalf("registration replayed %v and returned %v", service.committed, err)
	}
}

func mailboxWithStoredWebhookSource(t *testing.T) *mailserver.MailServer {
	t.Helper()
	server, err := mailserver.NewMailServer(0, "127.0.0.1", t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = server.Close() })
	if err := server.SaveEmailToStore("stored-source", false, &mailserver.Envelope{}, &mailserver.Email{Subject: "previous delivery"}); err != nil {
		t.Fatal(err)
	}
	return server
}
