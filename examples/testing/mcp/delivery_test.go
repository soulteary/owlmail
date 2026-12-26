package agentexample

import (
	"bytes"
	"context"
	"crypto/rand"
	"encoding/json"
	"net/http"
	"net/http/httptrace"
	"testing"
	"time"
)

// Use the owner API as an independent witness. Avoid logging raw responses,
// HTTP error bodies, or the credentials held by the fixture's client.
func (f *fixture) request(ctx context.Context, method, route string, input, output any) int {
	var body bytes.Buffer
	if input != nil && json.NewEncoder(&body).Encode(input) != nil {
		return 0
	}
	req, err := http.NewRequestWithContext(ctx, method, f.web+"/api/v1"+route, &body)
	if err != nil {
		return 0
	}
	req.Header.Set("Content-Type", "application/json")
	resp, err := f.client.Do(req)
	if err != nil {
		return 0
	}
	defer func() { _ = resp.Body.Close() }()
	if output != nil && json.NewDecoder(resp.Body).Decode(output) != nil {
		return 0
	}
	return resp.StatusCode
}

func testDeliveryOrder(t *testing.T, binary string) {
	inbox := startInbox(t, binary, "http")
	run := rand.Text()
	const recipient = "shared@example.test"
	const subject = "Same subject"
	send := func(marker string) {
		inbox.send(t, run, recipient, subject, plainMessage(marker))
	}
	send("old")
	var start page
	if inbox.request(t.Context(), http.MethodGet, "/emails/cursor", nil, &start) != http.StatusOK || start.Cursor == "" {
		t.Fatal("could not obtain a delivery cursor")
	}
	wait := map[string]any{
		"after": start.Cursor, "recipient": recipient, "subject": subject, "run_id": run, "timeout_seconds": 5,
	}
	type delivery struct {
		page
		TimedOut *bool `json:"timed_out"`
		Waited   int64 `json:"waited_milliseconds"`
	}
	check := func(status int, result delivery, marker string) {
		t.Helper()
		if status != http.StatusOK || result.TimedOut == nil || *result.TimedOut ||
			result.Cursor == "" || len(result.Emails) != 1 || result.Emails[0].ID == "" ||
			result.Emails[0].Subject != subject || result.Emails[0].Text != marker {
			t.Fatal("wait missed the current message or replayed an earlier delivery")
		}
	}

	send("early")
	var early delivery
	status := inbox.request(t.Context(), http.MethodPost, "/emails/wait", wait, &early)
	check(status, early, "early")
	wait["after"] = early.Cursor

	// Start the request before sending. Verify the server actually waited,
	// since an early replay and a pending wait both return HTTP 200.
	written := make(chan struct{}, 1)
	ctx := httptrace.WithClientTrace(t.Context(), &httptrace.ClientTrace{
		WroteRequest: func(info httptrace.WroteRequestInfo) {
			if info.Err == nil {
				written <- struct{}{}
			}
		},
	})
	done := make(chan int, 1)
	var late delivery
	go func() { done <- inbox.request(ctx, http.MethodPost, "/emails/wait", wait, &late) }()
	select {
	case <-written:
	case <-time.After(3 * time.Second):
		t.Fatal("wait request did not start")
	}
	select {
	case <-done:
		t.Fatal("wait returned before SMTP delivery")
	case <-time.After(100 * time.Millisecond):
		send("late")
	}
	status = <-done // Bounded by the fixture's HTTP timeout.
	check(status, late, "late")
	if late.Waited < 1 || late.Emails[0].ID == early.Emails[0].ID {
		t.Fatal("expected a pending wait and a distinct delivery")
	}
	inbox.requireUnread(t, 3)
	inbox.stop()
	restarted := startOwner(t, binary, "http", inbox.mailDir)
	var failure struct{ Code, Message string }
	status = restarted.request(t.Context(), http.MethodPost, "/emails/wait", wait, &failure)
	if status != http.StatusBadRequest || failure.Code != "INVALID_REQUEST" || failure.Message != "invalid or expired delivery cursor" {
		t.Fatal("expected an explicit stale cursor error after restart")
	}
	restarted.requireUnread(t, 3)
}
