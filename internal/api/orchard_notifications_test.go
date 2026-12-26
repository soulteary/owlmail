//go:build multiuser_rehearsal

package api

import (
	"encoding/json"
	"fmt"
	"maps"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"testing"

	"github.com/google/uuid"
	"github.com/soulteary/owlmail/internal/identity"
	"github.com/soulteary/owlmail/internal/mailbox"
	"github.com/soulteary/owlmail/internal/types"
)

type orchardNotice struct {
	Subject, Recipient, Phase, Group string
	Copy                             string `json:"copy_id"`
	Event                            string `json:"event_id"`
}

type orchardNotifications struct {
	Policy   mailbox.ClaimPolicy
	Receipts []orchardNotice
	Control  struct {
		Run    string `json:"run_id"`
		Copies []orchardNotice
	}
	Stages map[string]map[string]int
}

// Replay recipient and copy IDs through the real personal API. MIME and ICS
// bytes are checked by the Python exercise. No listener or transport is used.
func TestOrchardNotifications(t *testing.T) {
	raw, err := exec.CommandContext(t.Context(), "python3", "-B", "../../tests/multiuser/preflight/dispatch.py").Output()
	if err != nil {
		t.Fatalf("offline SIM-01 dispatch: %v", err)
	}
	var report struct {
		Kind  string
		Run   string `json:"run_ref"`
		Gate  string `json:"public_gate"`
		Tasks struct {
			Batch struct {
				Kind, Task string
				Routes     map[string]string `json:"verified_routes"`
				Policies   map[mailbox.ClaimPolicy]orchardNotifications
			} `json:"T16.2"`
		}
	}
	if err := json.Unmarshal(raw, &report); err != nil {
		t.Fatal(err)
	}
	batch := report.Tasks.Batch
	routes := map[string]string{"a2@orchard.test": "SIM-A", "a@orchard.test": "SIM-B"}
	if report.Kind != "mock" || report.Run != "SIM-01" || report.Gate != "keep_closed" ||
		batch.Kind != "mock" || batch.Task != "T16.2" || !maps.Equal(batch.Routes, routes) || len(batch.Policies) != 2 {
		t.Fatal("unexpected SIM-01 notification scope")
	}
	for _, policy := range []mailbox.ClaimPolicy{mailbox.ExplicitHistory, mailbox.VerifiedEmail} {
		t.Run(string(policy), func(t *testing.T) {
			model := batch.Policies[policy]
			if model.Policy != policy || len(model.Receipts) != 8 || len(model.Control.Copies) != 2 || len(model.Stages) != 5 {
				t.Fatal("incomplete SIM-01 notification policy")
			}
			testOrchardNotifications(t, model, routes)
		})
	}
}

func testOrchardNotifications(t *testing.T, model orchardNotifications, routes map[string]string) {
	const a, b, ns, emails = "SIM-A", "SIM-B", "SIM-Team", "/api/v1/emails"
	f := newMultiFixture(t)
	proxy, err := identity.NewProxy(ns, []string{"0.0.0.0/32"}, "X-Auth-User", "X-Auth-Email", "X-Auth-Email-Verified")
	if err != nil {
		t.Fatal(err)
	}
	f.api.multiuser.Proxy, f.api.multiuser.ClaimPolicy = proxy, model.Policy
	call := func(user, method, path, body string, want int, out any) {
		t.Helper()
		r := f.request(t, user, method, path, body)
		if r.StatusCode != want {
			t.Fatalf("%s %s %s: HTTP %d, expected %d", user, method, path, r.StatusCode, want)
		}
		if out != nil {
			if err := json.NewDecoder(r.Body).Decode(out); err != nil {
				t.Fatal(err)
			}
		}
	}
	stage := func(name string) {
		t.Helper()
		counts := map[string]int{}
		for _, user := range []string{a, b} {
			var stats struct{ Total, Unread int }
			call(user, http.MethodGet, emails+"/stats", "", 200, &stats)
			counts[user] = stats.Total
			if name == "read" {
				counts[user] -= stats.Unread
			}
		}
		if !maps.Equal(counts, model.Stages[name]) {
			t.Fatalf("%s: got %v, expected %v", name, counts, model.Stages[name])
		}
	}
	receive := func(n orchardNotice, run string) {
		t.Helper()
		if n.Subject == "" || !filepath.IsLocal(n.Copy) || filepath.Base(n.Copy) != n.Copy || routes[n.Recipient] != n.Subject {
			t.Fatal("unexpected copy or recipient")
		}
		route, err := f.store.EnsurePending(t.Context(), ns, n.Recipient, 10)
		if err != nil {
			t.Fatal(err)
		}
		label := n.Event
		if run != "" {
			label = run
		}
		eml := "From: calendar@orchard.test\r\nTo: " + n.Recipient + "\r\nSubject: " + label + "\r\n\r\nAgenda " + label
		if err := os.WriteFile(filepath.Join(f.dir, n.Copy+".eml"), []byte(eml), 0600); err != nil {
			t.Fatal(err)
		}
		ownership := &types.Ownership{MailboxID: route.MailboxID, IngestAccountID: "gorge", TransactionID: uuid.NewString(),
			MatchedRecipients: []string{n.Recipient}, RouteRevisions: []int64{route.Revision}}
		if err := f.server.SaveEmailToStore(n.Copy, false, &types.Envelope{To: []string{n.Recipient}},
			&types.Email{Subject: label, Text: "Agenda " + label, RunID: run, Ownership: ownership}); err != nil {
			t.Fatal(err)
		}
	}
	for _, n := range model.Receipts {
		if n.Phase == "pre" {
			receive(n, "")
		}
	}
	for address, user := range routes {
		claim, err := f.store.BindLogin(t.Context(), mailbox.Login{Namespace: ns, Subject: user, Email: address, Verified: true}, model.Policy)
		if err != nil || claim.Conflict {
			t.Fatalf("failed to bind %s: %v", user, err)
		}
	}
	stage("first_login")
	cursors, shared, control := map[string]string{}, map[string]string{}, map[string]string{}
	for _, user := range []string{a, b} {
		var result struct{ Cursor string }
		call(user, http.MethodGet, emails+"/cursor", "", 200, &result)
		cursors[user] = result.Cursor
	}
	for _, n := range model.Receipts {
		if n.Phase == "post" {
			receive(n, "")
			if n.Group == "AB" {
				shared[n.Subject] = n.Copy
			}
		}
	}
	stage("post_login")
	for _, n := range model.Control.Copies {
		receive(n, model.Control.Run)
		control[n.Subject] = n.Copy
	}
	stage("with_control")
	checkRead := func(user, id string, read bool) {
		t.Helper()
		var saved struct {
			ID   string
			Read bool
		}
		call(user, http.MethodGet, emails+"/"+id, "", 200, &saved)
		if saved.ID != id || saved.Read != read {
			t.Fatalf("unexpected personal copy for %s: %+v", user, saved)
		}
	}
	for user, other := range map[string]string{a: b, b: a} {
		for _, n := range model.Receipts {
			want := 404
			if user == n.Subject && (n.Phase == "post" || model.Policy == mailbox.VerifiedEmail) {
				want = 200
			}
			call(user, http.MethodGet, emails+"/"+n.Copy, "", want, nil)
		}
		mixed := fmt.Sprintf(`{"ids":[%q,%q]}`, shared[user], shared[other])
		call(user, http.MethodPatch, emails+"/batch/read", mixed, 404, nil)
		call(user, http.MethodDelete, emails+"/batch", mixed, 404, nil)
		checkRead(user, shared[user], false)
		wait := fmt.Sprintf(`{"after":%q,"run_id":%q,"timeout_seconds":1}`, cursors[user], model.Control.Run)
		call(other, http.MethodPost, emails+"/wait", wait, 400, nil)
		var result struct{ Emails []struct{ ID string } }
		call(user, http.MethodPost, emails+"/wait", wait, 200, &result)
		if len(result.Emails) != 1 || result.Emails[0].ID != control[user] {
			t.Fatalf("incorrect run scope for %s: %+v", user, result)
		}
	}
	call(a, http.MethodPatch, emails+"/"+shared[a]+"/read", "", 200, nil)
	stage("read")
	checkRead(a, shared[a], true)
	checkRead(b, shared[b], false)
	call(a, http.MethodDelete, emails+"/"+shared[a], "", 200, nil)
	call(a, http.MethodDelete, "/api/v1/test-runs/"+model.Control.Run+"/emails", "", 200, nil)
	stage("final")
	for _, pair := range []map[string]string{shared, control} {
		call(a, http.MethodGet, emails+"/"+pair[a], "", 404, nil)
		checkRead(b, pair[b], false)
	}
}
