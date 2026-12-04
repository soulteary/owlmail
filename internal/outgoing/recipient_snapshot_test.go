package outgoing

import (
	"errors"
	"slices"
	"testing"

	"github.com/soulteary/owlmail/internal/types"
)

func TestEffectiveRecipientsUsesCurrentRulesAndReturnsDetachedResults(t *testing.T) {
	relay := NewOutgoingMail(nil)
	t.Cleanup(relay.Close)
	email := &types.Email{
		Envelope: &types.Envelope{To: []string{"allowed@example.test", "blocked@example.test", "outside@example.org"}},
	}
	if recips, err := relay.EffectiveRecipients(email); recips != nil || !errors.Is(err, ErrNotConfigured) {
		t.Fatalf("disabled relay returned %v, %v", recips, err)
	}
	if err := relay.UpdateConfig(&OutgoingConfig{
		Host: "smtp.example.test", Port: 25, DenyRules: []string{"*@example.test"}, AllowRules: []string{"allowed@example.test"},
	}); err != nil {
		t.Fatal(err)
	}
	want := []string{"allowed@example.test"}
	recips, err := relay.EffectiveRecipients(email)
	if err != nil || !slices.Equal(recips, want) {
		t.Fatalf("effective recipients = %v, %v", recips, err)
	}
	recips[0] = "changed@example.test"
	again, err := relay.EffectiveRecipients(email)
	if err != nil || !slices.Equal(again, want) || email.Envelope.To[0] != want[0] {
		t.Fatalf("editing response modified original recipients: %v, %v", again, err)
	}
	relay.Close()
	if recips, err := relay.EffectiveRecipients(email); recips != nil || !errors.Is(err, ErrClosed) {
		t.Fatalf("closed relay returned %v, %v", recips, err)
	}
}
