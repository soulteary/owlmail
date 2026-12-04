package api

import (
	"encoding/json"
	"net/http"
	"strings"
	"testing"
)

func TestMultiuserReadinessAndDisabledFeaturesUseDedicatedResponses(t *testing.T) {
	f := newMultiFixture(t)
	for _, tc := range []struct {
		user, path, field, want string
		status                  int
	}{
		{"", "/readyz", "status", "unready", http.StatusServiceUnavailable},
		{"", "/api/v1/ready", "status", "unready", http.StatusServiceUnavailable},
		{"", "/healthz", "status", "ok", http.StatusOK},
		{"alice", "/api/v1/settings/outgoing", "enabled", "false", http.StatusOK},
		{"alice", "/api/v1/relay-jobs", "jobs", "[]", http.StatusOK},
		{"alice", "/api/v1/webhook-deliveries", "deliveries", "[]", http.StatusOK},
	} {
		t.Run(tc.path, func(t *testing.T) {
			resp := f.request(t, tc.user, http.MethodGet, tc.path, "")
			if resp.StatusCode != tc.status {
				t.Fatalf("%s = HTTP %d, want %d", tc.path, resp.StatusCode, tc.status)
			}
			var body map[string]json.RawMessage
			if err := json.NewDecoder(resp.Body).Decode(&body); err != nil {
				t.Fatal(err)
			}
			if got := strings.Trim(string(body[tc.field]), "\""); got != tc.want {
				t.Fatalf("%s %s = %q, want %q", tc.path, tc.field, got, tc.want)
			}
		})
	}
}

func TestMultiuserControlFailureReturnsUnavailableWithoutOpeningMailbox(t *testing.T) {
	f := newMultiFixture(t)
	f.mail(t, "alice", "fixture")
	if err := f.store.Close(); err != nil {
		t.Fatal(err)
	}
	resp := f.request(t, "alice", http.MethodGet, "/api/v1/emails/fixture", "")
	body := bodyText(t, resp)
	if resp.StatusCode != http.StatusServiceUnavailable || strings.Contains(body, "secret-alice") || !strings.Contains(body, "Identity service unavailable") {
		t.Fatalf("closed authority response = %d %s", resp.StatusCode, body)
	}
	if !strings.Contains(resp.Header.Get("Cache-Control"), "no-store") {
		t.Fatal("unavailable identity response was cacheable")
	}
}

func TestMultiuserDeletionReportsActiveSourceWithoutLosingMail(t *testing.T) {
	f := newMultiFixture(t)
	f.mail(t, "alice", "leased")
	f.mail(t, "bob", "outside-scope")
	_, release, err := f.server.AcquireEmailSource("leased")
	if err != nil {
		t.Fatal(err)
	}
	defer release()
	for _, path := range []string{"/api/v1/emails/leased", "/api/v1/test-runs/same/emails"} {
		resp := f.request(t, "alice", http.MethodDelete, path, "")
		if resp.StatusCode != http.StatusConflict {
			t.Fatalf("delete leased source: %s = %d", path, resp.StatusCode)
		}
	}
	resp := f.request(t, "alice", http.MethodDelete, "/api/v1/test-runs/"+strings.Repeat("a", 129)+"/emails", "")
	if resp.StatusCode != http.StatusBadRequest {
		t.Fatalf("invalid run ID returned %d", resp.StatusCode)
	}
	release()
	resp = f.request(t, "alice", http.MethodDelete, "/api/v1/test-runs/same/emails", "")
	if resp.StatusCode != http.StatusOK {
		t.Fatalf("delete released run = %d, %s", resp.StatusCode, bodyText(t, resp))
	}
	for _, tc := range []struct {
		user, path string
		status     int
	}{
		{"alice", "/api/v1/emails/leased", http.StatusNotFound},
		{"bob", "/api/v1/emails/outside-scope", http.StatusOK},
	} {
		resp := f.request(t, tc.user, http.MethodGet, tc.path, "")
		if resp.StatusCode != tc.status {
			t.Fatalf("post-delete lookup %s = %d, want %d", tc.path, resp.StatusCode, tc.status)
		}
	}
}
