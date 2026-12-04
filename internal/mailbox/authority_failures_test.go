package mailbox

import (
	"context"
	"database/sql"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func requireNoControlRows(t *testing.T, store *Store, tables ...string) {
	t.Helper()
	for _, table := range tables {
		var count int
		if err := store.db.QueryRowContext(t.Context(), "SELECT count(*) FROM "+table).Scan(&count); err != nil || count != 0 {
			t.Fatalf("%s retains %d rows after failed write: %v", table, count, err)
		}
	}
}

func TestVerifiedLoginRollsBackIfAnyDurableWriteFails(t *testing.T) {
	for _, table := range []string{"mailbox", "identity", "recipient_route", "binding_audit"} {
		t.Run(table, func(t *testing.T) {
			store := testStore(t)
			if _, err := store.db.ExecContext(t.Context(), "CREATE TRIGGER reject_write BEFORE INSERT ON "+table+" BEGIN SELECT RAISE(ABORT,'fixture write rejected'); END"); err != nil {
				t.Fatal(err)
			}
			login := Login{Namespace: "main", Subject: "fixture-alice", Email: "alice@example.test", Verified: true}
			if _, err := store.BindLogin(t.Context(), login, VerifiedEmail); err == nil || !strings.Contains(err.Error(), "fixture write rejected") {
				t.Fatalf("failed bind returned %v", err)
			}
			requireNoControlRows(t, store, "mailbox", "identity", "recipient_route", "binding_audit")
			if _, err := store.db.ExecContext(t.Context(), "DROP TRIGGER reject_write"); err != nil {
				t.Fatal(err)
			}
			binding, err := store.BindLogin(t.Context(), login, VerifiedEmail)
			if err != nil || binding.MailboxID == "" || binding.IdentityID == "" || binding.Conflict {
				t.Fatalf("retry = %+v, %v", binding, err)
			}
			callback := false
			err = store.WithRouteSnapshot(t.Context(), login.Namespace, []string{login.Email}, func(routes []Route) error {
				callback = true
				if len(routes) != 1 || routes[0].MailboxID != binding.MailboxID || routes[0].State != "bound" {
					t.Fatalf("bound route = %+v", routes)
				}
				return nil
			})
			if err != nil || !callback {
				t.Fatalf("route lookup worked = %t, %v", callback, err)
			}
		})
	}
}

func TestPendingMailboxWriteRollsBackWithoutConsumingQuota(t *testing.T) {
	store := testStore(t)
	if _, err := store.db.ExecContext(t.Context(), `CREATE TRIGGER reject_route BEFORE INSERT ON recipient_route BEGIN SELECT RAISE(ABORT,'fixture route rejected'); END`); err != nil {
		t.Fatal(err)
	}
	if _, err := store.EnsurePending(t.Context(), "main", "alice@example.test", 1); err == nil || !strings.Contains(err.Error(), "fixture route rejected") {
		t.Fatalf("pending route = %v", err)
	}
	requireNoControlRows(t, store, "mailbox", "recipient_route")
	if _, err := store.db.ExecContext(t.Context(), `DROP TRIGGER reject_route`); err != nil {
		t.Fatal(err)
	}
	first, err := store.EnsurePending(t.Context(), "main", "alice@example.test", 1)
	if err != nil || first.State != "pending" {
		t.Fatalf("first mailbox = %+v, %v", first, err)
	}
	if _, err = store.EnsurePending(t.Context(), "main", "bob@example.test", 1); !errors.Is(err, ErrLimit) {
		t.Fatalf("mailbox limit = %v", err)
	}
}

func TestReadWriteAndOfflineOpenRefuseBrokenSQLiteState(t *testing.T) {
	for _, tc := range []struct {
		name, write, readOnly string
		edit                  func(context.Context, *sql.DB) error
	}{
		{"unsupported schema", "unsupported control database schema", "requires explicit upgrade", func(ctx context.Context, db *sql.DB) error {
			_, err := db.ExecContext(ctx, "PRAGMA user_version=22")
			return err
		}},
		{"orphaned route", "foreign key check failed", "foreign key check failed", func(ctx context.Context, db *sql.DB) error {
			if _, err := db.ExecContext(ctx, "PRAGMA foreign_keys=OFF"); err != nil {
				return err
			}
			_, err := db.ExecContext(ctx, `INSERT INTO recipient_route(id,namespace,address,mailbox_id,state,revision,created_at) VALUES('pm-fixture','main','bad@example.test','missing','pending',1,0)`)
			return err
		}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			path := filepath.Join(t.TempDir(), "control.sqlite")
			store, err := Open(path, true)
			if err != nil {
				t.Fatal(err)
			}
			if err = tc.edit(t.Context(), store.db); err != nil {
				_ = store.Close()
				t.Fatal(err)
			}
			if err = store.Close(); err != nil {
				t.Fatal(err)
			}
			before, err := os.ReadFile(path)
			if err != nil {
				t.Fatal(err)
			}
			if got, err := OpenReadOnly(path); err == nil || !strings.Contains(err.Error(), tc.readOnly) {
				if got != nil {
					_ = got.Close()
				}
				t.Fatalf("offline open returned %v", err)
			}
			if got, err := Open(path, false); err == nil || !strings.Contains(err.Error(), tc.write) {
				if got != nil {
					_ = got.Close()
				}
				t.Fatalf("writer open returned %v", err)
			}
			after, err := os.ReadFile(path)
			if err != nil || string(after) != string(before) {
				t.Fatalf("refused open changed control database: %v", err)
			}
		})
	}
}
