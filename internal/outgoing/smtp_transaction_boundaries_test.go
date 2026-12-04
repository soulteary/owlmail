package outgoing

import (
	"bufio"
	"errors"
	"io"
	"net"
	"net/smtp"
	"net/textproto"
	"strings"
	"testing"
)

func TestSMTPDataFinalRejectionPreventsSuccessfulDelivery(t *testing.T) {
	addr, received := startRelaySMTPServer(t, func(conn net.Conn, reader *bufio.Reader) ([]byte, int64, bool, error) {
		data, size, complete, err := readRelaySMTPData(conn, reader)
		if err != nil || !complete {
			return data, size, false, err
		}
		_, err = io.WriteString(conn, "554 final DATA rejected\r\n")
		return data, size, false, err
	})
	err := sendMailWithConfig(t.Context(), addr, nil, "sender@example.test", []string{"to@example.test"}, []byte("Subject: test\r\n\r\nbody\r\n"), &OutgoingConfig{TLSMode: TLSModePlain})
	var status *textproto.Error
	if !errors.As(err, &status) || status.Code != 554 {
		t.Fatalf("delivery result = %v, want 554", err)
	}
	result := <-received
	if result.err != nil || result.accepted || !strings.Contains(string(result.data), "body") || containsCommand(result.commands, "QUIT") {
		t.Fatalf("unexpected server state after DATA rejection: %+v", result)
	}
}

func TestSMTPStartTLSRejectsUntrustedIdentityBeforeDelivery(t *testing.T) {
	serverTLS, _ := testTLSConfigs(t)
	addr, seen := startTestSMTPServer(t, testSMTPSTARTTLS, serverTLS, false, "PLAIN", 0)
	err := sendMailWithConfig(t.Context(), addr, nil, "sender@example.test", []string{"to@example.test"}, []byte("message"), &OutgoingConfig{TLSMode: TLSModeSTARTTLS})
	if err == nil || !strings.Contains(err.Error(), "STARTTLS failed") || !strings.Contains(err.Error(), "certificate") {
		t.Fatalf("STARTTLS result = %v", err)
	}
	commands := <-seen
	if !containsCommand(commands, "STARTTLS") || containsCommand(commands, "MAIL FROM:") || containsCommand(commands, "AUTH ") {
		t.Fatalf("unexpected SMTP command history: %q", commands)
	}
}

type rejectedSMTPAuth struct{ want error }

func (a rejectedSMTPAuth) Start(*smtp.ServerInfo) (string, []byte, error) { return "", nil, a.want }
func (a rejectedSMTPAuth) Next([]byte, bool) ([]byte, error)              { return nil, a.want }

func TestSMTPAuthenticationErrorPreventsDelivery(t *testing.T) {
	serverTLS, clientTLS := testTLSConfigs(t)
	addr, seen := startTestSMTPServer(t, testSMTPS, serverTLS, false, "PLAIN", 0)
	unavailable := errors.New("authentication provider unavailable")
	cfg := &OutgoingConfig{TLSMode: TLSModeSMTPS, tlsConfig: clientTLS}
	err := sendMailWithConfig(t.Context(), addr, rejectedSMTPAuth{unavailable}, "sender@example.test", []string{"to@example.test"}, []byte("message"), cfg)
	if !errors.Is(err, unavailable) {
		t.Fatalf("authentication result = %v", err)
	}
	if commands := <-seen; containsCommand(commands, "MAIL FROM:") || containsCommand(commands, "DATA") {
		t.Fatalf("delivery continued after authentication error: %q", commands)
	}
}
