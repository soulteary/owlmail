package api

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/gofiber/fiber/v3"
	"github.com/soulteary/owlmail/internal/relay"
	"github.com/soulteary/owlmail/internal/types"
)

func TestMailDevRelayOutcomesPreserveJSONAndLocation(t *testing.T) {
	for _, tc := range []struct {
		name   string
		status string
		err    error
		result string
	}{
		{"success", relay.Succeeded, nil, "succeeded"},
		{"permanent_failure", relay.Failed, errors.New("relay failed: permanent_smtp"), "failed"},
		{"timeout", relay.Queued, context.DeadlineExceeded, "unconfirmed"},
		{"canceled", relay.Queued, context.Canceled, "unconfirmed"},
		{"no_observation", "", relay.ErrNotFound, "unconfirmed"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			app := fiber.New()
			const location = "/lab/api/v1/relay-jobs/example"
			app.Post("/", func(c fiber.Ctx) error {
				c.Set(fiber.HeaderLocation, location)
				c.Set("X-OwlMail-Relay-Job-ID", "example")
				return mailDevRelayResponse(c, relay.Job{Status: tc.status}, tc.err)
			})
			resp, err := app.Test(httptest.NewRequest(http.MethodPost, "/", nil))
			if err != nil {
				t.Fatal(err)
			}
			if resp.Header.Get("X-OwlMail-Relay-Result") != tc.result || resp.Header.Get("Location") != location ||
				resp.Header.Get("X-OwlMail-Relay-Job-ID") != "example" || resp.Header.Get("Retry-After") != "" {
				_ = resp.Body.Close()
				t.Fatalf("unexpected relay hints %v", resp.Header)
			}
			if tc.err != nil {
				assertMailDevError(t, resp, 500, tc.err.Error())
				return
			}
			var ok bool
			decodeCompatJSON(t, resp, &ok)
			if !ok || resp.StatusCode != http.StatusOK {
				t.Fatalf("expected successful relay")
			}
		})
	}
}

func TestMailDevDeleteConflictHeaders(t *testing.T) {
	api, server, directory := setupTestAPI(t)
	defer func() { _ = server.Close() }()
	api.SetMailDevRESTCompat(true)
	for _, id := range []string{"read", "free"} {
		writeCompatFixture(t, server, directory, &types.Email{ID: id, Subject: id, Time: time.Now()}, &types.Envelope{}, nil)
	}
	_, release, err := server.AcquireEmailSource("read")
	if err != nil {
		t.Fatal(err)
	}
	defer release()
	for _, tc := range []struct{ method, path, payload string }{
		{http.MethodDelete, "/api/email/read", ""},
		{http.MethodPost, "/api/email/delete", `{"ids":["free","read"]}`},
		{http.MethodDelete, "/api/email/all", ""},
	} {
		res := compatRequest(t, api, tc.method, tc.path, []byte(tc.payload), "application/json")
		_ = res.Body.Close()
		if res.StatusCode != http.StatusConflict || res.Header.Get("X-OwlMail-Delete-Conflict") != "source_protected" ||
			res.Header.Get("X-OwlMail-Relay-Job-ID") != "" || res.Header.Get("Retry-After") != "" {
			t.Fatalf("%s returned %d headers %v", tc.path, res.StatusCode, res.Header)
		}
		if _, err := server.GetEmail("read"); err != nil {
			t.Fatalf("%s removed a protected source: %v", tc.path, err)
		}
		// A reader can block a later item after an earlier one was removed.
		if tc.method == http.MethodPost {
			if _, err := server.GetEmail("free"); err == nil {
				t.Fatal("batch should have removed its first unprotected item")
			}
		}
	}
	release()
	for _, want := range []int{http.StatusOK, http.StatusNotFound} {
		res := compatRequest(t, api, http.MethodDelete, "/api/email/read", nil, "")
		_ = res.Body.Close()
		if res.StatusCode != want || res.Header.Get("X-OwlMail-Delete-Conflict") != "" {
			t.Fatalf("after release: %d %v", res.StatusCode, res.Header)
		}
	}
}
