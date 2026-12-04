package mcpserver

import (
	"strings"
	"testing"
	"time"
)

func TestMailWaitValidationDoesNotReserveWaiterSlots(t *testing.T) {
	mailbox := newTestMailbox(t)
	service := newTestService(t, mailbox, time.Minute)
	for _, tc := range []struct {
		name string
		in   waitForEmailInput
		want string
	}{
		{"oversized subject", waitForEmailInput{Subject: strings.Repeat("x", maximumWaitFilterBytes+1), TimeoutSeconds: 1}, "subject filter cannot exceed"},
		{"oversized recipient", waitForEmailInput{Recipient: strings.Repeat("x", 1025), TimeoutSeconds: 1}, "delivery filters cannot exceed"},
		{"invalid cursor", waitForEmailInput{After: "invalid-cursor", TimeoutSeconds: 1}, "cursor"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			out, err := service.waitForEmail(t.Context(), nil, tc.in)
			if err == nil || !strings.Contains(strings.ToLower(err.Error()), tc.want) || out.Matched || out.Email != nil {
				t.Fatalf("invalid wait returned %+v, %v", out, err)
			}
			if n := service.waiters.count(); n != 0 {
				t.Fatalf("invalid wait left %d active slots", n)
			}
		})
	}
}
