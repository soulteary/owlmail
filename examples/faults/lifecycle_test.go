package main

import (
	"context"
	"errors"
	"net"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	smtp "github.com/emersion/go-smtp"
)

func TestFaultReceiverStopsForCanceledContext(t *testing.T) {
	for _, protocol := range []string{"http", "smtp"} {
		t.Run(protocol, func(t *testing.T) {
			ctx, cancel := context.WithCancel(t.Context())
			cancel()
			done := make(chan error, 1)
			go func() { done <- run(ctx, []string{"-protocol", protocol, "-listen", "127.0.0.1:0"}) }()
			select {
			case err := <-done:
				if err != nil {
					t.Fatal(err)
				}
			case <-time.After(3 * time.Second):
				t.Fatal("receiver did not stop after cancellation")
			}
		})
	}
}

func TestFaultReceiverRejectsUnavailableListenAddress(t *testing.T) {
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = listener.Close() })
	for _, addr := range []string{"127.0.0.1", listener.Addr().String()} {
		if err := run(t.Context(), []string{"-listen", addr}); err == nil {
			t.Fatalf("receiver listened on unavailable address %q", addr)
		}
	}
}

func TestFaultHTTPValidatesRequestsBeforeCountingAttempts(t *testing.T) {
	p := &faultPolicy{ctx: t.Context(), attempts: make(map[string]int), failures: 1}
	handler := p.httpHandler(http.StatusServiceUnavailable)
	for _, tc := range []struct {
		name, method, key, body string
		status                  int
	}{
		{"invalid method", http.MethodGet, "valid-key", "", http.StatusMethodNotAllowed},
		{"oversized input", http.MethodPost, "valid-key", strings.Repeat("a", (2<<20)+1), http.StatusRequestEntityTooLarge},
		{"missing delivery key", http.MethodPost, "", "{}", http.StatusBadRequest},
		{"oversized delivery key", http.MethodPost, strings.Repeat("a", 1025), "{}", http.StatusTooManyRequests},
		{"first valid attempt", http.MethodPost, "valid-key", "{}", http.StatusServiceUnavailable},
		{"second valid attempt", http.MethodPost, "valid-key", "{}", http.StatusNoContent},
	} {
		t.Run(tc.name, func(t *testing.T) {
			req := httptest.NewRequest(tc.method, "/", strings.NewReader(tc.body))
			req.Header.Set("X-OwlMail-Delivery-ID", tc.key)
			rec := httptest.NewRecorder()
			handler.ServeHTTP(rec, req)
			if rec.Code != tc.status {
				t.Fatalf("HTTP status = %d, want %d", rec.Code, tc.status)
			}
			if tc.method == http.MethodGet && rec.Header().Get("Allow") != http.MethodPost {
				t.Fatal("missing POST Allow header")
			}
		})
	}
	if len(p.attempts) != 1 || p.attempts["valid-key"] != 2 {
		t.Fatalf("unexpected attempts: %+v", p.attempts)
	}
}

func TestFaultSMTPReportsCancellationAndReaderErrors(t *testing.T) {
	ctx, cancel := context.WithCancel(t.Context())
	cancel()
	b := &faultBackend{code: 451, stage: "data", policy: &faultPolicy{ctx: ctx, attempts: make(map[string]int), delay: time.Minute}}
	sess, err := b.NewSession(nil)
	if err != nil {
		t.Fatal(err)
	}
	if err = sess.Rcpt("recipient@example.test", nil); err != nil {
		t.Fatal(err)
	}
	err = sess.Data(strings.NewReader("Subject: test\r\n\r\nbody"))
	var smtpErr *smtp.SMTPError
	if !errors.As(err, &smtpErr) || smtpErr.Code != 421 {
		t.Fatalf("SMTP error = %v, want temporary shutdown", err)
	}
	broken := errors.New("input interrupted")
	if err = sess.Data(failingFaultReader{broken}); !errors.Is(err, broken) {
		t.Fatalf("read error = %v", err)
	}
	sess.Reset()
	if err = sess.Logout(); err != nil {
		t.Fatal(err)
	}
}

type failingFaultReader struct{ err error }

func (r failingFaultReader) Read([]byte) (int, error) { return 0, r.err }
