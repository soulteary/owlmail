package testingexample

import (
	"bytes"
	"crypto/rand"
	"encoding/json"
	"net/http"
	"net/url"
	"os"
	"strings"
	"testing"
	"time"
)

// The examples use only the public HTTP and SMTP interfaces.
func runRequest(t *testing.T, method, path string, input, output any) {
	t.Helper()
	base := strings.TrimRight(environment("TEST_MAIL_API", "http://127.0.0.1:1080"), "/")
	var body bytes.Buffer
	if input != nil {
		if err := json.NewEncoder(&body).Encode(input); err != nil {
			t.Fatal("encode request:", err)
		}
	}
	req, err := http.NewRequestWithContext(t.Context(), method, base+"/api/v1"+path, &body)
	if err != nil {
		t.Fatal("invalid API address")
	}
	req.Header.Set("Content-Type", "application/json")
	client := &http.Client{
		Timeout:       15 * time.Second,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}
	response, err := client.Do(req)
	if err != nil {
		t.Fatalf("%s request failed (%T)", method, err)
	}
	defer func() {
		if err := response.Body.Close(); err != nil {
			t.Error("closing HTTP response failed")
		}
	}()
	if response.StatusCode != http.StatusOK {
		t.Fatalf("unexpected HTTP status %d", response.StatusCode)
	}
	if err := json.NewDecoder(response.Body).Decode(output); err != nil {
		t.Fatal("invalid API response")
	}
}

type waitResult struct {
	TimedOut *bool `json:"timed_out"`
	Emails   []struct {
		ID    string `json:"id"`
		RunID string `json:"run_id"`
	} `json:"emails"`
}

func TestRunCheck(t *testing.T) {
	if os.Getenv("OWLMAIL_RUN_INTEGRATION_TEST") != "1" {
		t.Skip("set OWLMAIL_RUN_INTEGRATION_TEST=1 to run against a live OwlMail instance")
	}

	smtp := joinSMTPAddress(environment("TEST_SMTP_HOST", "127.0.0.1"), environment("TEST_SMTP_PORT", "1025"))
	const subject = "Verify your account"
	batch := rand.Text()
	recipient := "signup+" + batch + "@example.test"
	type run struct{ id, marker, emailID string }
	a := &run{id: batch + "-a", marker: "sample-a"}
	b := &run{id: batch + "-b", marker: "sample-b"}

	// Capture once before either delivery. Both messages can arrive before wait.
	var start struct {
		Cursor string `json:"cursor"`
	}
	runRequest(t, http.MethodGet, "/emails/cursor", nil, &start)
	for _, r := range []*run{a, b} {
		message := strings.Join([]string{
			"From: sender@example.test",
			"To: " + recipient,
			"Subject: " + subject,
			"X-OwlMail-Run-ID: " + r.id,
			"Content-Type: text/plain; charset=utf-8",
			"",
			"Verification token: " + r.marker,
		}, "\r\n")
		if err := sendSMTPMessage(smtp, "sender@example.test", []string{recipient}, []byte(message), 5*time.Second, func() {}); err != nil {
			t.Fatalf("SMTP delivery failed (%T)", err)
		}
	}

	wait := func(r *run, count, timeout int) waitResult {
		t.Helper()
		var result waitResult
		runRequest(t, http.MethodPost, "/emails/wait", map[string]any{
			"after": start.Cursor, "recipient": recipient, "run_id": r.id,
			"count": count, "timeout_seconds": timeout,
		}, &result)
		return result
	}
	check := func(id, marker string, want bool) {
		t.Helper()
		var report struct {
			Passed *bool `json:"passed"`
		}
		runRequest(t, http.MethodPost, "/emails/"+url.PathEscape(id)+"/check", map[string]any{
			"subject_contains": []string{subject}, "text_contains": []string{marker}, "attachment_count": 0,
		}, &report)
		if report.Passed == nil || *report.Passed != want {
			t.Fatalf("expected content check passed=%t", want)
		}
	}
	for _, r := range []*run{a, b} {
		result := wait(r, 1, 10)
		if result.TimedOut == nil || *result.TimedOut || len(result.Emails) != 1 {
			t.Fatal("expected one delivery before the deadline")
		}
		email := result.Emails[0]
		if email.RunID != r.id || email.ID == "" {
			t.Fatal("wait returned the wrong run or a missing ID")
		}
		r.emailID = email.ID
		check(email.ID, r.marker, true)
	}

	// Both negative controls return HTTP 200, even the partial timeout.
	partial := wait(a, 2, 1)
	if partial.TimedOut == nil || !*partial.TimedOut || len(partial.Emails) != 1 || partial.Emails[0].ID != a.emailID {
		t.Fatal("expected a timeout with only the first run's message")
	}
	check(a.emailID, b.marker, false)

	cleanup := func(r *run) {
		t.Helper()
		var result struct {
			RunID   string   `json:"run_id"`
			Failed  []string `json:"failed"`
			More    *bool    `json:"more_possible"`
			Deleted []string `json:"deleted"`
		}
		runRequest(t, http.MethodDelete, "/test-runs/"+url.PathEscape(r.id)+"/emails", nil, &result)
		if result.RunID != r.id || result.Failed == nil || len(result.Failed) != 0 || result.More == nil || *result.More ||
			len(result.Deleted) != 1 || result.Deleted[0] != r.emailID {
			t.Fatal("run cleanup was incomplete or removed unexpected mail")
		}
	}
	cleanup(a)
	check(b.emailID, b.marker, true)
	cleanup(b)
}
