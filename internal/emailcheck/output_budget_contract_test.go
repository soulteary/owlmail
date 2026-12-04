package emailcheck

import (
	"slices"
	"strings"
	"testing"

	"github.com/soulteary/owlmail/internal/types"
)

func TestInspectionRejectsNegativeAttachmentCount(t *testing.T) {
	negative := -1
	report, err := Inspect(&types.Email{}, Request{AttachmentCount: &negative})
	if err == nil || !strings.Contains(err.Error(), "cannot be negative") || len(report.Checks) != 0 {
		t.Fatalf("negative attachment count = %+v, %v", report.Checks, err)
	}
}

func TestExtractionKeepsEarlierValuesWhenNextValueExceedsRemainingBudget(t *testing.T) {
	text := strings.Repeat("a", maxExtractionBytes*3/4)
	email := &types.Email{Text: text, HTML: strings.Repeat("b", maxExtractionBytes/2), Subject: "id-42"}
	report, err := Inspect(email, Request{Extract: []Extraction{
		{Name: "text", Source: "text", Pattern: "a+"},
		{Name: "html", Source: "html", Pattern: "b+"},
		{Name: "subject", Source: "subject", Pattern: `id-(\d+)`},
	}})
	if err != nil {
		t.Fatal(err)
	}
	if !report.ExtractionsTruncated || !slices.Equal(report.Extractions["text"], []string{text}) || len(report.Extractions["html"]) != 0 ||
		!slices.Equal(report.Extractions["subject"], []string{"42"}) {
		t.Fatalf("extraction budget did not retain complete fitting matches: text=%d html=%d subject=%v truncated=%t",
			len(report.Extractions["text"]), len(report.Extractions["html"]), report.Extractions["subject"], report.ExtractionsTruncated)
	}
}

func TestEmptyAndUnparseableNonWebLinksDoNotAffectHostAssertions(t *testing.T) {
	email := &types.Email{HTML: `<a href="">empty</a><a href="mailto://[">invalid address link</a><a href="https://mail.example.test/start">valid</a>`}
	report, err := Inspect(email, Request{AllowedLinkHosts: []string{"mail.example.test"}})
	if err != nil || !report.Passed || len(report.Links) != 1 || report.Links[0].Host != "mail.example.test" {
		t.Fatalf("link inspection = %+v, %v", report, err)
	}
}
