package outgoing

import (
	"errors"
	"slices"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/types"
)

func TestConfirmedRelayRejectsRecipientChangesAndCopiesConfirmedList(t *testing.T) {
	relay := &OutgoingMail{
		config: &OutgoingConfig{Host: "smtp.example.test", Port: 25},
		queue:  make(chan *RelayTask, 1), enabled: true, workerStarted: true,
		closing: make(chan struct{}), stop: make(chan struct{}), enqueueTimeout: time.Second,
	}
	t.Cleanup(relay.Close)
	email := &types.Email{Envelope: &types.Envelope{To: []string{"first@example.test", "second@example.test"}}}
	for _, recipients := range [][]string{
		{"first@example.test"},
		{"second@example.test", "first@example.test"},
	} {
		var callbackErr error
		err := relay.RelayMailConfirmed(email, "/unused", recipients, func(err error) { callbackErr = err })
		if !errors.Is(err, ErrConfigChanged) || !errors.Is(callbackErr, ErrConfigChanged) || len(relay.queue) != 0 {
			t.Fatalf("mismatched recipients queued or not rejected: %v, callback=%v", err, callbackErr)
		}
	}
	confirmed := slices.Clone(email.Envelope.To)
	if err := relay.RelayMailConfirmed(email, "/unused", confirmed, nil); err != nil {
		t.Fatal(err)
	}
	confirmed[0] = "changed@example.test"
	select {
	case job := <-relay.queue:
		if got := getRecipients(job, job.config); !slices.Equal(got, email.Envelope.To) {
			t.Fatalf("queued relay recipients changed: %v", got)
		}
	default:
		t.Fatal("confirmed relay did not queue a task")
	}
}
