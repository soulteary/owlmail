package mailbox

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"strings"
	"testing"
	"time"
)

func TestOperatorInspectionRefusesUnavailableAuthorityBeforeChangingRoute(t *testing.T) {
	store, request, _, _ := operatorFixture(t)
	for _, test := range []struct {
		name      string
		namespace string
		address   string
		want      string
	}{
		{"invalid namespace", "outside\x00namespace", request.Address, "namespace required"},
		{"invalid address", request.Namespace, "not an address", "address"},
		{"missing route", request.Namespace, "unbound@example.test", sql.ErrNoRows.Error()},
	} {
		t.Run(test.name, func(t *testing.T) {
			route, err := store.InspectOperatorRoute(t.Context(), test.namespace, test.address)
			if route.ID != "" || err == nil || !strings.Contains(err.Error(), test.want) {
				t.Fatalf("inspection = %+v, %v, want %q", route, err, test.want)
			}
		})
	}
	if _, err := store.db.ExecContext(t.Context(), "PRAGMA user_version=1"); err != nil {
		t.Fatal(err)
	}
	if plan, err := store.PlanRouteChange(t.Context(), request); plan.Confirmation != "" || err == nil || !strings.Contains(err.Error(), "current control schema") {
		t.Fatalf("legacy authority plan = %+v, %v", plan, err)
	}
	if _, err := store.db.ExecContext(t.Context(), fmt.Sprintf("PRAGMA user_version=%d", schemaVersion)); err != nil {
		t.Fatal(err)
	}
	route, err := store.InspectOperatorRoute(t.Context(), request.Namespace, request.Address)
	if err != nil || route.State != "bound" || route.Revision != request.ExpectedRevision {
		t.Fatalf("rejected operations changed original route: %+v, %v", route, err)
	}
}

func TestControlOperationsPropagateCanceledContext(t *testing.T) {
	store, request, _, _ := operatorFixture(t)
	ctx, cancel := context.WithCancel(t.Context())
	cancel()
	now := time.Now()
	for _, tc := range []struct {
		name string
		run  func() error
	}{
		{"inspect route", func() error {
			_, err := store.InspectOperatorRoute(ctx, request.Namespace, request.Address)
			return err
		}},
		{"plan route", func() error { _, err := store.PlanRouteChange(ctx, request); return err }},
		{"apply route", func() error { _, err := store.ApplyRouteChange(ctx, request, "unapplied"); return err }},
		{"create pending route", func() error {
			_, err := store.EnsurePending(ctx, request.Namespace, "other@example.test", 2)
			return err
		}},
		{"inspect login", func() error {
			_, err := store.LoginStatus(ctx, Login{Namespace: request.Namespace, Subject: "alice"})
			return err
		}},
		{"record login", func() error {
			_, err := store.BindLogin(ctx, Login{Namespace: request.Namespace, Subject: "carol"}, ExplicitHistory)
			return err
		}},
		{"budget attempt", func() error { return store.ConsumeAttempt(ctx, "auth", "", "", 1, now) }},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if err := tc.run(); !errors.Is(err, context.Canceled) {
				t.Fatalf("canceled operation = %v", err)
			}
		})
	}
}
