package relay

import (
	"errors"
	"net/textproto"
	"slices"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/outgoing"
	"github.com/soulteary/owlmail/internal/types"
)

func TestRelayDispatchRestoresAttemptAfterTransportShutdown(t *testing.T) {
	service, mailbox := serviceFixture(t)
	request := Request{EmailID: "mail", RelayTo: "forward@example.test"}
	job, err := service.Submit(request)
	if err != nil {
		t.Fatal(err)
	}
	var sends int
	mailbox.send = func(_ *types.Email, recipients []string, callback func(error)) error {
		sends++
		if !slices.Equal(recipients, []string{request.RelayTo}) {
			t.Fatalf("recipients = %v", recipients)
		}
		callback(outgoing.ErrClosed)
		return outgoing.ErrClosed
	}
	service.dispatch()
	queued, found := service.Get(job.ID)
	if !found || queued.Status != Queued || queued.Attempts != 0 || sends != 1 {
		t.Fatalf("after going offline: job=%+v, found=%v, sends=%d", queued, found, sends)
	}

	mailbox.send = func(_ *types.Email, _ []string, callback func(error)) error {
		sends++
		callback(nil)
		return nil
	}
	service.dispatch()
	completed, found := service.Get(job.ID)
	if !found || completed.Status != Succeeded || completed.Attempts != 1 || sends != 2 {
		t.Fatalf("after recovery: job=%+v, found=%v, sends=%d", completed, found, sends)
	}
}

func TestRelayRepairRetainsReceiptThroughMetadataFailure(t *testing.T) {
	service, mailbox := serviceFixture(t)
	job, err := service.Submit(Request{EmailID: "mail", RelayTo: "forward@example.test"})
	if err != nil {
		t.Fatal(err)
	}
	service.dispatch()
	var calls int
	mailbox.record = func(id string, delivered time.Time, recipients []string) error {
		calls++
		if id != "mail" || delivered.IsZero() || !slices.Equal(recipients, []string{"forward@example.test"}) {
			t.Fatalf("receipt = %q, %v, %v", id, delivered, recipients)
		}
		if calls == 1 {
			return errors.New("mail metadata is temporarily unavailable")
		}
		return nil
	}
	service.repairReceipts()
	current, found := service.Get(job.ID)
	if !found || !current.ReceiptPending || calls != 1 {
		t.Fatalf("failed receipt was lost: job=%+v, found=%v, calls=%d", current, found, calls)
	}

	service.repairReceipts()
	service.repairReceipts()
	current, found = service.Get(job.ID)
	if !found || current.ReceiptPending || current.Status != Succeeded || calls != 2 {
		t.Fatalf("receipt was not repaired exactly once: job=%+v, found=%v, calls=%d", current, found, calls)
	}
}

func TestRelayFailuresExposeCategoriesWithoutTransportDetails(t *testing.T) {
	for _, tc := range []struct {
		err  error
		want string
	}{
		{nil, ""},
		{&textproto.Error{Code: 452, Msg: "mailbox busy"}, "temporary_smtp"},
		{&textproto.Error{Code: 550, Msg: "recipient not found"}, "permanent_smtp"},
		{outgoing.ErrConfigChanged, "configuration_changed"},
		{errors.New("queue is full"), "queue_full"},
		{errors.New("SMTP not configured"), "not_configured"},
		{errors.New("no recipients"), "no_recipients"},
		{errors.New("authentication failed"), "authentication"},
		{errors.New("could not open email file"), "source_unavailable"},
		{errors.New("request canceled"), "canceled"},
		{errors.New("deadline exceeded"), "timeout"},
		{errors.New("dial refused"), "connection"},
		{errors.New("unknown transport error"), "downstream"},
	} {
		if got := relayFailureCategory(tc.err); got != tc.want {
			t.Errorf("relayFailureCategory(%v) = %q, want %q", tc.err, got, tc.want)
		}
	}
}
