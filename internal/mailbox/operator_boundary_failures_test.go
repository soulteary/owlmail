package mailbox

import (
	"context"
	"database/sql"
	"errors"
	"strings"
	"testing"
)

func TestRouteSnapshotNeverPublishesIncompleteOrBlockedRecipients(t *testing.T) {
	store, request, _, _ := operatorFixture(t)
	ctx := t.Context()
	validAddress := request.Address
	cancelled, cancel := context.WithCancel(ctx)
	cancel()
	rejectCallback := func([]Route) error {
		t.Error("invalid route snapshot reached commit callback")
		return errors.New("unexpected callback")
	}
	if err := store.WithRouteSnapshot(cancelled, request.Namespace, []string{validAddress}, rejectCallback); !errors.Is(err, context.Canceled) {
		t.Fatalf("cancelled snapshot = %v", err)
	}
	if err := store.WithRouteSnapshot(ctx, request.Namespace, []string{validAddress, "missing@example.test"}, rejectCallback); !errors.Is(err, sql.ErrNoRows) {
		t.Fatalf("missing route snapshot = %v", err)
	}
	if err := store.WithRouteSnapshot(ctx, request.Namespace, []string{validAddress, "invalid address"}, rejectCallback); err == nil {
		t.Fatal("invalid address was accepted")
	}
	plan, err := store.PlanRouteChange(ctx, request)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := store.ApplyRouteChange(ctx, request, plan.Confirmation); err != nil {
		t.Fatal(err)
	}
	if err := store.WithRouteSnapshot(ctx, request.Namespace, []string{validAddress}, rejectCallback); !errors.Is(err, ErrBlocked) {
		t.Fatalf("operator-blocked snapshot = %v", err)
	}
}

func TestOperatorRouteUpdateFailureDoesNotWriteAudit(t *testing.T) {
	for _, tc := range []struct {
		name, statement, contains string
		want                      error
	}{
		{"write rejected", "SELECT RAISE(ABORT,'fixture update rejected')", "fixture update rejected", nil},
		{"no row updated", "SELECT RAISE(IGNORE)", "", ErrRouteChanged},
	} {
		t.Run(tc.name, func(t *testing.T) {
			store, req, _, _ := operatorFixture(t)
			ctx := t.Context()
			plan, err := store.PlanRouteChange(ctx, req)
			if err != nil {
				t.Fatal(err)
			}
			if _, err := store.db.ExecContext(ctx, "CREATE TRIGGER reject_operator_update BEFORE UPDATE ON recipient_route BEGIN "+tc.statement+"; END"); err != nil {
				t.Fatal(err)
			}
			result, err := store.ApplyRouteChange(ctx, req, plan.Confirmation)
			if err == nil || result.Applied || (tc.want != nil && !errors.Is(err, tc.want)) || (tc.contains != "" && !strings.Contains(err.Error(), tc.contains)) {
				t.Fatalf("blocked mutation returned %+v, %v", result, err)
			}
			assertUnchangedOperatorRoute(t, store, req)
		})
	}
}

func assertUnchangedOperatorRoute(t *testing.T, store *Store, request RouteChangeRequest) {
	t.Helper()
	route, err := store.InspectOperatorRoute(t.Context(), request.Namespace, request.Address)
	if err != nil || route.State != "bound" || route.Revision != request.ExpectedRevision {
		t.Fatalf("failed update left route %+v, %v", route, err)
	}
	var changes int
	err = store.db.QueryRowContext(t.Context(), "SELECT count(*) FROM binding_audit WHERE route_id=? AND revision>?", route.ID, request.ExpectedRevision).Scan(&changes)
	if err != nil || changes != 0 {
		t.Fatalf("failed update made %d audit rows, %v", changes, err)
	}
}
