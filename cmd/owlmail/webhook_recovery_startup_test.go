package main

import (
	"errors"
	"reflect"
	"strings"
	"testing"

	"github.com/soulteary/owlmail/internal/mailserver"
)

type startupWebhookRecovery struct {
	acceptedErr error
	commitErr   error
	committed   []string
}

func (*startupWebhookRecovery) Enqueue(*mailserver.Email) error { return nil }
func (*startupWebhookRecovery) Abort(string) error              { return nil }

func (s *startupWebhookRecovery) RecoverAcceptedPending() error { return s.acceptedErr }

func (s *startupWebhookRecovery) Commit(id string) error {
	s.committed = append(s.committed, id)
	return s.commitErr
}

func TestWebhookStartupStopsBeforeReplayingMailAfterAcceptedRecoveryFails(t *testing.T) {
	server := webhookStartupServer(t)
	failed := errors.New("accepted delivery queue unavailable")
	service := &startupWebhookRecovery{acceptedErr: failed}
	err := registerWebhookService(server, service)
	if !errors.Is(err, failed) || !strings.Contains(err.Error(), "recover accepted webhook queue handoffs") {
		t.Fatalf("startup = %v, want accepted delivery recovery failure", err)
	}
	if len(service.committed) != 0 {
		t.Fatalf("startup replay continued after failure: %v", service.committed)
	}
}

func TestWebhookStartupPropagatesMailboxReplayFailure(t *testing.T) {
	server := webhookStartupServer(t)
	failed := errors.New("queued message cannot be promoted")
	service := &startupWebhookRecovery{commitErr: failed}
	err := registerWebhookService(server, service)
	if !errors.Is(err, failed) || !strings.Contains(err.Error(), "mail-to-replay") {
		t.Fatalf("startup = %v, want replay error with message identity", err)
	}
	if !reflect.DeepEqual(service.committed, []string{"mail-to-replay"}) {
		t.Fatalf("replay attempted %v", service.committed)
	}
	if _, err := server.GetEmail("mail-to-replay"); err != nil {
		t.Fatalf("replay failure removed accepted mail: %v", err)
	}
}

func webhookStartupServer(t *testing.T) *mailserver.MailServer {
	t.Helper()
	server, err := mailserver.NewMailServer(1025, "localhost", t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = server.Close() })
	if err := server.SaveEmailToStore("mail-to-replay", false, &mailserver.Envelope{}, &mailserver.Email{Subject: "queued delivery"}); err != nil {
		t.Fatal(err)
	}
	return server
}
