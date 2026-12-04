package api

import (
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/outgoing"
	"github.com/soulteary/owlmail/internal/relay"
	"github.com/soulteary/owlmail/internal/types"
)

func TestRelayReplayReturnsQueuedJobAndProtectsRunSource(t *testing.T) {
	api, server, directory := setupTestAPI(t)
	t.Cleanup(func() { _ = api.Close() })
	t.Cleanup(func() { _ = server.Close() })
	if err := server.SetOutgoingConfig(&outgoing.OutgoingConfig{Host: "127.0.0.1", Port: 1, TLSMode: outgoing.TLSModePlain}); err != nil {
		t.Fatal(err)
	}
	const id, run = "replay-message", "queued-run"
	const recipient = "recipient@example.test"
	path := filepath.Join(directory, id+".eml")
	if err := os.WriteFile(path, []byte("Subject: retry\r\n\r\nfixture"), 0600); err != nil {
		t.Fatal(err)
	}
	email := &types.Email{ID: id, RunID: run, Subject: "retry"}
	if err := server.SaveEmailToStore(id, false, &types.Envelope{To: []string{recipient}}, email); err != nil {
		t.Fatal(err)
	}
	now := time.Now().UTC()
	job := relay.Job{
		ID: strings.Repeat("e", 32), EmailID: id, RelayTo: recipient, Recipients: []string{recipient},
		Status: relay.Failed, CreatedAt: now, UpdatedAt: now, CompletedAt: &now,
	}
	service := installWorkflowRelay(t, api, relay.Options{}, job)
	res, err := api.app.Test(httptest.NewRequest(http.MethodPost, "/api/v1/relay-jobs/"+job.ID+"/retry", nil))
	if err != nil {
		t.Fatal(err)
	}
	body := bodyText(t, res)
	location := res.Header.Get("Location")
	const prefix = "/api/v1/relay-jobs/"
	if res.StatusCode != http.StatusAccepted || !strings.Contains(body, "RELAY_QUEUED") || !strings.HasPrefix(location, prefix) {
		t.Fatalf("replay = HTTP %d, Location %q, %s", res.StatusCode, location, body)
	}
	retried, ok := service.Get(strings.TrimPrefix(location, prefix))
	if !ok || retried.ID == job.ID || retried.EmailID != id || retried.Status != relay.Queued {
		t.Fatalf("replay job = %+v, exists = %t", retried, ok)
	}

	assertRelayRunSourceProtected(t, api, run, path)
}

func assertRelayRunSourceProtected(t *testing.T, api *API, run, path string) {
	t.Helper()
	res, err := api.app.Test(httptest.NewRequest(http.MethodDelete, "/api/v1/test-runs/"+run+"/emails", nil))
	if err != nil {
		t.Fatal(err)
	}
	if body := bodyText(t, res); res.StatusCode != http.StatusConflict || !strings.Contains(body, "pending relay source") {
		t.Fatalf("run cleanup with pending replay = HTTP %d, %s", res.StatusCode, body)
	}
	if _, err := os.Stat(path); err != nil {
		t.Fatalf("run cleanup removed an accepted relay source: %v", err)
	}
}
