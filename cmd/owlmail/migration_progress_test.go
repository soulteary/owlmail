package main

import (
	"bytes"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"net/smtp"
	"strconv"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/config"
)

func TestAttachmentMigrationReportsRetryAndVerifiedResult(t *testing.T) {
	directory := seedMigrationMailbox(t)
	t.Setenv("AWS_ACCESS_KEY_ID", "fixture")
	t.Setenv("AWS_SECRET_ACCESS_KEY", "fixture")
	t.Setenv("AWS_SESSION_TOKEN", "")
	t.Setenv("AWS_EC2_METADATA_DISABLED", "true")
	var puts, gets atomic.Int32
	const attachment = "saved attachment"
	store := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if !strings.HasPrefix(r.URL.Path, "/owlmail-test/") {
			t.Errorf("unexpected bucket path %q", r.URL.Path)
			http.NotFound(w, r)
			return
		}
		switch r.Method {
		case http.MethodPut:
			if _, err := io.Copy(io.Discard, r.Body); err != nil {
				t.Error(err)
			}
			if puts.Add(1) == 1 {
				w.Header().Set("Content-Type", "application/xml")
				w.WriteHeader(http.StatusBadRequest)
				_, _ = io.WriteString(w, "<Error><Code>InvalidRequest</Code><Message>fixture upload rejection</Message></Error>")
			}
		case http.MethodGet:
			gets.Add(1)
			w.Header().Set("Content-Length", strconv.Itoa(len(attachment)))
			_, _ = io.WriteString(w, attachment)
		default:
			t.Errorf("unexpected S3 operation %s", r.Method)
			w.WriteHeader(http.StatusMethodNotAllowed)
		}
	}))
	defer store.Close()
	var output bytes.Buffer
	err := runAttachmentMigration(t.Context(), []string{
		"-s3-enabled", "-s3-use-path-style", "-s3-region", "us-east-1",
		"-s3-bucket", "owlmail-test", "-s3-endpoint", store.URL,
		"-mail-directory", directory, "-retries", "1", "-migration-retry-delay", "0s",
	}, &output, io.Discard)
	if err != nil {
		t.Fatalf("migration failed: %v, output %s", err, output.String())
	}
	for _, want := range []string{"retrying ", "attempt=1 error=", "verified ", `"uploaded":1`, `"verified":1`, `"retryAttempts":1`, `"failed":0`} {
		if !strings.Contains(output.String(), want) {
			t.Errorf("migration output lacks %q: %s", want, output.String())
		}
	}
	if puts.Load() != 2 || gets.Load() != 1 {
		t.Fatalf("S3 operation counts = %d PUT, %d GET", puts.Load(), gets.Load())
	}
}

func seedMigrationMailbox(t *testing.T) string {
	t.Helper()
	cfg := config.DefaultConfig()
	cfg.SMTPHost, cfg.SMTPPort, cfg.MailDir = "127.0.0.1", 0, t.TempDir()
	server, err := createMailServer(cfg)
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = server.Close() }()
	ready, done := make(chan struct{}), make(chan error, 1)
	go func() { done <- server.ListenWithReady(func() { close(ready) }) }()
	select {
	case <-ready:
	case err := <-done:
		t.Fatalf("fixture SMTP did not listen: %v", err)
	case <-time.After(5 * time.Second):
		t.Fatal("fixture SMTP did not start")
	}
	message := strings.Join([]string{
		"From: alice@example.test", "To: bob@example.test", "Subject: migration fixture",
		"MIME-Version: 1.0", "Content-Type: multipart/mixed; boundary=fixture", "",
		"--fixture", "Content-Type: text/plain", "", "fixture message",
		"--fixture", "Content-Type: application/octet-stream", "Content-Disposition: attachment; filename=fixture.txt",
		"Content-Transfer-Encoding: base64", "", "c2F2ZWQgYXR0YWNobWVudA==", "--fixture--", "",
	}, "\r\n")
	addr := net.JoinHostPort(cfg.SMTPHost, strconv.Itoa(server.GetPort()))
	if err := smtp.SendMail(addr, nil, "alice@example.test", []string{"bob@example.test"}, []byte(message)); err != nil {
		t.Fatal(err)
	}
	if err := server.Close(); err != nil {
		t.Fatal(err)
	}
	select {
	case err := <-done:
		if err != nil {
			t.Fatalf("fixture SMTP shutdown: %v", err)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("fixture SMTP did not stop")
	}
	return cfg.MailDir
}
