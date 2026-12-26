//go:build multiuser_rehearsal

package api

import (
	"crypto/sha256"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"

	"github.com/google/uuid"
	"github.com/soulteary/owlmail/internal/identity"
	"github.com/soulteary/owlmail/internal/mailbox"
	"github.com/soulteary/owlmail/internal/types"
)

// TestOrchardRehearsal compares the synthetic upstream decisions to the actual
// personal API, route store and visibility checks. No server listens on a port.
func TestOrchardRehearsal(t *testing.T) {
	raw, err := exec.CommandContext(t.Context(), "python3", "-B", "../../tests/multiuser/preflight/rehearse.py").Output()
	if err != nil {
		t.Fatalf("offline SIM-01 rehearsal failed (%v). Check Python 3.9+, SQLite and POSIX permissions", err)
	}
	var report struct {
		Kind  string
		Run   string `json:"run_ref"`
		Tasks struct {
			Identity struct {
				Namespace string
				Routes    map[string]string `json:"verified_routes"`
				Cases     map[string]struct {
					Status   int
					Delivery string `json:"delivery_state"`
					History  string `json:"history_state"`
				}
			} `json:"T02.1"`
			Delivery struct {
				Owner  string
				Digest string `json:"copy_sha256"`
				Record struct {
					Copy string `json:"copy_id"`
				}
			} `json:"T16.1"`
		}
	}
	if err := json.Unmarshal(raw, &report); err != nil || report.Kind != "mock" || report.Run != "SIM-01" {
		t.Fatal("invalid SIM-01 report")
	}
	id, delivery := report.Tasks.Identity, report.Tasks.Delivery
	const addrA, addrB = "a@orchard.test", "b@orchard.test"
	a, b := id.Routes[addrA], id.Routes[addrB]
	if id.Namespace != "SIM-Team" || a != "SIM-A" || b != "SIM-B" || delivery.Owner != b || delivery.Record.Copy != "SIM-Copy-B-01" {
		t.Fatal("unexpected simulated participants or recipient")
	}
	f := newMultiFixture(t)
	proxy, err := identity.NewProxy(id.Namespace, []string{"0.0.0.0/32"}, "X-Auth-User", "X-Auth-Email", "X-Auth-Email-Verified")
	if err != nil {
		t.Fatal(err)
	}
	f.api.multiuser.Proxy = proxy
	f.api.multiuser.ClaimPolicy = mailbox.ExplicitHistory
	for _, address := range []string{addrA, addrB} {
		if _, err := f.store.EnsurePending(t.Context(), id.Namespace, address, 10); err != nil {
			t.Fatal(err)
		}
	}
	route := func(address string) mailbox.OperatorRoute {
		t.Helper()
		r, err := f.store.InspectOperatorRoute(t.Context(), id.Namespace, address)
		if err != nil {
			t.Fatal(err)
		}
		return r
	}
	pendingA, pendingB := route(addrA), route(addrB)
	compare := func(name, user, email, verified string) {
		t.Helper()
		want := id.Cases[name]
		req := httptest.NewRequest(http.MethodGet, "http://localhost/api/v1/me/mailbox", nil)
		if user != "" {
			req.Header.Set("X-Auth-User", user)
		}
		if email != "" {
			req.Header.Set("X-Auth-Email", email)
		}
		if verified != "" {
			req.Header.Set("X-Auth-Email-Verified", verified)
		}
		response, err := f.api.app.Test(req)
		if err != nil {
			t.Fatal(err)
		}
		defer func() { _ = response.Body.Close() }()
		if response.StatusCode != want.Status {
			t.Fatalf("%s: HTTP %d, model %d", name, response.StatusCode, want.Status)
		}
		if want.Status == http.StatusOK {
			var got mailbox.PersonalStatus
			if err := json.NewDecoder(response.Body).Decode(&got); err != nil {
				t.Fatal(err)
			}
			if got.DeliveryState != want.Delivery || got.HistoryState != want.History {
				t.Fatalf("%s: got %+v, model %+v", name, got, want)
			}
		}
	}
	compare("missing_subject", "", "", "")
	compare("no_email", a, "", "")
	compare("missing_evidence", a, addrA, "false")
	if route(addrA) != pendingA {
		t.Fatal("unverified address changed routing")
	}
	compare("verified_a", a, addrA, "true")
	compare("verified_b", b, addrB, "true")
	boundA, boundB := route(addrA), route(addrB)
	if boundA.Subject != a || boundB.Subject != b || boundA.MailboxID == pendingA.MailboxID ||
		boundB.MailboxID == pendingB.MailboxID || boundA.MailboxID == boundB.MailboxID {
		t.Fatal("explicit history requires independent personal mailboxes")
	}

	// Recreate the exact synthetic body, using the recipient's durable route.
	copyID := delivery.Record.Copy
	body := "Mock content for " + copyID
	if fmt.Sprintf("%x", sha256.Sum256([]byte(body))) != delivery.Digest {
		t.Fatal("receipt body drift")
	}
	eml := "From: " + addrA + "\r\nTo: " + addrB + "\r\nSubject: SIM-01\r\n\r\n" + body
	if err := os.WriteFile(filepath.Join(f.dir, copyID+".eml"), []byte(eml), 0600); err != nil {
		t.Fatal(err)
	}
	owner := &types.Ownership{
		MailboxID: boundB.MailboxID, IngestAccountID: "gorge", TransactionID: uuid.NewString(),
		MatchedRecipients: []string{addrB}, RouteRevisions: []int64{boundB.Revision},
	}
	if err := f.server.SaveEmailToStore(copyID, false, &types.Envelope{To: []string{addrB}}, &types.Email{Subject: "SIM-01", Text: body, Ownership: owner}); err != nil {
		t.Fatal(err)
	}
	compare("before_expiry", a, "a@ORCHARD.TEST", "true")
	compare("expired", a, addrA, "false")
	compare("email_changed", a, "a2@orchard.test", "false")
	compare("conflict", b, addrA, "true")
	if _, err := f.store.InspectOperatorRoute(t.Context(), id.Namespace, "a2@orchard.test"); !errors.Is(err, sql.ErrNoRows) {
		t.Fatalf("expected no route for the unverified address, got %v", err)
	}
	if route(addrA) != boundA || route(addrB) != boundB {
		t.Fatal("an unverified change or conflict transferred a route")
	}
	for user, want := range map[string]int{a: http.StatusNotFound, b: http.StatusOK} {
		res := f.request(t, user, http.MethodGet, "/api/v1/emails/"+copyID, "")
		if res.StatusCode != want {
			t.Fatalf("receipt visibility: got %d, want %d", res.StatusCode, want)
		}
		if strings.Contains(bodyText(t, res), body) != (user == b) {
			t.Fatal("receipt body did not match the verified recipient")
		}
	}
	if err := f.store.Close(); err != nil {
		t.Fatal(err)
	}
	compare("control_unavailable", a, addrA, "true")
}
