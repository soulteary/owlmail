package mailbox

import (
	"errors"
	"testing"
)

func TestExpectedRouteSnapshotRejectsBlockedRouteBeforeCallingCommit(t *testing.T) {
	store := testStore(t)
	route, err := store.EnsurePending(t.Context(), "main", "recipient@example.test", 1)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := store.db.ExecContext(t.Context(), "UPDATE recipient_route SET state='blocked',revision=revision+1 WHERE id=?", route.ID); err != nil {
		t.Fatal(err)
	}
	err = store.WithExpectedRouteSnapshot(t.Context(), "main", []Route{route}, func([]Route) error {
		t.Error("blocked route reached the commit callback")
		return nil
	})
	if !errors.Is(err, ErrBlocked) {
		t.Fatalf("blocked route returned %v", err)
	}
}

func TestExpectedRouteSnapshotRejectsDuplicateRoutesAndPreservesCallbackFailure(t *testing.T) {
	store := testStore(t)
	route, err := store.EnsurePending(t.Context(), "main", "recipient@example.test", 1)
	if err != nil {
		t.Fatal(err)
	}
	err = store.WithExpectedRouteSnapshot(t.Context(), "main", []Route{route, route}, func([]Route) error {
		t.Error("duplicate route reached the commit callback")
		return nil
	})
	if !errors.Is(err, ErrRouteChanged) {
		t.Fatalf("duplicate route returned %v", err)
	}
	cause := errors.New("spool write unavailable")
	err = store.WithExpectedRouteSnapshot(t.Context(), "main", []Route{route}, func(routes []Route) error {
		if len(routes) != 1 || routes[0] != route {
			t.Fatalf("unexpected canonical route: %+v", routes)
		}
		return cause
	})
	if !errors.Is(err, cause) {
		t.Fatalf("commit callback error = %v", err)
	}
}
