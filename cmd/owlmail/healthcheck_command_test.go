package main

import (
	"net"
	"net/http"
	"net/http/httptest"
	"strconv"
	"strings"
	"testing"
)

func TestHealthcheckCommandUsesFlagConfigurationAndProbeMode(t *testing.T) {
	requests := make(chan string, 4)
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		requests <- r.URL.Path
		if r.URL.Path == "/mail/readyz" {
			w.WriteHeader(http.StatusServiceUnavailable)
			return
		}
		w.WriteHeader(http.StatusOK)
	}))
	defer srv.Close()
	host, port, err := net.SplitHostPort(srv.Listener.Addr().String())
	if err != nil {
		t.Fatal(err)
	}
	if _, err := strconv.Atoi(port); err != nil {
		t.Fatal(err)
	}
	flags := []string{"-web-ip", host, "-web", port, "-base-pathname", "/mail", "-mail-directory", t.TempDir()}
	if err := runHealthcheck(flags); err != nil {
		t.Fatalf("health probe: %v", err)
	}
	if got := <-requests; got != "/mail/healthz" {
		t.Fatalf("health probe path: %q", got)
	}
	if err := runHealthcheck(append([]string{"--ready"}, flags...)); err == nil || !strings.Contains(err.Error(), "HTTP 503") {
		t.Fatalf("readiness probe result: %v", err)
	}
	if got := <-requests; got != "/mail/readyz" {
		t.Fatalf("readiness probe path: %q", got)
	}
}

func TestHealthcheckCommandRejectsContainerOverridesAndBadOptions(t *testing.T) {
	for _, tc := range []struct {
		args []string
		want string
	}{
		{[]string{"--ready", "--container", "-web", "12345"}, "container probe cannot override"},
		{[]string{"--unrecognized-probe-option"}, "resolve healthcheck configuration"},
	} {
		if err := runHealthcheck(tc.args); err == nil || !strings.Contains(err.Error(), tc.want) {
			t.Fatalf("%v: got %v, expected %q", tc.args, err, tc.want)
		}
	}
}
