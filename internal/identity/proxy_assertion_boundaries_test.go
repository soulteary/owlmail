package identity

import (
	"errors"
	"net/http"
	"strings"
	"testing"
)

func TestProxyRejectsMisconfiguredAssertionBoundary(t *testing.T) {
	for _, test := range []struct {
		name, namespace, subject, email, verified string
		peers                                     []string
		want                                      string
	}{
		{"missing namespace", "", "X-User", "X-Email", "X-Verified", []string{"127.0.0.1/32"}, "namespace and trusted proxies required"},
		{"missing CIDRs", "main", "X-User", "X-Email", "X-Verified", nil, "namespace and trusted proxies required"},
		{"duplicate header", "main", "X-User", "x-user", "X-Verified", []string{"127.0.0.1/32"}, "distinct identity headers required"},
		{"invalid header", "main", "X User", "X-Email", "X-Verified", []string{"127.0.0.1/32"}, "invalid identity header"},
		{"unqualified address", "main", "X-User", "X-Email", "X-Verified", []string{"127.0.0.1"}, "must be CIDR prefixes"},
		{"unrestricted IPv6", "main", "X-User", "X-Email", "X-Verified", []string{"::/0"}, "unrestricted proxy trust"},
	} {
		t.Run(test.name, func(t *testing.T) {
			proxy, err := NewProxy(test.namespace, test.peers, test.subject, test.email, test.verified)
			if proxy != nil || err == nil || !strings.Contains(err.Error(), test.want) {
				t.Fatalf("NewProxy = %v, %v, want %q", proxy, err, test.want)
			}
		})
	}
}

func TestProxyRejectsAmbiguousEmailEvidence(t *testing.T) {
	proxy, err := NewProxy("main", []string{"127.0.0.1/32"}, "X-User", "X-Email", "X-Verified")
	if err != nil {
		t.Fatal(err)
	}

	for _, test := range []struct {
		name string
		peer string
		h    http.Header
	}{
		{"invalid peer", "localhost:12", http.Header{"X-User": {"user"}}},
		{"control in subject", "127.0.0.1:12", http.Header{"X-User": {"user\x01id"}}},
		{"oversize email", "127.0.0.1:12", http.Header{"X-User": {"user"}, "X-Email": {strings.Repeat("a", 255)}}},
		{"duplicate email", "127.0.0.1:12", http.Header{"X-User": {"user"}, "X-Email": {"a@example.com"}, "x-email": {"a@example.com"}}},
		{"duplicate verification", "127.0.0.1:12", http.Header{"X-User": {"user"}, "X-Email": {"a@example.com"}, "X-Verified": {"true", "false"}}},
	} {
		t.Run(test.name, func(t *testing.T) {
			if got, err := proxy.Verify(test.peer, test.h); got != (Assertion{}) || !errors.Is(err, ErrUntrusted) {
				t.Fatalf("Verify = %+v, %v; want empty assertion and ErrUntrusted", got, err)
			}
		})
	}
}

func TestProxyAcceptsMappedPeerWithoutAssertingVerification(t *testing.T) {
	proxy, err := NewProxy("main", []string{" 127.0.0.5/24 "}, "X-User", "X-Email", "X-Verified")
	if err != nil {
		t.Fatal(err)
	}
	h := http.Header{"X-User": {"user"}, "X-Email": {"a@example.com"}, "X-Verified": {"false"}}
	got, err := proxy.Verify("[::ffff:127.0.0.1]:12", h)
	want := Assertion{Namespace: "main", Subject: "user", Email: "a@example.com"}
	if got != want || err != nil {
		t.Fatalf("Verify = %+v, %v; want %+v", got, err, want)
	}
}
