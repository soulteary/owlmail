package main

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestReceiveLimitsRequestBodyBeforeSignatureProcessing(t *testing.T) {
	t.Setenv("OWLMAIL_WEBHOOK_SECRET", "fixture")
	req := httptest.NewRequest(http.MethodPost, "/", strings.NewReader(strings.Repeat("m", maxRequestBody+1)))
	res := httptest.NewRecorder()
	receive(res, req)
	if res.Code != http.StatusBadRequest || !strings.Contains(res.Body.String(), "too large or unreadable") {
		t.Fatalf("oversized body = HTTP %d, %s", res.Code, res.Body)
	}
}

func TestReceiveRejectsMalformedSignatureHeaders(t *testing.T) {
	t.Setenv("OWLMAIL_WEBHOOK_SECRET", "fixture")
	const timestamp = "2020-01-01T00:00:00Z"
	for _, tc := range []struct {
		name, signature, timestamp, nonce, message string
	}{
		{"missing nonce", "v2=00", timestamp, "", "timestamp and nonce are required"},
		{"invalid timestamp", "v2=00", "yesterday", "once", "outside the accepted window"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			req := httptest.NewRequest(http.MethodPost, "/", strings.NewReader("fixture"))
			req.Header.Set("X-OwlMail-Signature-V2", tc.signature)
			req.Header.Set("X-OwlMail-Timestamp", tc.timestamp)
			req.Header.Set("X-OwlMail-Nonce", tc.nonce)
			res := httptest.NewRecorder()
			receive(res, req)
			if res.Code != http.StatusUnauthorized || !strings.Contains(res.Body.String(), tc.message) {
				t.Fatalf("malformed headers = HTTP %d, %s", res.Code, res.Body)
			}
		})
	}
}

func TestVerifySignatureDistinguishesFormatEncodingAndVerification(t *testing.T) {
	now := time.Date(2026, time.January, 1, 0, 0, 0, 0, time.UTC)
	for _, tc := range []struct{ signature, want string }{
		{"v1=00", "invalid X-OwlMail-Signature-V2 format"},
		{"v2=xy", "invalid X-OwlMail-Signature-V2 encoding"},
		{"v2=00", "X-OwlMail-Signature-V2 verification failed"},
	} {
		ok, err := verifySignature(tc.signature, now.Format(time.RFC3339), "fixture-nonce", []byte("fixture"), "fixture-key", now, nil)
		if ok || err == nil || err.Error() != tc.want {
			t.Errorf("verifySignature(%q) = %t, %v", tc.signature, ok, err)
		}
	}
}
