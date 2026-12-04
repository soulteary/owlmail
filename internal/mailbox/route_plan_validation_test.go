package mailbox

import (
	"errors"
	"math"
	"strings"
	"testing"
)

func TestOperatorRoutePlanRejectsInvalidRevisionAndReasonBeforeChange(t *testing.T) {
	store, base, _, _ := operatorFixture(t)
	for _, test := range []struct {
		name, want string
		edit       func(*RouteChangeRequest)
	}{
		{"noncanonical ID", "canonical expected route ID", func(r *RouteChangeRequest) { r.ExpectedID = "{" + r.ExpectedID + "}" }},
		{"overflowing revision", "bounded positive revision", func(r *RouteChangeRequest) { r.ExpectedRevision = math.MaxInt64 }},
		{"unprintable reason", "short nonsecret reason", func(r *RouteChangeRequest) { r.Reason = "fixture\x01reason" }},
		{"block with a target", "block requires a bound route", func(r *RouteChangeRequest) { r.TargetSubject = "bob" }},
	} {
		t.Run(test.name, func(t *testing.T) {
			request := base
			test.edit(&request)
			plan, err := store.PlanRouteChange(t.Context(), request)
			if plan.Confirmation != "" || plan.Applied || err == nil || !strings.Contains(err.Error(), test.want) {
				t.Fatalf("route plan = %+v, %v; want %q", plan, err, test.want)
			}
		})
	}
	race := base
	race.ExpectedRevision++
	if _, err := store.PlanRouteChange(t.Context(), race); !errors.Is(err, ErrRouteChanged) {
		t.Fatalf("stale route plan = %v, want route conflict", err)
	}
	current, err := store.InspectOperatorRoute(t.Context(), base.Namespace, base.Address)
	if err != nil || current.State != "bound" || current.Revision != base.ExpectedRevision {
		t.Fatalf("invalid plan changed the current route: %+v, %v", current, err)
	}
}
