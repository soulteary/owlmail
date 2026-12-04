package main

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"strings"
	"testing"
	"time"

	smtp "github.com/emersion/go-smtp"
)

func TestFaultReceiversRejectNewKeysAtCapacityAndRetainExistingAttempts(t *testing.T) {
	policy := &faultPolicy{ctx: t.Context(), attempts: make(map[string]int), failures: 1}
	for i := 0; i < 10000; i++ {
		policy.attempts[fmt.Sprintf("tracked-%d", i)] = 1
	}
	handler := policy.httpHandler(http.StatusBadGateway)
	request := func(key string) *httptest.ResponseRecorder {
		r := httptest.NewRequest(http.MethodPost, "/", strings.NewReader("{}"))
		r.Header.Set("X-OwlMail-Delivery-ID", key)
		w := httptest.NewRecorder()
		handler.ServeHTTP(w, r)
		return w
	}
	if response := request("untracked"); response.Code != http.StatusTooManyRequests || response.Header().Get("X-Fault-Attempt") != "" {
		t.Fatalf("new delivery at capacity = %d, headers=%v", response.Code, response.Header())
	}
	if response := request("tracked-0"); response.Code != http.StatusNoContent || response.Header().Get("X-Fault-Attempt") != "2" {
		t.Fatalf("existing delivery retry at capacity = %d, headers=%v", response.Code, response.Header())
	}
	backend := &faultBackend{policy: policy, code: 451, stage: "rcpt"}
	session, err := backend.NewSession(nil)
	if err != nil {
		t.Fatal(err)
	}
	var rejected *smtp.SMTPError
	if err := session.Rcpt("untracked@example.test", nil); !errors.As(err, &rejected) || rejected.Code != 452 {
		t.Fatalf("SMTP recipient at capacity = %v", err)
	}
	if len(policy.attempts) != 10000 {
		t.Fatalf("rejected keys changed capacity: %d", len(policy.attempts))
	}
}

func TestFaultHTTPDelayStopsWhenClientCancels(t *testing.T) {
	ctx, cancel := context.WithCancel(t.Context())
	cancel()
	policy := &faultPolicy{delay: time.Minute, ctx: t.Context(), attempts: make(map[string]int)}
	if err := policy.wait(ctx); !errors.Is(err, context.Canceled) {
		t.Fatalf("canceled request delay = %v", err)
	}
	req := httptest.NewRequestWithContext(ctx, http.MethodPost, "/", strings.NewReader("{}"))
	req.Header.Set("X-OwlMail-Delivery-ID", "closed-request")
	rec := httptest.NewRecorder()
	policy.httpHandler(http.StatusBadGateway).ServeHTTP(rec, req)
	if rec.Body.Len() != 0 || policy.attempts["closed-request"] != 1 {
		t.Fatalf("canceled response wrote %d bytes after %d attempts", rec.Body.Len(), policy.attempts["closed-request"])
	}
}

func TestFaultReceiverCLIReportsInvalidFlags(t *testing.T) {
	if os.Getenv("OWLMAIL_TEST_FAULTS_COMMAND") == "1" {
		os.Args = []string{"faults", "-unknown-flag"}
		main()
		return
	}
	self, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithTimeout(t.Context(), 5*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, self, "-test.run=^TestFaultReceiverCLIReportsInvalidFlags$")
	cmd.Env = append(os.Environ(), "OWLMAIL_TEST_FAULTS_COMMAND=1", "GORACE=atexit_sleep_ms=0")
	out, err := cmd.CombinedOutput()
	var exit *exec.ExitError
	if !errors.As(err, &exit) || exit.ExitCode() != 1 || !strings.Contains(string(out), "flag provided but not defined") {
		t.Fatalf("fault receiver returned %v, output %s", err, out)
	}
}
