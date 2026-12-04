package sendmail

import (
	"errors"
	"io"
	"strings"
	"testing"
)

type interruptedHeaderReader struct{}

func (interruptedHeaderReader) Read([]byte) (int, error) {
	return 0, errors.New("fixture input was interrupted")
}

func TestSendmailDistinguishesMissingRecipientsFromInputIO(t *testing.T) {
	const message = "Subject: fixture\r\n\r\nbody must not be printed"
	for _, tc := range []struct {
		name string
		args []string
		in   io.Reader
		code int
		want string
	}{
		{"no recipients", nil, strings.NewReader(message), ExitUsage, "no recipients;"},
		{"missing header recipients", []string{"-t"}, strings.NewReader(message), ExitDataError, "message has no To"},
		{"interrupted input", []string{"fixture@example.test"}, interruptedHeaderReader{}, ExitIOError, "read message headers"},
		{"invalid sender", []string{"fixture@example.test"}, strings.NewReader("Sender: invalid address\n\nbody must not be printed"), ExitDataError, "invalid Sender or From"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			var stderr strings.Builder
			code := Run(tc.args, tc.in, nil, &stderr)
			if code != tc.code || !strings.Contains(stderr.String(), tc.want) || strings.Contains(stderr.String(), "body must not be printed") {
				t.Fatalf("exit=%d stderr=%q; want %d and %s", code, stderr.String(), tc.code, tc.want)
			}
		})
	}
}

func TestSendmailHandlesNilStreamsAndFoldedUTF8(t *testing.T) {
	if code := Run([]string{"--help"}, nil, nil, nil); code != ExitOK {
		t.Fatalf("help with nil streams returned %d", code)
	}
	const data = "To: fixture@example.test\r\nSubject: folded\r\n 世界\r\n\r\nbody"
	msg, err := prepareMessage(strings.NewReader(data))
	if err != nil || !msg.requiresUTF8 {
		t.Fatalf("folded UTF-8 was not detected: %v", err)
	}
	got, err := io.ReadAll(msg.reader)
	if err != nil || string(got) != data {
		t.Fatalf("folded source was modified: %q, %v", got, err)
	}
}
