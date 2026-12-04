package maildev

import (
	"net/mail"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/types"
)

func TestMailDevFiltersUseJSONPathsAndExactValues(t *testing.T) {
	received := time.Date(2026, 3, 4, 5, 6, 7, 0, time.UTC)
	email := Email{
		Time: received, Size: 1024,
		To:      []Address{{Address: "one@example.test"}, {Address: "two@example.test"}},
		Headers: map[string]any{"x-fixture": []string{"first", "second"}},
	}
	cases := []struct {
		name, path, expected string
		match                bool
	}{
		{"indexed address", "to.1.address", "two@example.test", true},
		{"out of range", "to.2.address", "two@example.test", false},
		{"negative index", "to.-1.address", "one@example.test", false},
		{"any recipient", "to.address", "one@example.test", true},
		{"exact case", "to.address", "ONE@example.test", false},
		{"header list element", "headers.x-fixture.1", "second", true},
		{"missing header", "headers.x-absent", "", false},
		{"unavailable sent date", "date", "", false},
		{"timestamp", "time", received.String(), true},
		{"size", "size", "1024", true},
		{"cannot traverse scalar", "size.value", "1024", false},
		{"unexported timestamp field", "time.wall", "0", false},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			if got := MatchesFilters(email, map[string]string{tc.path: tc.expected}); got != tc.match {
				t.Fatalf("match for %s = %t, want %t", tc.path, got, tc.match)
			}
		})
	}
}

func TestMailDevEmailFallbacksPreserveLegacyPayload(t *testing.T) {
	source := &types.Email{
		ID: "message", Size: 2048, From: []*mail.Address{nil, {Address: "sender@example.test"}},
		Headers: map[string]any{
			"Date": "not a mail date", "Importance": []string{"LOW", "HIGH"}, "X-Omitted": 4,
		},
		Envelope:    &types.Envelope{CalculatedBCC: []string{"private@example.test"}},
		Attachments: []*types.Attachment{nil, {ContentID: "logo"}, {FileName: "notes.txt"}},
	}
	dto := FromEmail(source, t.TempDir())
	if dto.Date != nil || dto.Priority != "low" || dto.SizeHuman != "2 KB" {
		t.Fatalf("legacy metadata = %+v", dto)
	}
	if len(dto.From) != 1 || len(dto.CalculatedBCC) != 1 || dto.CalculatedBCC[0].Address != "private@example.test" {
		t.Fatalf("address projection = %+v", dto)
	}
	if len(dto.Attachments) != 2 || dto.Attachments[0].ContentDisposition != "inline" || dto.Attachments[1].ContentDisposition != "attachment" {
		t.Fatalf("attachment projection = %+v", dto.Attachments)
	}
	source.Headers["Importance"].([]string)[0] = "NORMAL"
	if got := dto.Headers["importance"].([]string)[0]; got != "LOW" {
		t.Fatalf("projected header mutated to %q", got)
	}
	if _, ok := dto.Headers["x-omitted"]; ok {
		t.Fatal("unsupported header type was copied")
	}
}
