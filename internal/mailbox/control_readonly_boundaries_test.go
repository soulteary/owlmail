package mailbox

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestOfflineControlStoreRejectsMutatingOperations(t *testing.T) {
	path := filepath.Join(t.TempDir(), "control.sqlite")
	store, err := Open(path, true)
	if err != nil {
		t.Fatal(err)
	}
	if err := store.Close(); err != nil {
		t.Fatal(err)
	}
	observer, err := OpenReadOnly(path)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = observer.Close() })
	ctx := t.Context()
	for _, tc := range []struct {
		name string
		run  func() error
	}{
		{"attempt quota", func() error { return observer.ConsumeAttempt(ctx, "auth", "", "", 1, time.Now()) }},
		{"pending route", func() error { _, err := observer.EnsurePending(ctx, "main", "reader@example.test", 2); return err }},
		{"bind identity", func() error {
			_, err := observer.BindLogin(ctx, Login{Namespace: "main", Subject: "reader"}, VerifiedEmail)
			return err
		}},
		{"expected route snapshot", func() error { return observer.WithExpectedRouteSnapshot(ctx, "main", nil, nil) }},
		{"pending retention", func() error { return observer.CleanupPending(ctx, time.Now(), time.Hour, time.Hour, nil) }},
		{"merge maintenance", func() error { return observer.RunPendingMerges(ctx, nil) }},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if err := tc.run(); !errors.Is(err, ErrReadOnly) {
				t.Fatalf("read-only %s returned %v", tc.name, err)
			}
		})
	}
}

func TestOfflineControlOpenRejectsMissingFileAndInvalidType(t *testing.T) {
	regular := filepath.Join(t.TempDir(), "malformed.sqlite")
	if err := os.WriteFile(regular, []byte("not a database"), 0600); err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct{ name, path, want string }{
		{"relative", "control.sqlite", "must be absolute"},
		{"missing", regular + ".missing", ""},
		{"directory", filepath.Dir(regular), "must be regular"},
		{"malformed", regular, "file is not a database"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			observer, err := OpenReadOnly(tc.path)
			if observer != nil {
				_ = observer.Close()
				t.Fatal("invalid control input was opened")
			}
			if tc.want == "" {
				if !errors.Is(err, os.ErrNotExist) {
					t.Fatalf("missing snapshot returned %v", err)
				}
			} else if err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("offline open returned %v, want %q", err, tc.want)
			}
		})
	}
}

func TestExpectedRouteRejectsUnusableSnapshotBeforeHandoff(t *testing.T) {
	store := testStore(t)
	route, err := store.EnsurePending(t.Context(), "main", "fixture@example.test", 3)
	if err != nil {
		t.Fatal(err)
	}
	old := route
	old.Revision = 0
	for _, tc := range []struct {
		name, namespace string
		routes          []Route
	}{
		{"wrong namespace", "other", []Route{route}},
		{"empty snapshot", "main", nil},
		{"duplicate destination", "main", []Route{route, route}},
		{"invalid revision", "main", []Route{old}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			err := store.WithExpectedRouteSnapshot(t.Context(), tc.namespace, tc.routes, func([]Route) error {
				t.Fatal("invalid snapshot reached the handoff")
				return nil
			})
			if !errors.Is(err, ErrRouteChanged) {
				t.Fatalf("unexpected snapshot result: %v", err)
			}
		})
	}
	cancelled, cancel := context.WithCancel(t.Context())
	cancel()
	if err := store.WithExpectedRouteSnapshot(cancelled, "main", []Route{route}, func([]Route) error { return nil }); !errors.Is(err, context.Canceled) {
		t.Fatalf("cancelled route snapshot returned %v", err)
	}
}
