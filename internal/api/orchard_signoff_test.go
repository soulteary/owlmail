//go:build multiuser_rehearsal

package api

import (
	"encoding/json"
	"errors"
	"net/http"
	"os/exec"
	"slices"
	"testing"

	"github.com/soulteary/owlmail/internal/identity"
	"github.com/soulteary/owlmail/internal/mailbox"
)

// TestOrchardSignoff checks synthetic declarations in process. No proxy or
// listener is started and no assertion establishes a participant's ownership.
func TestOrchardSignoff(t *testing.T) {
	raw, err := exec.CommandContext(t.Context(), "python3", "-B", "../../tests/multiuser/preflight/signoff.py").Output()
	if err != nil {
		t.Fatalf("offline SIM-01 signoff: %v", err)
	}
	type status struct {
		Kind, Task string
		Run        string `json:"run_ref"`
		Gate       string `json:"public_gate"`
		Tested     *bool  `json:"target_tested"`
		Approved   *bool  `json:"release_approved"`
	}
	type view struct {
		Visible []string `json:"visible_final"`
		Hidden  []string `json:"hidden_final"`
	}
	type orchardReview struct {
		status
		Source   string
		Pilot    *bool `json:"pilot_approved"`
		Decision struct {
			Human      *bool `json:"human_review_performed"`
			Target     string
			Signatures []string `json:"human_signatures"`
		}
		Scope struct {
			status
			Namespace  string
			DomainWide *bool                 `json:"domain_wide"`
			Primary    mailbox.ClaimPolicy   `json:"configured_policy"`
			Comparison mailbox.ClaimPolicy   `json:"comparison_only"`
			Simulated  []mailbox.ClaimPolicy `json:"simulated_policies"`
			Excluded   []mailbox.ClaimPolicy `json:"excluded_policies"`
			Policies   []mailbox.ClaimPolicy `json:"approved_policies"`
		}
		Proxy struct {
			Kind, Namespace string
			Tested          *bool `json:"target_tested"`
			Config          struct {
				Strip []string `json:"strip_client"`
				Copy  []string `json:"copy_on_success"`
			}
		}
		Participants map[string]struct {
			Kind, Subject      string
			Channel            string `json:"channel_ref"`
			Route              string `json:"current_route"`
			Observed, Expected view
			Matches            bool
			Policy             mailbox.ClaimPolicy
			Human              *bool  `json:"human_confirmed"`
			Original           string `json:"original_address"`
			Current            string `json:"current_address"`
		}
	}
	var report orchardReview
	if err := json.Unmarshal(raw, &report); err != nil {
		t.Fatal(err)
	}
	// Missing or null flags cannot stand in for an explicit negative decision.
	negative := func(v *bool) bool { return v != nil && !*v }
	s := report.Scope
	for _, d := range []status{report.status, s.status} {
		if d.Kind != "mock" || d.Task != "T02.3" || d.Run != "SIM-01" || d.Gate != "keep_closed" ||
			!negative(d.Tested) || !negative(d.Approved) {
			t.Fatal("expected an unapproved SIM-01 review")
		}
	}
	if d := report.Decision; d.Target != "not_signed" || d.Signatures == nil || len(d.Signatures) != 0 {
		t.Fatal("expected an unsigned mock decision")
	}
	if s.Primary != mailbox.ExplicitHistory || s.Comparison != mailbox.VerifiedEmail ||
		!slices.Equal(s.Simulated, []mailbox.ClaimPolicy{s.Primary}) ||
		!slices.Equal(s.Excluded, []mailbox.ClaimPolicy{s.Comparison}) ||
		!negative(s.DomainWide) || s.Policies == nil || len(s.Policies) != 0 {
		t.Fatal("unexpected policy scope")
	}
	// Compare the redacted joint decision to the archived role/claim model.
	// No candidate process, private address book or external assertion is needed.
	jointRaw, err := exec.CommandContext(t.Context(), "python3", "-B", "../../tests/multiuser/rehearsal/run.py").Output()
	if err != nil {
		t.Fatalf("offline SIM-01 scope review: %v", err)
	}
	var joint struct {
		Offline struct {
			Review orchardReview `json:"T02.3"`
		}
	}
	if err := json.Unmarshal(jointRaw, &joint); err != nil {
		t.Fatal(err)
	}
	review := joint.Offline.Review
	if review.Kind != report.Kind || review.Task != report.Task ||
		review.Run != report.Run || review.Gate != report.Gate {
		t.Fatal("scope and identity models refer to different runs")
	}
	if review.Source != "offline" || !negative(review.Pilot) || !negative(review.Tested) ||
		!negative(review.Approved) || !negative(review.Decision.Human) ||
		review.Decision.Target != report.Decision.Target || review.Decision.Signatures == nil ||
		len(review.Decision.Signatures) != 0 || review.Scope.Namespace != s.Namespace ||
		!negative(review.Scope.DomainWide) || review.Scope.Policies == nil || len(review.Scope.Policies) != 0 ||
		!slices.Equal(review.Scope.Simulated, s.Simulated) || !slices.Equal(review.Scope.Excluded, s.Excluded) ||
		len(review.Participants) != len(report.Participants) {
		t.Fatal("scope review exceeds the historical SIM-01 boundary")
	}
	p := report.Proxy
	headers := p.Config.Copy
	if p.Kind != "mock" || !negative(p.Tested) || p.Namespace != "SIM-Team" || s.Namespace != p.Namespace ||
		!slices.Equal(headers, []string{"X-Auth-User", "X-Auth-Email", "X-Auth-Email-Verified"}) ||
		!slices.Equal(p.Config.Strip, headers) || len(report.Participants) != 2 {
		t.Fatal("unexpected identity contract")
	}
	proxy, err := identity.NewProxy(s.Namespace, []string{"172.31.86.10/32"}, headers[0], headers[1], headers[2])
	if err != nil {
		t.Fatal(err)
	}
	for subject, pair := range map[string][2]string{
		"SIM-A": {"a@orchard.test", "a2@orchard.test"},
		"SIM-B": {"b@orchard.test", "a@orchard.test"},
	} {
		r := report.Participants[subject]
		observation := review.Participants[subject]
		route := map[string]string{"SIM-A": "SIM-Route-A2", "SIM-B": "SIM-Route-A"}[subject]
		if observation.Subject != subject || observation.Route != route || !negative(observation.Human) ||
			observation.Policy != s.Primary || !observation.Matches || observation.Channel == "" || observation.Channel != r.Channel ||
			!slices.Equal(observation.Observed.Visible, r.Expected.Visible) ||
			!slices.Equal(observation.Observed.Hidden, r.Expected.Hidden) {
			t.Fatalf("scope review disagrees with participant %s", subject)
		}
		if r.Kind != "mock" || !negative(r.Human) || !r.Matches || r.Subject != subject ||
			r.Policy != s.Primary || [2]string{r.Original, r.Current} != pair {
			t.Fatalf("unexpected participant record for %s", subject)
		}
		for _, address := range []string{r.Original, r.Current} {
			h := http.Header{headers[0]: {r.Subject}, headers[1]: {address}, "X-Forwarded-For": {"172.31.86.10"}}
			for _, verified := range []bool{false, true} {
				if verified {
					h.Set(headers[2], "true")
				}
				got, err := proxy.Verify("172.31.86.10:443", h)
				want := identity.Assertion{Namespace: s.Namespace, Subject: subject, Email: address, EmailVerified: verified}
				if err != nil || got != want {
					t.Fatalf("unexpected assertion for %s (verified=%t)", subject, verified)
				}
			}
			if _, err := proxy.Verify("172.31.86.11:443", h); !errors.Is(err, identity.ErrUntrusted) {
				t.Fatal("untrusted connection accepted")
			}
		}
	}
}
