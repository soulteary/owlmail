package relay

import (
	"errors"
	"strings"
	"testing"

	"github.com/soulteary/owlmail/internal/types"
)

func TestRelayAdmissionKeepsLeaseForIndeterminateDurableJob(t *testing.T) {
	service, mailbox := serviceFixture(t)
	failure := errors.New("relay directory sync unavailable")
	service.store.syncDirectory = func(string) error { return failure }
	request := Request{EmailID: "mail", Origin: "auto", Key: "retained", DeferDispatch: true}
	job, err := service.Submit(request)
	if err != nil || job.ID != RequestID(request.Origin, request.Key) || !job.HandoffPending {
		t.Fatalf("indeterminate create = %+v, %v; want queryable held job", job, err)
	}
	if mailbox.leases != 1 {
		t.Fatalf("indeterminate job retained %d leases, want 1", mailbox.leases)
	}
	got, err := service.Submit(request)
	if err != nil || got.ID != job.ID || mailbox.leases != 1 {
		t.Fatalf("replayed submit = %+v, %v, leases=%d", got, err, mailbox.leases)
	}
	if err := service.Close(); err != nil {
		t.Fatal(err)
	}
	if mailbox.leases != 0 {
		t.Fatalf("closed service kept %d leases", mailbox.leases)
	}
}

func TestRelayAdmissionReleasesSourceWhenConfigurationInvalid(t *testing.T) {
	service, mailbox := serviceFixture(t)
	mailbox.config.TLSMode = "invalid"
	job, err := service.Submit(Request{EmailID: "mail"})
	if job.ID != "" || err == nil || !strings.Contains(err.Error(), "outgoing TLS mode") || mailbox.leases != 0 {
		t.Fatalf("invalid config = %+v, %v; leases=%d", job, err, mailbox.leases)
	}
}

func TestRelayAdmissionCopiesCallerEnvelopeBeforePersisting(t *testing.T) {
	service, mailbox := serviceFixture(t)
	override := &types.Envelope{From: "sender@example.test", To: []string{"override@example.test"}, SMTPTransaction: true}
	job, err := service.Submit(Request{EmailID: "mail", Envelope: override, ConfirmedRecipients: []string{"override@example.test"}})
	if err != nil {
		t.Fatal(err)
	}
	override.To[0] = "mutated@example.test"
	got, available := service.Get(job.ID)
	if !available || got.Envelope == nil || len(got.Envelope.To) != 1 || got.Envelope.To[0] != "override@example.test" {
		t.Fatalf("caller mutation changed accepted envelope: %+v", got.Envelope)
	}
	if original := mailbox.emails["mail"].Envelope; len(original.To) != 1 || original.To[0] != "recipient@example.test" {
		t.Fatalf("overridden relay changed original envelope: %+v", original)
	}
}
