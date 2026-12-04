package relay

import (
	"errors"
	"slices"
	"strings"
	"testing"

	"github.com/soulteary/owlmail/internal/outgoing"
	"github.com/soulteary/owlmail/internal/types"
)

func TestRelaySubmissionValidationCannotKeepSourceLeases(t *testing.T) {
	for _, tc := range []struct {
		name, detail string
		request      Request
		configure    func(*fakeMailbox)
		want         error
	}{
		{name: "bad address", detail: "invalid relay address", request: Request{EmailID: "mail", RelayTo: "name without an address"}},
		{name: "long address", request: Request{EmailID: "mail", RelayTo: strings.Repeat("x", defaultRelayRecipientMaxBytes+1)}, want: ErrRecipientTooLong},
		{name: "missing source", request: Request{EmailID: "absent"}, want: ErrNotFound},
		{name: "empty confirmed recipients", detail: "cannot be empty", request: Request{EmailID: "mail", ConfirmedRecipients: []string{}}},
		{name: "recipient mismatch", request: Request{EmailID: "mail", ConfirmedRecipients: []string{"changed@example.test"}}, want: outgoing.ErrConfigChanged},
		{name: "no outgoing configuration", request: Request{EmailID: "mail"}, configure: func(mailbox *fakeMailbox) { mailbox.config = nil }, want: outgoing.ErrNotConfigured},
		{name: "no effective recipients", detail: "no recipients", request: Request{EmailID: "mail"},
			configure: func(mailbox *fakeMailbox) { mailbox.emails["mail"].Envelope = &types.Envelope{} }},
	} {
		t.Run(tc.name, func(t *testing.T) {
			service, mailbox := serviceFixture(t)
			if tc.configure != nil {
				tc.configure(mailbox)
			}
			job, err := service.Submit(tc.request)
			if err == nil || job.ID != "" {
				t.Fatalf("invalid request persisted a job: %+v, %v", job, err)
			}
			if tc.want != nil && !errors.Is(err, tc.want) || tc.detail != "" && !strings.Contains(err.Error(), tc.detail) {
				t.Fatalf("validation response = %v, expected %v %q", err, tc.want, tc.detail)
			}
			if jobs, _ := service.List("", "", 10); len(jobs) != 0 || mailbox.leases != 0 {
				t.Fatalf("invalid request left %d jobs and %d source leases", len(jobs), mailbox.leases)
			}
		})
	}
}

func TestRelayListFiltersSortsAndReturnsDetachedJobs(t *testing.T) {
	service, mailbox := serviceFixture(t)
	mailbox.emails["other"] = &types.Email{ID: "other", Envelope: &types.Envelope{To: []string{"other@example.test"}, SMTPTransaction: true}}
	first, err := service.Submit(Request{EmailID: "mail", Key: "first", RelayTo: "first@example.test"})
	if err != nil {
		t.Fatal(err)
	}
	second, err := service.Submit(Request{EmailID: "other", Key: "second", RelayTo: "second@example.test"})
	if err != nil {
		t.Fatal(err)
	}

	page, more := service.List(Queued, "", 1)
	if len(page) != 1 || page[0].ID != second.ID || !more {
		t.Fatalf("limited newest jobs = %+v, more=%v", page, more)
	}
	page, more = service.List(Queued, "mail", 2)
	if len(page) != 1 || page[0].ID != first.ID || more {
		t.Fatalf("email-filtered jobs = %+v, more=%v", page, more)
	}
	if result, more := service.List(Succeeded, "", 10); len(result) != 0 || more {
		t.Fatalf("queued jobs in succeeded filter = %+v, more=%v", result, more)
	}
	page[0].Recipients[0] = "local-edit@example.test"
	page[0].Envelope.To[0] = "local-edit@example.test"
	got, ok := service.Get(first.ID)
	if !ok || !slices.Equal(got.Recipients, []string{"first@example.test"}) || !slices.Equal(got.Envelope.To, []string{"recipient@example.test"}) {
		t.Fatalf("list returned a shared job: %+v", got)
	}
}

func TestRelaySubmissionReusesMatchingDurableKeyOnly(t *testing.T) {
	service, _ := serviceFixture(t)
	req := Request{EmailID: "mail", Origin: "native", Key: "send-once", RelayTo: "first@example.test"}
	first, err := service.Submit(req)
	if err != nil {
		t.Fatal(err)
	}
	second, err := service.Submit(req)
	if err != nil || first.ID != second.ID || first.ID != RequestID(req.Origin, req.Key) {
		t.Fatalf("duplicate key created another job: %+v, %v", second, err)
	}
	req.EmailID = "different-mail"
	if _, err := service.Submit(req); err == nil || !strings.Contains(err.Error(), "another email") {
		t.Fatalf("duplicate key for a different email = %v", err)
	}
	if jobs, _ := service.List("", "", 10); len(jobs) != 1 {
		t.Fatalf("durable key created %d jobs", len(jobs))
	}
}
