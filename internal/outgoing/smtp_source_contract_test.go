package outgoing

import (
	"errors"
	"io"
	"net/smtp"
	"strings"
	"testing"
)

func TestSMTPWithoutSourceFailsBeforeDial(t *testing.T) {
	err := sendMailStreamWithConfig(t.Context(), "not-an-address", nil, "", nil, nil, nil)
	if err == nil || !strings.Contains(err.Error(), "email source is nil") {
		t.Fatalf("missing source = %v", err)
	}
}

func TestSMTPPlainTransportDoesNotSendAuthenticationOrMessage(t *testing.T) {
	addr, seen := startRelaySMTPServer(t, readRelaySMTPData)
	auth := smtp.PlainAuth("", "fixture-user", "fixture-password", "localhost")
	source := io.NopCloser(strings.NewReader("mail body"))
	err := sendMailStreamWithConfig(t.Context(), addr, auth, "sender@example.test", []string{"rcpt@example.test"}, source, &OutgoingConfig{TLSMode: TLSModePlain})
	if err == nil || !strings.Contains(err.Error(), "authentication requires TLS") {
		t.Fatalf("plaintext authentication = %v", err)
	}
	result := <-seen
	if result.err != nil && !errors.Is(result.err, io.EOF) || result.accepted || containsCommand(result.commands, "AUTH") || containsCommand(result.commands, "MAIL FROM:") {
		t.Fatalf("plaintext transaction proceeded after rejecting authentication: %+v", result)
	}
}

type failedSMTPSourceClose struct{ io.Reader }

func (failedSMTPSourceClose) Close() error { return errors.New("fixture source close failed") }

func TestSMTPSourceCloseErrorDoesNotReplaceTheTransactionError(t *testing.T) {
	source := failedSMTPSourceClose{strings.NewReader("fixture")}
	err := sendMailStreamWithConfig(t.Context(), "invalid-address", nil, "", nil, source, nil)
	if err == nil || !strings.Contains(err.Error(), "missing port") {
		t.Fatalf("source cleanup replaced transaction error: %v", err)
	}
}
