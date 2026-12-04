package api

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/mailserver"
	"github.com/soulteary/owlmail/internal/types"
	"github.com/soulteary/owlmail/internal/webhook"
)

type workflowHistoryFixture struct {
	server *mailserver.MailServer
	api    *API
	queue  *webhook.Service
	done   chan string
	status atomic.Int32
}

func newWorkflowHistoryFixture(t *testing.T) *workflowHistoryFixture {
	t.Helper()
	api, mailbox, _ := setupTestAPI(t)
	f := &workflowHistoryFixture{server: mailbox, api: api, done: make(chan string, 8)}
	t.Cleanup(func() { _ = mailbox.Close() })
	f.status.Store(http.StatusBadRequest)
	receiver := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(int(f.status.Load()))
	}))
	t.Cleanup(receiver.Close)
	dispatcher, err := webhook.NewDispatcher(webhook.Config{Targets: []webhook.Target{{Name: "fixture", URL: receiver.URL}}}, receiver.Client())
	if err != nil {
		t.Fatal(err)
	}
	service, err := webhook.NewService(dispatcher, webhook.ServiceOptions{OnResults: func(id string, _ []webhook.Result) { f.done <- id }})
	if err != nil {
		t.Fatal(err)
	}
	f.queue = service
	t.Cleanup(func() { _ = f.queue.Close() })
	api.SetWebhookService(service)
	return f
}

func (f *workflowHistoryFixture) enqueue(t *testing.T, id string) string {
	t.Helper()
	email := &types.Email{ID: id, Subject: "workflow"}
	envelope := &types.Envelope{To: []string{"recipient@example.test"}}
	if err := os.WriteFile(filepath.Join(f.server.GetMailDir(), id+".eml"), []byte("Subject: workflow\r\n\r\nmessage"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := f.server.SaveEmailToStore(id, false, envelope, email); err != nil {
		t.Fatal(err)
	}
	if err := f.queue.Enqueue(email); err != nil {
		t.Fatal(err)
	}
	return f.wait(t)
}

func (f *workflowHistoryFixture) wait(t *testing.T) string {
	t.Helper()
	select {
	case id := <-f.done:
		return id
	case <-time.After(5 * time.Second):
		t.Fatal("webhook delivery did not finish")
		return ""
	}
}

func (f *workflowHistoryFixture) request(t *testing.T, method, path string, want int) *http.Response {
	t.Helper()
	response, err := f.api.app.Test(httptest.NewRequest(method, "/api/v1/webhook-deliveries"+path, nil))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = response.Body.Close() })
	if response.StatusCode != want {
		t.Fatalf("%s %s returned %d, want %d (%s)", method, path, response.StatusCode, want, bodyText(t, response))
	}
	return response
}

func TestWebhookDeliveryHistoryFiltersByStatusAndSource(t *testing.T) {
	f := newWorkflowHistoryFixture(t)
	f.enqueue(t, "first")
	f.enqueue(t, "second")
	f.status.Store(http.StatusNoContent)
	f.enqueue(t, "successful")
	for _, tc := range []struct {
		query, email string
		more         bool
	}{
		{"?status=failed&limit=1", "second", true},
		{"?status=failed&email_id=first", "first", false},
		{"?status=succeeded", "successful", false},
	} {
		response := f.request(t, http.MethodGet, tc.query, http.StatusOK)
		var page struct {
			Enabled bool                     `json:"enabled"`
			More    bool                     `json:"more_possible"`
			Items   []webhook.DeliveryRecord `json:"deliveries"`
		}
		if err := json.NewDecoder(response.Body).Decode(&page); err != nil {
			t.Fatal(err)
		}
		if !page.Enabled || page.More != tc.more || len(page.Items) != 1 || page.Items[0].EmailID != tc.email {
			t.Fatalf("%s: unexpected delivery page %+v", tc.query, page)
		}
	}
	f.request(t, http.MethodGet, "?limit=1001", http.StatusBadRequest)
}

func TestWebhookReplayReturnsAcceptedConflictAndMissingSource(t *testing.T) {
	f := newWorkflowHistoryFixture(t)
	retryID := f.enqueue(t, "retry-source")
	orphan := f.enqueue(t, "removed-source")
	if err := f.server.DeleteEmail("removed-source"); err != nil {
		t.Fatal(err)
	}
	f.request(t, http.MethodPost, "/"+orphan+"/retry", http.StatusNotFound)
	f.request(t, http.MethodPost, "/missing/retry", http.StatusNotFound)
	f.status.Store(http.StatusNoContent)
	path := "/" + retryID + "/retry"
	response := f.request(t, http.MethodPost, path, http.StatusAccepted)
	if body := bodyText(t, response); !strings.Contains(body, retryID) {
		t.Fatalf("accepted delivery is missing its ID: %s", body)
	}
	if completed := f.wait(t); completed != retryID {
		t.Fatalf("replayed ID = %q, want %q", completed, retryID)
	}
	f.request(t, http.MethodPost, path, http.StatusConflict)
}
