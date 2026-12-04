package outgoing

import (
	"context"
	"errors"
	"io"
	"strings"
	"syscall"
	"testing"
	"time"
)

func TestSMTPPreflightClosesSourceBeforeNetworkOnInvalidInput(t *testing.T) {
	canceled, cancel := context.WithCancel(t.Context())
	cancel()
	for _, test := range []struct {
		name, address, want string
		ctx                 context.Context
		cfg                 *OutgoingConfig
	}{
		{"invalid address", "missing-port", "missing port", t.Context(), nil},
		{"invalid transport", "127.0.0.1:1", "outgoing TLS mode", t.Context(), &OutgoingConfig{TLSMode: "invalid"}},
		{"canceled before dial", "127.0.0.1:1", context.Canceled.Error(), canceled, nil},
	} {
		t.Run(test.name, func(t *testing.T) {
			source := &trackingRelayReadCloser{Reader: strings.NewReader("message")}
			err := smtpTransaction(test.ctx, test.address, nil, "", nil, source, test.cfg, false)
			if err == nil || !strings.Contains(err.Error(), test.want) {
				t.Fatalf("transaction = %v, want %q", err, test.want)
			}
			if got := source.closes.Load(); got != 1 {
				t.Fatalf("source closed %d times, want 1", got)
			}
		})
	}
}

func TestSMTPProbeFailsWhenPeerClosesAfterEHLO(t *testing.T) {
	addr, result := startRelaySMTPFixture(t, readRelaySMTPData, func(command string) bool {
		return strings.HasPrefix(command, "EHLO ") || strings.HasPrefix(command, "HELO ")
	})
	ctx, cancel := context.WithTimeout(t.Context(), 4*time.Second)
	defer cancel()
	source := &trackingRelayReadCloser{Reader: strings.NewReader("")}
	err := smtpTransaction(ctx, addr, nil, "", nil, source, nil, true)
	// net/smtp falls back to HELO after EHLO is refused. A peer closing
	// during that fallback can surface as EOF, a reset, or a broken pipe.
	if !errors.Is(err, io.EOF) && !errors.Is(err, syscall.ECONNRESET) && !errors.Is(err, syscall.EPIPE) {
		t.Fatalf("probe = %v, want a closed connection during the greeting", err)
	}
	select {
	case got := <-result:
		if got.err != nil || got.accepted || !containsCommand(got.commands, "EHLO ") || containsCommand(got.commands, "DATA") {
			t.Fatalf("probe attempted delivery: %+v", got)
		}
	case <-ctx.Done():
		t.Fatal(ctx.Err())
	}
}
