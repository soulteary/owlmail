//go:build integration_examples

package api

import (
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"slices"
	"testing"
	"time"

	"github.com/gofiber/fiber/v3"
	"github.com/soulteary/owlmail/internal/mailserver"
)

// Exercise the real handler and mailbox. A source lease fails one deletion
// inside the loop. An accepted relay job instead blocks the entire request.
func TestRunCleanupBoundaries(t *testing.T) {
	api, server, _ := setupTestAPI(t)
	defer func() { _ = server.Close() }()
	defer func() { _ = api.Close() }()
	save := func(t *testing.T, id, run string) {
		t.Helper()
		envelope := &mailserver.Envelope{To: []string{"shared@example.test"}}
		if err := server.SaveEmailToStore(id, false, envelope, &mailserver.Email{RunID: run}); err != nil {
			t.Fatal("could not prepare cleanup sample")
		}
	}
	cleanup := func(t *testing.T, run string, count int, failed []string, more bool) []string {
		t.Helper()
		req := httptest.NewRequest(http.MethodDelete, "/api/v1/test-runs/"+run+"/emails", nil)
		resp, err := api.app.Test(req, fiber.TestConfig{Timeout: 120 * time.Second, FailOnTimeout: true})
		if err != nil {
			t.Fatal("cleanup request failed")
		}
		defer func() { _ = resp.Body.Close() }()
		var result struct {
			RunID   string   `json:"run_id"`
			Deleted []string `json:"deleted"`
			Failed  []string `json:"failed"`
			More    *bool    `json:"more_possible"`
		}
		if resp.StatusCode != http.StatusOK || json.NewDecoder(resp.Body).Decode(&result) != nil ||
			result.RunID != run || len(result.Deleted) != count || result.Failed == nil ||
			!slices.Equal(result.Failed, failed) || result.More == nil || *result.More != more {
			t.Fatal("incorrect run cleanup result")
		}
		if _, err := server.GetEmail("neighbor"); err != nil {
			t.Fatal("cleanup deleted a message from another run")
		}
		return result.Deleted
	}

	save(t, "neighbor", "other")
	t.Run("partial-failure", func(t *testing.T) {
		save(t, "leased", "partial")
		save(t, "available", "partial")
		_, release, err := server.AcquireEmailSource("leased")
		if err != nil {
			t.Fatal("could not reserve email source")
		}
		defer release()
		if cleanup(t, "partial", 1, []string{"leased"}, false)[0] != "available" {
			t.Fatal("expected only the available message to be removed")
		}
		release()
		if cleanup(t, "partial", 1, nil, false)[0] != "leased" {
			t.Fatal("retry did not remove the previously reserved message")
		}
	})

	t.Run("more-than-one-batch", func(t *testing.T) {
		expected := make(map[string]bool)
		for i := range 1001 {
			id := fmt.Sprintf("batch-%04d", i)
			expected[id] = true
			save(t, id, "large")
		}
		first := cleanup(t, "large", 1000, nil, true)
		last := cleanup(t, "large", 1, nil, false)
		for _, id := range slices.Concat(first, last) {
			if !expected[id] {
				t.Fatal("duplicate or unexpected deletion")
			}
			delete(expected, id)
		}
		if _, total := server.QueryEmails(mailserver.EmailQuery{Limit: 1}); total != 1 {
			t.Fatal("only the neighboring run should remain")
		}
	})
}
