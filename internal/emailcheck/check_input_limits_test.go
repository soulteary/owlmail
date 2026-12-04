package emailcheck

import (
	"strings"
	"testing"

	"github.com/soulteary/owlmail/internal/types"
)

func TestInspectionRejectsOversizedSelectorsAndInvalidSources(t *testing.T) {
	content := &types.Email{Subject: "Fixture code 42", Text: "plain text", HTML: "<p>Fixture</p>"}
	negative := int64(-1)
	for _, tc := range []struct {
		name, want string
		email      *types.Email
		request    Request
	}{
		{"missing email", "email is nil", nil, Request{}},
		{"body limit", "must not exceed 2 MiB", &types.Email{HTML: strings.Repeat("a", maxBodyBytes+1)}, Request{}},
		{"selector count", "at most 100 selectors", content, Request{TextContains: make([]string, 101)}},
		{"long subject assertion", "cannot exceed 1024 bytes", content, Request{SubjectContains: []string{strings.Repeat("a", 1025)}}},
		{"long text assertion", "cannot exceed 1024 bytes", content, Request{TextContains: []string{strings.Repeat("a", 1025)}}},
		{"negative size", "invalid attachment expectation", content, Request{Attachments: []AttachmentExpectation{{Filename: "fixture.txt", MaxBytes: &negative}}}},
		{"missing extraction pattern", "extraction requires a name", content, Request{Extract: []Extraction{{Name: "fixture"}}}},
		{"wrong extraction source", "must be text, subject, or html", content, Request{Extract: []Extraction{{Name: "fixture", Pattern: "fixture", Source: "headers"}}}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if _, err := Inspect(tc.email, tc.request); err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("Inspect() returned %v, want %q", err, tc.want)
			}
		})
	}
}

func TestInspectionExtractsSubjectAndHTMLWithoutCrossingSources(t *testing.T) {
	email := &types.Email{Subject: "Order 417", Text: "Order 999", HTML: "<p>Receipt: TX-123</p>"}
	result, err := Inspect(email, Request{Extract: []Extraction{
		{Name: "order", Source: "subject", Pattern: "Order ([0-9]+)"},
		{Name: "receipt", Source: "html", Pattern: "Receipt: ([A-Z]+-[0-9]+)"},
	}})
	if err != nil {
		t.Fatal(err)
	}
	if order := result.Extractions["order"]; len(order) != 1 || order[0] != "417" {
		t.Fatalf("subject extraction = %v", order)
	}
	if receipt := result.Extractions["receipt"]; len(receipt) != 1 || receipt[0] != "TX-123" {
		t.Fatalf("HTML extraction = %v", receipt)
	}
}
