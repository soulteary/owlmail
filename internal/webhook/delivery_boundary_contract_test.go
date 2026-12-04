package webhook

import (
	"context"
	"errors"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"testing/synctest"
	"time"
)

func TestWebhookDispatcherLoadsFileAndReportsTemplateFailureBeforeDelivery(t *testing.T) {
	file := filepath.Join(t.TempDir(), "webhooks.json")
	calls := 0
	client := &http.Client{Transport: roundTripperFunc(func(*http.Request) (*http.Response, error) {
		calls++
		return &http.Response{StatusCode: http.StatusNoContent, Body: io.NopCloser(strings.NewReader(""))}, nil
	})}
	if dispatcher, err := Load(file, client); dispatcher != nil || !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("Load missing file = %v, %v", dispatcher, err)
	}
	const conf = `{"targets":[{"name":"template","url":"https://receiver.example.test","bodyTemplate":"{{.Unavailable}}"}]}`
	if err := os.WriteFile(file, []byte(conf), 0600); err != nil {
		t.Fatal(err)
	}
	dispatcher, err := Load(file, client)
	if err != nil {
		t.Fatal(err)
	}
	results := dispatcher.Dispatch(t.Context(), testEmail())
	if len(results) != 1 || results[0].Target != "template" || results[0].Err == nil ||
		!strings.Contains(results[0].Err.Error(), "render body template") || results[0].Attempts != 0 || calls != 0 {
		t.Fatalf("template failure attempted HTTP delivery: %+v, calls=%d", results, calls)
	}
}

func TestWebhookDispatchCancellationInterruptsRetryBackoff(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		ctx, cancel := context.WithCancel(t.Context())
		defer cancel()
		calls := 0
		client := &http.Client{Transport: roundTripperFunc(func(*http.Request) (*http.Response, error) {
			calls++
			time.AfterFunc(time.Millisecond, cancel)
			return &http.Response{StatusCode: http.StatusServiceUnavailable, Body: io.NopCloser(strings.NewReader(""))}, nil
		})}
		dispatcher, err := NewDispatcher(Config{Targets: []Target{{Name: "retry", URL: "https://receiver.example.test", Retries: 2}}}, client)
		if err != nil {
			t.Fatal(err)
		}
		results := dispatcher.Dispatch(ctx, testEmail())
		if len(results) != 1 || results[0].Attempts != 1 || results[0].StatusCode != http.StatusServiceUnavailable || !errors.Is(results[0].Err, context.Canceled) || calls != 1 {
			t.Fatalf("canceled delivery = %+v after %d requests", results, calls)
		}
	})
}

func TestWebhookServiceAdmissionAndCloseSurfaceQueueFailures(t *testing.T) {
	queueUnavailable := errors.New("queue unavailable")
	queueCloseErr := errors.New("queue close failed")
	queue := &failingCloseDeliveryQueue{
		fakeDeliveryQueue: fakeDeliveryQueue{claims: make(chan *queueReceipt, 1), enqueueErr: queueUnavailable},
		closeErr:          queueCloseErr,
	}
	ctx, cancel := context.WithCancel(t.Context())
	defer cancel()
	service := &Service{queue: queue, ctx: ctx, cancel: cancel, accepting: true, shutdownTimeout: time.Second}
	if err := service.Enqueue(nil); err == nil || !strings.Contains(err.Error(), "email is nil") {
		t.Fatalf("nil admission = %v", err)
	}
	email := testEmail()
	email.Time = time.Date(10000, time.January, 1, 0, 0, 0, 0, time.UTC)
	if err := service.Enqueue(email); err == nil || !strings.Contains(err.Error(), "encode webhook email snapshot") {
		t.Fatalf("unencodable admission = %v", err)
	}
	email = testEmail()
	if err := service.Enqueue(email); !errors.Is(err, queueUnavailable) {
		t.Fatalf("failed queue admission = %v", err)
	}
	if pending, err := queue.Pending(ctx); err != nil || pending != 0 {
		t.Fatalf("failed queue admission left %d jobs, err=%v", pending, err)
	}
	queue.enqueueErr = nil
	if err := service.Enqueue(email); err != nil {
		t.Fatal(err)
	}
	email.Subject = "changed by caller"
	assertQueuedWebhookSnapshot(t, ctx, queue, email.ID)
	for i := 0; i < 2; i++ {
		if err := service.Close(); !errors.Is(err, queueCloseErr) {
			t.Fatalf("queue shutdown = %v", err)
		}
	}
	if queue.closeCalls != 1 {
		t.Fatalf("queue closed %d times", queue.closeCalls)
	}
}

func assertQueuedWebhookSnapshot(t *testing.T, ctx context.Context, queue *failingCloseDeliveryQueue, emailID string) {
	t.Helper()
	select {
	case receipt := <-queue.claims:
		if receipt.job.Email.Subject != testEmail().Subject || receipt.job.Email.ID != emailID {
			t.Fatalf("queued delivery did not keep its own snapshot: %+v", receipt.job.Email)
		}
		if err := queue.Ack(ctx, receipt); err != nil {
			t.Fatal(err)
		}
	default:
		t.Fatal("successful admission did not enqueue a job")
	}
}

type failingCloseDeliveryQueue struct {
	fakeDeliveryQueue
	closeErr   error
	closeCalls int
}

func (queue *failingCloseDeliveryQueue) Close() error {
	queue.closeCalls++
	return queue.closeErr
}

func TestWebhookOutboxReportsUnreadableDeliveryThenResumes(t *testing.T) {
	spool := t.TempDir()
	outbox, err := newDeliveryOutbox(spool)
	if err != nil {
		t.Fatal(err)
	}
	broken := writeOutboxFixture(t, outbox.dir, "unreadable.json", "{")
	client := &http.Client{Transport: roundTripperFunc(func(*http.Request) (*http.Response, error) {
		return &http.Response{StatusCode: http.StatusNoContent, Body: io.NopCloser(strings.NewReader(""))}, nil
	})}
	dispatcher, err := NewDispatcher(Config{Targets: []Target{{Name: "receiver", URL: "https://receiver.example.test"}}}, client)
	if err != nil {
		t.Fatal(err)
	}
	reports := make(chan outboxBoundaryReport, 16)
	service, err := NewService(dispatcher, ServiceOptions{
		SpoolDir: spool, MaxConcurrency: 1, ShutdownTimeout: time.Second,
		OnResults: func(id string, results []Result) { reports <- outboxBoundaryReport{id, results} },
	})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = service.Close() })
	assertInvalidOutboxRecordReported(t, reports)
	if data, err := os.ReadFile(broken); err != nil || string(data) != "{" {
		t.Fatalf("outbox changed the invalid delivery record: %q, %v", data, err)
	}
	if err := os.Remove(broken); err != nil {
		t.Fatal(err)
	}
	email := testEmail()
	if err := service.Enqueue(email); err != nil {
		t.Fatal(err)
	}
	if err := service.Commit(email.ID); err != nil {
		t.Fatal(err)
	}
	got := awaitWebhookRecoveryDelivery(t, reports)
	if err := service.Close(); err != nil {
		t.Fatal(err)
	}
	history, healthy := service.DeliveryHistory()
	if !healthy || len(history) != 1 || history[0].ID != got.id || history[0].EmailID != email.ID || history[0].Status != "succeeded" {
		t.Fatalf("delivery history after repair = %+v, healthy=%t", history, healthy)
	}
}

type outboxBoundaryReport struct {
	id      string
	results []Result
}

func assertInvalidOutboxRecordReported(t *testing.T, reports <-chan outboxBoundaryReport) {
	t.Helper()
	select {
	case got := <-reports:
		if got.id != "" || len(got.results) != 1 || got.results[0].Err == nil || !strings.Contains(got.results[0].Err.Error(), "decode webhook outbox job") {
			t.Fatalf("outbox error report = %+v", got)
		}
	case <-time.After(3 * time.Second):
		t.Fatal("outbox did not report the invalid delivery record")
	}
}

func awaitWebhookRecoveryDelivery(t *testing.T, reports <-chan outboxBoundaryReport) outboxBoundaryReport {
	t.Helper()
	deadline := time.NewTimer(3 * time.Second)
	defer deadline.Stop()
	for {
		select {
		case got := <-reports:
			if got.id == "" {
				continue
			}
			if len(got.results) != 1 || got.results[0].Err != nil || got.results[0].StatusCode != http.StatusNoContent {
				t.Fatalf("delivery after repair = %+v", got)
			}
			return got
		case <-deadline.C:
			t.Fatal("outbox did not deliver after the operator removed the invalid record")
		}
	}
}

func TestWebhookClaimRetriesTransientQueueErrorAndStopsOnCancellation(t *testing.T) {
	claimUnavailable := errors.New("cannot read queue")
	queue := &claimOnceDeliveryQueue{
		fakeDeliveryQueue: fakeDeliveryQueue{claims: make(chan *queueReceipt, 1)}, claimErr: claimUnavailable,
	}
	ctx, cancel := context.WithCancel(t.Context())
	defer cancel()
	var reports []Result
	service := &Service{queue: queue, ctx: ctx, accepting: true, onResults: func(id string, results []Result) {
		if id != "" {
			t.Errorf("claim diagnostic unexpectedly refers to a delivery %q", id)
		}
		reports = append(reports, results...)
	}}
	if err := queue.Enqueue(ctx, deliveryJob{ID: "claim-fixture", Email: testEmail()}); err != nil {
		t.Fatal(err)
	}
	job, receipt, ok := service.nextJob()
	if !ok || receipt == nil || job.ID != "claim-fixture" {
		t.Fatalf("claim retry = job %q, receipt %v, available %t", job.ID, receipt, ok)
	}
	if err := queue.Ack(ctx, receipt); err != nil {
		t.Fatal(err)
	}
	cancel()
	if job, receipt, ok := service.nextJob(); ok || receipt != nil || job.ID != "" {
		t.Fatalf("canceled queue returned a job: %q, %v, %t", job.ID, receipt, ok)
	}
	if len(reports) != 1 || !errors.Is(reports[0].Err, claimUnavailable) {
		t.Fatalf("unexpected claim diagnostics: %+v", reports)
	}
}

type claimOnceDeliveryQueue struct {
	fakeDeliveryQueue
	claimErr error
}

func (queue *claimOnceDeliveryQueue) Claim(ctx context.Context) (*queueReceipt, error) {
	if queue.claimErr != nil {
		err := queue.claimErr
		queue.claimErr = nil
		return nil, err
	}
	return queue.fakeDeliveryQueue.Claim(ctx)
}
