package main

import (
	"bytes"
	"net"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/soulteary/owlmail/internal/sendmail"
)

func TestSubcommandHelpUsesCommandOutput(t *testing.T) {
	for _, tc := range []struct {
		name, usage string
		stdout      bool
	}{
		{"doctor", "Usage: owlmail doctor", false},
		{"check-relay-rules", "Usage: owlmail check-relay-rules", false},
		{"sendmail", "Usage: owlmail sendmail", true},
		{"recipient-route", "identity-namespace", false},
		{"migrate-mailbox", "standalone-to-multiuser", false},
		{"migrate-attachments", "migration-attempt-timeout", false},
		{"mcp-stdio", "mail-directory", false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			var stdout, stderr bytes.Buffer
			code, handled := runSubcommand([]string{tc.name, "-h"}, nil, &stdout, &stderr)
			if !handled || code != 0 {
				t.Fatalf("help code = %d, handled = %v", code, handled)
			}
			got, other := stderr.String(), stdout.String()
			if tc.stdout {
				got, other = other, got
			}
			if !strings.Contains(got, tc.usage) || other != "" {
				t.Fatalf("help output: stdout = %q, stderr = %q", &stdout, &stderr)
			}
		})
	}
}

func TestSubcommandReturnsFailureStatus(t *testing.T) {
	for _, tc := range []struct {
		args []string
		code int
		want string
	}{
		{[]string{"doctor", "-unknown"}, 1, "configuration"},
		{[]string{"sendmail", "--unknown"}, sendmail.ExitUsage, "unknown"},
		{[]string{"recipient-route", "-apply"}, 1, "Recipient route operation failed"},
		{[]string{"migrate-mailbox"}, 1, "Mailbox migration failed"},
		{[]string{"migrate-attachments", "-unknown"}, 1, "Attachment migration failed"},
		{[]string{"mcp-stdio", "-unknown"}, 1, "MCP stdio bridge failed"},
		{[]string{"healthcheck", "--container", "-web", "12345"}, 1, "container probe cannot override"},
	} {
		t.Run(tc.args[0], func(t *testing.T) {
			var stdout, stderr bytes.Buffer
			if code, handled := runSubcommand(tc.args, nil, &stdout, &stderr); !handled || code != tc.code {
				t.Fatalf("code = %d, handled = %v, want %d", code, handled, tc.code)
			}
			if !strings.Contains(stdout.String()+stderr.String(), tc.want) {
				t.Fatalf("stdout = %q, stderr = %q, want %q", &stdout, &stderr, tc.want)
			}
		})
	}
}

func TestDispatcherHealthcheckProbesConfiguredListener(t *testing.T) {
	var path string
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		path = r.URL.Path
		w.WriteHeader(http.StatusOK)
	}))
	defer server.Close()
	host, port, err := net.SplitHostPort(server.Listener.Addr().String())
	if err != nil {
		t.Fatal(err)
	}
	var stdout, stderr bytes.Buffer
	args := []string{"healthcheck", "--ready", "-web-ip", host, "-web", port, "-base-pathname", "/inbox", "-mail-directory", t.TempDir()}
	if code, handled := runSubcommand(args, nil, &stdout, &stderr); !handled || code != 0 {
		t.Fatalf("dispatch result: code = %d, handled = %v, stderr = %q", code, handled, &stderr)
	}
	server.Close()
	if path != "/inbox/readyz" {
		t.Fatalf("probe path = %q", path)
	}
	if stdout.Len() != 0 || stderr.Len() != 0 {
		t.Fatalf("successful probe produced stdout = %q, stderr = %q", &stdout, &stderr)
	}
}

func TestDispatcherLeavesServerArgumentsForConfiguration(t *testing.T) {
	for _, args := range [][]string{nil, {"--help"}, {"-web", "0"}} {
		var output bytes.Buffer
		if code, handled := runSubcommand(args, nil, &output, &output); handled || code != 0 || output.Len() != 0 {
			t.Fatalf("dispatch(%v) = %d, %t, output %q", args, code, handled, &output)
		}
	}
}
