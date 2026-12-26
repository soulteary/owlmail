//go:build multiuser_rehearsal

package api

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"maps"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"testing"

	"github.com/google/uuid"
	"github.com/soulteary/owlmail/internal/identity"
	"github.com/soulteary/owlmail/internal/mailbox"
	"github.com/soulteary/owlmail/internal/mailserver"
	"github.com/soulteary/owlmail/internal/types"
)

type orchardHistory struct {
	Stages []struct {
		Stage                 string
		A, B, Retained, Total int
		Owners                map[string]string // JSON null means pending or isolated.
	}
	Messages      map[string]struct{ Address, Owner, SHA256 string }
	Claims        map[string]string
	BlockedClaims map[string]string `json:"blocked_claims"`
	Routes        map[string]struct {
		Owner, State string
		Revision     int64
	}
	Audit []struct {
		Action, Address, Owner, Target, State string
		Revision                              int64
	}
}

func TestOrchardHistory(t *testing.T) {
	raw, err := exec.CommandContext(t.Context(), "python3", "-B", "../../tests/multiuser/preflight/history.py").Output()
	if err != nil {
		t.Fatalf("offline SIM-01 history model: %v", err)
	}
	var report struct {
		Kind     string
		Run      string `json:"run_ref"`
		Policies map[mailbox.ClaimPolicy]orchardHistory
	}
	if err := json.Unmarshal(raw, &report); err != nil || report.Kind != "mock" || report.Run != "SIM-01" || len(report.Policies) != 2 {
		t.Fatal("invalid SIM-01 history report")
	}
	for _, policy := range []mailbox.ClaimPolicy{mailbox.ExplicitHistory, mailbox.VerifiedEmail} {
		t.Run(string(policy), func(t *testing.T) {
			testOrchardPolicy(t, policy, report.Policies[policy])
		})
	}
}

func testOrchardPolicy(t *testing.T, policy mailbox.ClaimPolicy, model orchardHistory) {
	const ns, a, b = "SIM-Team", "SIM-A", "SIM-B"
	const old, other, next = "a@orchard.test", "b@orchard.test", "a2@orchard.test"
	if len(model.Stages) != 8 || len(model.Messages) != 7 || len(model.Audit) != 3 || len(model.Routes) != 3 {
		t.Fatal("incomplete history matrix")
	}
	ctx, root := t.Context(), t.TempDir()
	dir, database := filepath.Join(root, "mail"), filepath.Join(root, "control.sqlite")
	check := func(err error) {
		t.Helper()
		if err != nil {
			t.Fatal(err)
		}
	}
	var server *mailserver.MailServer
	var store *mailbox.Store
	open := func(create bool) {
		t.Helper()
		db, err := mailbox.Open(database, create)
		check(err)
		t.Cleanup(func() { _ = db.Close() })
		ms, err := mailserver.NewMailServerWithOptions(0, "localhost", dir, mailserver.ServerOptions{RequireOwnership: true})
		check(err)
		t.Cleanup(func() { _ = ms.Close() })
		server, store = ms, db
	}
	stop := func() {
		check(server.Close())
		check(store.Close())
	}
	open(true)

	// The model supplies no storage paths or routing decisions. Use a local
	// recipient snapshot and the normal persisted ownership sidecar, without SMTP.
	routeIDs := make(map[string]string)
	receive := func(address, id string) mailbox.Route {
		t.Helper()
		rcpt, err := store.EnsurePending(ctx, ns, address, 10)
		check(err)
		if rcpt.ID == "" || routeIDs[address] != "" && routeIDs[address] != rcpt.ID {
			t.Fatalf("unexpected route ID at %s", address)
		}
		routeIDs[address] = rcpt.ID
		check(store.WithExpectedRouteSnapshot(ctx, ns, []mailbox.Route{rcpt}, func(routes []mailbox.Route) error {
			body := "Mock content for " + id
			raw := "From: sender@orchard.test\r\nTo: " + address + "\r\nSubject: " + id + "\r\n\r\n" + body
			if err := os.WriteFile(filepath.Join(dir, id+".eml"), []byte(raw), 0600); err != nil {
				return err
			}
			owner := &types.Ownership{MailboxID: routes[0].MailboxID, IngestAccountID: "gorge",
				TransactionID: uuid.NewString(), MatchedRecipients: []string{address}, RouteRevisions: []int64{routes[0].Revision}}
			return server.SaveEmailToStore(id, false, &types.Envelope{To: []string{address}},
				&types.Email{Subject: id, Text: body, Ownership: owner})
		}))
		return rcpt
	}
	boxes := make(map[string]string)
	login := func(user, address string, verified bool, expected string) {
		t.Helper()
		before, err := store.InspectOperatorRoute(ctx, ns, address)
		check(err)
		claim, err := store.BindLogin(ctx, mailbox.Login{Namespace: ns, Subject: user, Email: address, Verified: verified}, policy)
		check(err)
		outcome := "bound"
		switch {
		case claim.Conflict:
			outcome = "conflict"
			after, err := store.InspectOperatorRoute(ctx, ns, address)
			check(err)
			if before != after || before.State != "blocked" {
				t.Fatalf("conflict altered blocked route at %s", address)
			}
		case claim.MergeID != "":
			outcome = "merged"
		case !verified:
			outcome = "unverified"
		case before.State == "pending" && before.MailboxID == claim.MailboxID:
			outcome = "direct"
		case before.State == "pending":
			outcome = "retained"
		}
		if outcome != expected || claim.MailboxID == "" ||
			(boxes[user] != "" && boxes[user] != claim.MailboxID) {
			t.Fatalf("%s at %s: claim %s, expected %s", user, address, outcome, expected)
		}
		boxes[user] = claim.MailboxID
		check(store.RunPendingMerges(ctx, func(ctx context.Context, item mailbox.Merge) error {
			return server.MergeOwnership(ctx, item.SourceID, item.TargetID)
		}))
	}
	index := 0
	stage := func(name string) {
		t.Helper()
		want := model.Stages[index]
		index++
		all, total := server.QueryEmails(mailserver.EmailQuery{Limit: 10})
		if want.Stage != name || total != want.Total || total != len(all) || total != len(want.Owners) {
			t.Fatalf("%s: unexpected stage or message count %d", name, total)
		}
		owners := make(map[string]string)
		for _, msg := range all {
			m, ok := model.Messages[msg.ID]
			if !ok || msg.Ownership == nil || !slices.Equal(msg.Ownership.MatchedRecipients, []string{m.Address}) ||
				fmt.Sprintf("%x", sha256.Sum256([]byte(msg.Text))) != m.SHA256 {
				t.Fatalf("%s: missing or altered copy %s", name, msg.ID)
			}
			owners[msg.ID] = ""
		}
		for user, id := range boxes {
			current, err := store.PersonalMailbox(ctx, ns, user)
			check(err)
			if current != id {
				t.Fatalf("%s: mailbox changed for %s", name, user)
			}
			view, err := server.MailboxView(current)
			check(err)
			visible, count := view.List(mailserver.EmailQuery{})
			if count != len(visible) || user == a && count != want.A || user == b && count != want.B {
				t.Fatalf("%s: %s sees %d messages", name, user, count)
			}
			for _, msg := range visible {
				if owners[msg.ID] != "" {
					t.Fatalf("%s: two owners for %s", name, msg.ID)
				}
				owners[msg.ID] = user
			}
		}
		status, err := store.Inspect(ctx)
		check(err)
		if !maps.Equal(owners, want.Owners) || status.Pending != want.Retained || status.Personal != len(boxes) ||
			status.PendingMerges != 0 || status.PendingRetention != 0 || want.A+want.B+want.Retained != total {
			t.Fatalf("%s: visibility or control state mismatch: %v, %+v", name, owners, status)
		}
	}

	// Two distinct quiescent backups. No writer reopens until all copied bytes match.
	audits := make(map[string]bool)
	offline := func(action string, addresses ...string) {
		t.Helper()
		stop()
		backup := t.TempDir()
		check(os.CopyFS(backup, os.DirFS(root)))
		check(filepath.WalkDir(root, func(path string, entry fs.DirEntry, err error) error {
			if err != nil || entry.IsDir() {
				return err
			}
			relative, err := filepath.Rel(root, path)
			check(err)
			src, err := os.ReadFile(path)
			check(err)
			dst, err := os.ReadFile(filepath.Join(backup, relative))
			check(err)
			if !bytes.Equal(src, dst) {
				t.Fatal("offline backup mismatch")
			}
			return nil
		}))
		db, err := mailbox.Open(database, false)
		check(err)
		defer func() { _ = db.Close() }()
		for _, address := range addresses {
			current, err := db.InspectOperatorRoute(ctx, ns, address)
			check(err)
			req := mailbox.RouteChangeRequest{Action: action, Address: address, Namespace: ns, Reason: "SIM-01 address rotation",
				ExpectedID: current.ID, ExpectedRevision: current.Revision}
			if action == "reassign" {
				req.TargetSubject = b
				req.Reason = "SIM-01 new holder verified"
			}
			plan, err := db.PlanRouteChange(ctx, req)
			check(err)
			want := model.Audit[len(audits)]
			if plan.Applied || plan.NextRevision != current.Revision+1 || plan.Confirmation == "" ||
				current.ID != routeIDs[address] || plan.Current != current || plan.TargetSubject != want.Target ||
				plan.TargetMailboxID != boxes[want.Target] || plan.NextRevision != want.Revision {
				t.Fatal("invalid offline plan")
			}
			result, err := db.ApplyRouteChange(ctx, req, plan.Confirmation)
			check(err)
			after, err := db.InspectOperatorRoute(ctx, ns, address)
			check(err)
			if !result.Applied || result.AuditID == "" || audits[result.AuditID] || result.NextRevision != plan.NextRevision ||
				want.Action != action || want.Address != address || want.Owner != current.Subject || current.ID != after.ID ||
				want.Revision != after.Revision || want.Target != after.Subject || want.State != after.State {
				t.Fatal("operator audit or route differs from model")
			}
			audits[result.AuditID] = true
			if _, err = db.ApplyRouteChange(ctx, req, plan.Confirmation); !errors.Is(err, mailbox.ErrRouteChanged) {
				t.Fatalf("stale route plan: %v", err)
			}
		}
		check(db.Close())
		open(false)
	}
	rejected := func(address string) {
		t.Helper()
		if _, err := store.EnsurePending(ctx, ns, address, 10); !errors.Is(err, mailbox.ErrBlocked) {
			t.Fatalf("expected blocked recipient %s, got %v", address, err)
		}
	}
	receive(old, "SIM-Past-A")
	pendingB := receive(other, "SIM-Past-B")
	stage("before_login")
	login(a, old, false, "unverified")
	stage("unverified")
	login(a, old, true, model.Claims[old])
	login(b, other, true, model.Claims[other])
	if (boxes[b] == pendingB.MailboxID) != (policy == mailbox.VerifiedEmail) {
		t.Fatal("only B's verified-email direct claim should retain the pending mailbox ID")
	}
	stage("verified")
	oldRCPT := receive(old, "SIM-Copy-A-01")
	receive(other, "SIM-Copy-B-01")
	stop()
	open(false)
	stage("new_mail_restart")
	offline("block", old, other)
	if model.BlockedClaims[old] != "conflict" || model.BlockedClaims[other] != "conflict" {
		t.Fatal("missing conflict checks for the original holders")
	}
	login(a, old, true, "conflict")
	login(b, other, true, "conflict")
	rejected(old)
	rejected(other)
	receive(next, "SIM-Past-A2")
	stage("blocked")
	login(a, next, true, model.Claims[next])
	login(b, old, true, "conflict")
	stage("rotated")
	offline("reassign", old)
	// A stale DATA submission must never follow A's previous address to B.
	err := store.WithExpectedRouteSnapshot(ctx, ns, []mailbox.Route{oldRCPT}, func([]mailbox.Route) error {
		t.Fatal("stale recipient reached the delivery callback")
		return nil
	})
	if !errors.Is(err, mailbox.ErrRouteChanged) {
		t.Fatalf("expected route change for stale recipient, got %v", err)
	}
	rejected(other)
	login(b, old, true, "bound")
	stage("reassigned")
	receive(next, "SIM-Copy-A-02")
	receive(old, "SIM-Copy-B-02")
	stop()
	open(false)
	stage("reassigned_restart")
	rejected(other)
	for address, want := range model.Routes {
		got, err := store.InspectOperatorRoute(ctx, ns, address)
		check(err)
		if got.ID != routeIDs[address] || got.Subject != want.Owner || got.State != want.State || got.Revision != want.Revision {
			t.Fatalf("reopened route differs from model: %s", address)
		}
	}

	proxy, err := identity.NewProxy(ns, []string{"0.0.0.0/32"}, "X-Auth-User", "X-Auth-Email", "X-Auth-Email-Verified")
	check(err)
	api, err := NewMultiuserAPIWithHTTPS(server, 0, "localhost", false, "", "", MultiuserOptions{Proxy: proxy, Store: store, ClaimPolicy: policy})
	check(err)
	f := &multiFixture{api: api}
	for id, msg := range model.Messages {
		for _, user := range []string{a, b} {
			res := f.request(t, user, http.MethodGet, "/api/v1/emails/"+id, "")
			want := http.StatusNotFound
			if msg.Owner == user {
				want = http.StatusOK
			}
			if res.StatusCode != want {
				t.Fatalf("%s: unexpected HTTP %d on %s", user, res.StatusCode, id)
			}
		}
	}
	stop()
}
