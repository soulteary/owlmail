package api

import (
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/soulteary/owlmail/internal/types"
)

func TestStandaloneInspectionRejectsInvalidRequests(t *testing.T) {
	api, server, _ := setupTestAPI(t)
	t.Cleanup(func() { _ = api.Close() })
	t.Cleanup(func() { _ = server.Close() })
	if err := server.SaveEmailToStore("fixture", false, &types.Envelope{}, &types.Email{Subject: "retain"}); err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		name, id, body string
		status         int
	}{
		{"unknown message", "missing", "{}", http.StatusNotFound},
		{"large request", "fixture", strings.Repeat(" ", (64<<10)+1), http.StatusRequestEntityTooLarge},
		{"malformed request", "fixture", "{", http.StatusBadRequest},
		{"invalid assertion", "fixture", `{"attachment_count":-1}`, http.StatusBadRequest},
	} {
		t.Run(tc.name, func(t *testing.T) {
			request := httptest.NewRequest(http.MethodPost, "/api/v1/emails/"+tc.id+"/check", strings.NewReader(tc.body))
			request.Header.Set("Content-Type", "application/json")
			res, err := api.app.Test(request)
			if err != nil {
				t.Fatal(err)
			}
			if body := bodyText(t, res); res.StatusCode != tc.status || strings.Contains(body, "retain") {
				t.Fatalf("inspection = HTTP %d, %s", res.StatusCode, body)
			}
		})
	}
}

func TestStandaloneWaitReportsClosedMailbox(t *testing.T) {
	api, server, _ := setupTestAPI(t)
	t.Cleanup(func() { _ = api.Close() })
	cursor := server.DeliveryCursor()
	if err := server.Close(); err != nil {
		t.Fatal(err)
	}
	request := httptest.NewRequest(http.MethodPost, "/api/v1/emails/wait", strings.NewReader(fmt.Sprintf(`{"after":%q,"timeout_seconds":1}`, cursor)))
	request.Header.Set("Content-Type", "application/json")
	res, err := api.app.Test(request)
	if err != nil {
		t.Fatal(err)
	}
	if body := bodyText(t, res); res.StatusCode != http.StatusServiceUnavailable || !strings.Contains(body, "closed") {
		t.Fatalf("closed mailbox wait = HTTP %d, %s", res.StatusCode, body)
	}
}
