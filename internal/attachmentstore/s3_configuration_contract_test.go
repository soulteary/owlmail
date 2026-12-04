package attachmentstore

import (
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"
)

func TestS3AttachmentConstructorUsesConfiguredLocalEndpoint(t *testing.T) {
	dir := t.TempDir()
	t.Setenv("AWS_CONFIG_FILE", filepath.Join(dir, "missing-config"))
	t.Setenv("AWS_SHARED_CREDENTIALS_FILE", filepath.Join(dir, "missing-credentials"))
	t.Setenv("AWS_PROFILE", "")
	requests := make(chan string, 2)
	endpoint := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		requests <- r.Method + " " + r.URL.Path
		if r.Header.Get("X-Amz-Security-Token") != "fixture-token" {
			w.WriteHeader(http.StatusForbidden)
			return
		}
		w.WriteHeader(http.StatusOK)
	}))
	defer endpoint.Close()
	store, err := NewS3(t.Context(), S3Config{
		Region: "fixture-region-1", Bucket: "test-bucket", Endpoint: endpoint.URL,
		AccessKeyID: "fixture-key", SecretAccessKey: "fixture-secret",
		SessionToken: "fixture-token", UsePathStyle: true,
	})
	if err != nil {
		t.Fatal(err)
	}
	if err := store.CheckHealth(t.Context()); err != nil {
		t.Fatal(err)
	}
	select {
	case request := <-requests:
		if request != "HEAD /test-bucket" && request != "HEAD /test-bucket/" {
			t.Fatalf("health check request = %q", request)
		}
	default:
		t.Fatal("no request reached the configured endpoint")
	}
	if len(requests) != 0 {
		t.Fatal("successful HEAD unexpectedly fell back to listing")
	}
}

func TestS3AttachmentConstructorRequiresCredentialsForSessionToken(t *testing.T) {
	config := S3Config{Region: "fixture", Bucket: "fixture", SessionToken: "fixture-token"}
	store, err := NewS3(t.Context(), config)
	if store != nil || err == nil || !strings.Contains(err.Error(), "session token requires static access key") {
		t.Fatalf("invalid session token settings returned %v, %v", store, err)
	}
}
