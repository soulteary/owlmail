package api

import (
	"archive/zip"
	"bytes"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/gofiber/fiber/v3"
	"github.com/soulteary/owlmail/internal/types"
)

func TestExportCoalescesIDsAndRejectsOversizedIDList(t *testing.T) {
	api, server, dir := setupTestAPI(t)
	t.Cleanup(func() { _ = server.Close() })
	for _, id := range []string{"alpha", "bravo"} {
		email := &types.Email{ID: id, Subject: "mail " + id}
		if err := server.SaveEmailToStore(id, false, &types.Envelope{}, email); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(filepath.Join(dir, id+".eml"), []byte("Subject: mail "+id+"\r\n\r\nfixture"), 0600); err != nil {
			t.Fatal(err)
		}
	}
	duplicate := readStandaloneExport(t, api, "?ids=alpha,bravo,%20alpha%20", http.StatusOK)
	archive, err := zip.NewReader(bytes.NewReader(duplicate), int64(len(duplicate)))
	if err != nil {
		t.Fatal(err)
	}
	if len(archive.File) != 2 || !strings.HasPrefix(archive.File[0].Name, "alpha_") || !strings.HasPrefix(archive.File[1].Name, "bravo_") {
		t.Fatalf("export did not preserve distinct input IDs: %+v", archive.File)
	}
	tooMany := readStandaloneExport(t, api, "?ids="+strings.Repeat("a,", maxExportMessages)+"a", http.StatusRequestEntityTooLarge)
	if !bytes.Contains(tooMany, []byte("Export is limited")) {
		t.Fatalf("id limit response = %s", tooMany)
	}
}

func TestMultiuserExportRefusesSizeLimitBeforeReturningArchive(t *testing.T) {
	f := newMultiFixture(t)
	f.mail(t, "alice", "small")
	f.mail(t, "alice", "large")
	if err := os.Truncate(filepath.Join(f.dir, "large.eml"), maxExportBytes); err != nil {
		t.Fatal(err)
	}
	response := f.request(t, "alice", http.MethodGet, "/api/v1/emails/export?ids=small,large", "")
	if response.StatusCode != http.StatusRequestEntityTooLarge || response.Header.Get("Content-Disposition") != "" {
		t.Fatalf("oversized export returned %d, headers=%v", response.StatusCode, response.Header)
	}
	response = f.request(t, "alice", http.MethodGet, "/api/v1/emails/export?ids=small", "")
	if response.StatusCode != http.StatusOK || response.Header.Get("Content-Type") != "application/zip" {
		t.Fatalf("subsequent small export returned %d, headers=%v", response.StatusCode, response.Header)
	}
}

func readStandaloneExport(t *testing.T, api *API, query string, want int) []byte {
	t.Helper()
	req := httptest.NewRequest(http.MethodGet, "/api/v1/emails/export"+query, nil)
	resp, err := api.app.Test(req, fiber.TestConfig{Timeout: 5 * time.Second, FailOnTimeout: true})
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = resp.Body.Close() }()
	body, err := io.ReadAll(resp.Body)
	if err != nil || resp.StatusCode != want {
		t.Fatalf("export %s returned %d %s, want %d: %v", query, resp.StatusCode, body, want, err)
	}
	return body
}
