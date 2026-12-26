package relay

import (
	"errors"
	"net/textproto"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/types"
)

func TestRelayReplayKeepsFailedTargetAndLeavesPriorAttemptIntact(t *testing.T) {
	service, mailbox := serviceFixture(t)
	var attempted [][]string
	mailbox.send = func(_ *types.Email, recipients []string, callback func(error)) error {
		attempted = append(attempted, append([]string{}, recipients...))
		if len(attempted) == 1 {
			callback(&textproto.Error{Code: 550, Msg: "invalid destination"})
		} else {
			callback(nil)
		}
		return nil
	}
	first, err := service.Submit(Request{EmailID: "mail", RelayTo: "captured@example.test"})
	if err != nil {
		t.Fatal(err)
	}
	if _, err := service.Retry(first.ID); err == nil || !strings.Contains(err.Error(), "failed relay jobs") {
		t.Fatalf("pending job replay = %v", err)
	}
	service.dispatch()
	failed, err := service.Wait(t.Context(), first.ID)
	if failed.Status != Failed || failed.ErrorCategory != "permanent_smtp" || err == nil || failed.CompletedAt == nil {
		t.Fatalf("permanent failure = %+v, %v", failed, err)
	}

	replayed, err := service.Retry(first.ID)
	if err != nil || replayed.Origin != failed.Origin || replayed.ID == failed.ID || replayed.RelayTo != first.RelayTo {
		t.Fatalf("new job did not preserve failed request: %+v, %v", replayed, err)
	}
	service.dispatch()
	assertReplayCompleted(t, service, failed, replayed.ID, attempted)
}

func assertReplayCompleted(t *testing.T, service *Service, failed Job, replayedID string, attempted [][]string) {
	t.Helper()
	done, err := service.Wait(t.Context(), replayedID)
	if err != nil || done.Status != Succeeded || len(attempted) != 2 || !slices.Equal(attempted[0], attempted[1]) {
		t.Fatalf("replay = %+v, %v; recipients %v", done, err, attempted)
	}
	stored, ok := service.Get(failed.ID)
	if !ok || stored.Status != Failed || stored.Attempts != failed.Attempts {
		t.Fatalf("replay updated prior failure: %+v", stored)
	}
}

func TestRelaySourceRemovalOnlyWaitsForMatchingActiveJobs(t *testing.T) {
	service, _ := serviceFixture(t)
	if _, err := service.Submit(Request{EmailID: "mail"}); err != nil {
		t.Fatal(err)
	}
	removeCount := 0
	remove := func() error { removeCount++; return nil }
	for _, ids := range [][]string{nil, {"mail"}, {"mail", "other"}} {
		if err := service.ProtectSourceDeletion(ids, remove); !errors.Is(err, ErrSourceInUse) || removeCount != 0 {
			t.Fatalf("pending jobs allowed source removal: %v, calls %d", err, removeCount)
		}
	}
	if err := service.ProtectSourceDeletion([]string{"other"}, remove); err != nil || removeCount != 1 {
		t.Fatalf("unrelated source blocked: %v, calls %d", err, removeCount)
	}
	service.dispatch()
	if err := service.ProtectSourceDeletion([]string{"mail"}, remove); err != nil || removeCount != 2 {
		t.Fatalf("completed relay retained its source: %v, calls %d", err, removeCount)
	}
}

func TestRelaySourceProtectionDoesNotPruneCompletedJobs(t *testing.T) {
	past := time.Now().Add(-2 * time.Hour)
	store := &relayJobStore{
		jobs:  map[string]relayJob{"expired": {ID: "expired", EmailID: "mail", CompletedAt: &past}},
		order: []string{"expired"},
		now:   time.Now, ttl: time.Hour,
	}
	if err := store.protectSourceDeletion([]string{"mail"}, func() error { return nil }); err != nil {
		t.Fatal(err)
	}
	if len(store.jobs) != 1 || len(store.order) != 1 {
		t.Fatal("preview pruned completed jobs")
	}
}
