package mailbox

import (
	"context"
	"database/sql"
	"errors"
	"path/filepath"
	"strings"
	"testing"
)

func TestOfflineSchemaUpgradeRollsBackIfQuotaSchemaIsInvalid(t *testing.T) {
	path := filepath.Join(t.TempDir(), "control.sqlite")
	db, err := sql.Open("sqlite", path)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = db.Close() })
	if _, err := db.ExecContext(t.Context(), schema+"; CREATE TABLE smtp_attempt_quota(dummy INTEGER)"); err != nil {
		t.Fatal(err)
	}
	bad, err := Open(path, false)
	if bad != nil {
		_ = bad.Close()
	}
	if bad != nil || err == nil || !strings.Contains(err.Error(), "window_start") {
		t.Fatalf("invalid quota upgrade returned %v, %v", bad, err)
	}
	assertNoPartialMailboxUpgrade(t, db)
	if _, err := db.ExecContext(t.Context(), "DROP TABLE smtp_attempt_quota"); err != nil {
		t.Fatal(err)
	}
	if err := db.Close(); err != nil {
		t.Fatal(err)
	}
	recovered, err := Open(path, false)
	if err != nil {
		t.Fatalf("upgrade after repair = %v", err)
	}
	defer func() { _ = recovered.Close() }()
	var version int
	if err := recovered.db.QueryRowContext(t.Context(), "PRAGMA user_version").Scan(&version); err != nil || version != schemaVersion {
		t.Fatalf("recovered schema version = %d, error = %v", version, err)
	}
}

func assertNoPartialMailboxUpgrade(t *testing.T, db *sql.DB) {
	t.Helper()
	var version, retiredColumn, retentionTable int
	queries := []struct {
		text string
		out  *int
	}{
		{"PRAGMA user_version", &version},
		{"SELECT count(*) FROM pragma_table_info('mailbox') WHERE name='retired_at'", &retiredColumn},
		{"SELECT count(*) FROM sqlite_master WHERE name='retention_journal'", &retentionTable},
	}
	for _, query := range queries {
		if err := db.QueryRowContext(t.Context(), query.text).Scan(query.out); err != nil {
			t.Fatal(err)
		}
	}
	if version != 1 || retiredColumn != 0 || retentionTable != 0 {
		t.Fatalf("partial upgrade survived: version=%d, retired_at=%d, retention=%d", version, retiredColumn, retentionTable)
	}
}

func TestMergeBatchRollsBackAfterJournalUpdateFailure(t *testing.T) {
	store := testStore(t)
	owner, source := plannedMerge(t, store)
	_, err := store.db.ExecContext(t.Context(), `CREATE TRIGGER block_merge_complete BEFORE UPDATE ON merge_journal BEGIN SELECT RAISE(ABORT,'journal save failed'); END`)
	if err != nil {
		t.Fatal(err)
	}
	apply := func(context.Context, Merge) (bool, error) { return true, nil }
	id, err := store.RunMergeBatch(t.Context(), owner.MailboxID, "", apply)
	if id != owner.MergeID || err == nil || !strings.Contains(err.Error(), "journal save failed") {
		t.Fatalf("merge completion = %q, %v", id, err)
	}
	var state string
	if err := store.db.QueryRowContext(t.Context(), "SELECT state FROM mailbox WHERE id=?", source.MailboxID).Scan(&state); err != nil || state != "pending" {
		t.Fatalf("source changed after rollback: %q, %v", state, err)
	}
	if _, err := store.db.ExecContext(t.Context(), "DROP TRIGGER block_merge_complete"); err != nil {
		t.Fatal(err)
	}
	id, err = store.RunMergeBatch(t.Context(), owner.MailboxID, "", apply)
	if id != owner.MergeID || err != nil {
		t.Fatalf("merge retry = %q, %v", id, err)
	}
	if err := store.db.QueryRowContext(t.Context(), "SELECT state FROM mailbox WHERE id=?", source.MailboxID).Scan(&state); err != nil || state != "merged" {
		t.Fatalf("completed source = %q, %v", state, err)
	}
}

func TestPendingMergeRemainsRecoverableAfterQuotaAndCancellation(t *testing.T) {
	store := testStore(t)
	owner, _ := plannedMerge(t, store)
	batchID, err := store.RunMergeBatch(t.Context(), owner.MailboxID, "", func(context.Context, Merge) (bool, error) {
		return false, ErrQuotaExceeded
	})
	if batchID != owner.MergeID || err != nil {
		t.Fatalf("quota-limited batch = %q, %v", batchID, err)
	}
	if err := store.RunPendingMerges(t.Context(), func(context.Context, Merge) error { return ErrQuotaExceeded }); err != nil {
		t.Fatalf("quota-limited recovery = %v", err)
	}
	ctx, cancel := context.WithCancel(t.Context())
	defer cancel()
	err = store.RunPendingMerges(ctx, func(context.Context, Merge) error {
		cancel()
		return nil
	})
	if !errors.Is(err, context.Canceled) {
		t.Fatalf("cancelled merge recovery = %v", err)
	}
	pending, err := store.PendingMerges(t.Context())
	if err != nil || len(pending) != 1 || pending[0].ID != owner.MergeID {
		t.Fatalf("failed recovery changed pending journal: %+v, %v", pending, err)
	}
}
