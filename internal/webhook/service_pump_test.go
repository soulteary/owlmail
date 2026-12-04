package webhook

import (
	"errors"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestUnlimitedMemoryQueueStartsIndependentDeliveriesAndDrains(t *testing.T) {
	started := make(chan struct{}, 2)
	release := make(chan struct{})
	receiver := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		started <- struct{}{}
		select {
		case <-release:
			w.WriteHeader(http.StatusNoContent)
		case <-r.Context().Done():
		}
	}))
	defer receiver.Close()
	dispatcher, err := NewDispatcher(Config{Targets: []Target{{Name: "fixture", URL: receiver.URL}}}, receiver.Client())
	if err != nil {
		t.Fatal(err)
	}
	results := make(chan []Result, 2)
	service, err := NewService(dispatcher, ServiceOptions{
		MaxConcurrency: 0, ShutdownTimeout: 5 * time.Second,
		OnResults: func(_ string, result []Result) { results <- result },
	})
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = service.Close() }()
	defer func() {
		select {
		case <-release:
		default:
			close(release)
		}
	}()
	for _, id := range []string{"first", "second"} {
		message := testEmail()
		message.ID = id
		if err := service.Enqueue(message); err != nil {
			t.Fatal(err)
		}
	}
	deadline := time.NewTimer(5 * time.Second)
	defer deadline.Stop()
	for range 2 {
		select {
		case <-started:
		case <-deadline.C:
			t.Fatal("the unlimited pump did not start both deliveries")
		}
	}
	close(release)
	if err := service.Close(); err != nil {
		t.Fatal(err)
	}
	assertDrainedWebhookResults(t, results, 2)
}

func assertDrainedWebhookResults(t *testing.T, results <-chan []Result, expected int) {
	t.Helper()
	for range expected {
		select {
		case batch := <-results:
			if len(batch) != 1 || batch[0].StatusCode != http.StatusNoContent || batch[0].Err != nil {
				t.Fatalf("delivery results = %+v", batch)
			}
		default:
			t.Fatal("queue closed before reporting both deliveries")
		}
	}
}

func TestWebhookServiceRejectsInvalidQueueAndSpoolConfiguration(t *testing.T) {
	dispatcher, err := NewDispatcher(Config{Targets: []Target{{Name: "fixture", URL: "http://127.0.0.1:1/"}}}, nil)
	if err != nil {
		t.Fatal(err)
	}
	spoolFile := filepath.Join(t.TempDir(), "regular-file")
	if err := os.WriteFile(spoolFile, nil, 0600); err != nil {
		t.Fatal(err)
	}
	for _, opts := range []ServiceOptions{
		{MaxConcurrency: -1},
		{RedisURL: "http://127.0.0.1:1/"},
		{SpoolDir: spoolFile},
	} {
		service, err := NewService(dispatcher, opts)
		if service != nil {
			err = errors.Join(err, service.Close())
			t.Fatalf("invalid options %+v created a service: %v", opts, err)
		}
		if err == nil {
			t.Fatalf("invalid options %+v returned no error", opts)
		}
	}
}
