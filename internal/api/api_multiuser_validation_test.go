package api

import (
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestMultiuserInspectionAndWaitRejectInvalidRequests(t *testing.T) {
	f := newMultiFixture(t)
	f.mail(t, "alice", "alice-id")
	f.mail(t, "bob", "bob-id")
	for _, tc := range []struct {
		name, path, body string
		status           int
	}{
		{"large inspection", "/api/v1/emails/alice-id/check", strings.Repeat(" ", (64<<10)+1), http.StatusRequestEntityTooLarge},
		{"unreadable inspection", "/api/v1/emails/alice-id/check", "{", http.StatusBadRequest},
		{"invalid attachment count", "/api/v1/emails/alice-id/check", `{"attachment_count":-1}`, http.StatusBadRequest},
		{"foreign inspection", "/api/v1/emails/bob-id/check", "{}", http.StatusNotFound},
		{"unreadable wait", "/api/v1/emails/wait", "{", http.StatusBadRequest},
		{"too long wait", "/api/v1/emails/wait", `{"timeout_seconds":121}`, http.StatusBadRequest},
		{"invalid waiting count", "/api/v1/emails/wait", `{"count":-1,"timeout_seconds":1}`, http.StatusBadRequest},
		{"invalid cursor", "/api/v1/emails/wait", `{"after":"not-a-mailbox-cursor","timeout_seconds":1}`, http.StatusBadRequest},
	} {
		t.Run(tc.name, func(t *testing.T) {
			resp := f.request(t, "alice", http.MethodPost, tc.path, tc.body)
			body := bodyText(t, resp)
			if resp.StatusCode != tc.status || strings.Contains(body, "secret-bob") {
				t.Fatalf("%s = HTTP %d with %s", tc.name, resp.StatusCode, body)
			}
			if !strings.Contains(resp.Header.Get("Cache-Control"), "no-store") {
				t.Fatalf("%s missing private cache policy", tc.name)
			}
		})
	}
}

func TestMultiuserExportDoesNotReturnPartialArchiveWhenOwnedSourceIsMissing(t *testing.T) {
	f := newMultiFixture(t)
	f.mail(t, "alice", "first")
	f.mail(t, "alice", "missing")
	if err := os.Remove(filepath.Join(f.dir, "missing.eml")); err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		query  string
		status int
	}{
		{"?ids=first,missing", http.StatusNotFound},
		{"?ids=" + strings.Repeat("first,", maxExportMessages) + "first", http.StatusRequestEntityTooLarge},
		{"?q=does-not-exist", http.StatusBadRequest},
	} {
		resp := f.request(t, "alice", http.MethodGet, "/api/v1/emails/export"+tc.query, "")
		if resp.StatusCode != tc.status || resp.Header.Get("Content-Disposition") != "" {
			t.Fatalf("export %s = HTTP %d with %s", tc.query, resp.StatusCode, bodyText(t, resp))
		}
	}
	resp := f.request(t, "alice", http.MethodGet, "/api/v1/emails/export?ids=first", "")
	if resp.StatusCode != http.StatusOK || resp.Header.Get("Content-Type") != "application/zip" {
		t.Fatalf("valid export after failure = HTTP %d", resp.StatusCode)
	}
}
