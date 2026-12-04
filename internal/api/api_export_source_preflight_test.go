package api

import (
	"bytes"
	"net/http"
	"os"
	"path/filepath"
	"testing"

	"github.com/soulteary/owlmail/internal/types"
)

func TestStandaloneExportEnforcesSourceSizeBeforeWritingArchive(t *testing.T) {
	api, server, dir := setupTestAPI(t)
	t.Cleanup(func() { _ = server.Close() })
	if err := server.SaveEmailToStore("large", false, &types.Envelope{}, &types.Email{Subject: "large source"}); err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(dir, "large.eml")
	if err := os.WriteFile(path, []byte("Subject: large source\r\n\r\nbody"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.Truncate(path, maxExportBytes+1); err != nil {
		t.Fatal(err)
	}
	body := readStandaloneExport(t, api, "?ids=large", http.StatusRequestEntityTooLarge)
	if !bytes.Contains(body, []byte("Export source is limited")) {
		t.Fatalf("unexpected size limit response: %s", body)
	}
}

func TestStandaloneExportRejectsMissingSourcesAndInvalidFilters(t *testing.T) {
	api, server, _ := setupTestAPI(t)
	t.Cleanup(func() { _ = server.Close() })
	if err := server.SaveEmailToStore("missing", false, &types.Envelope{}, &types.Email{Subject: "missing source"}); err != nil {
		t.Fatal(err)
	}
	for _, test := range []struct{ query, message string }{
		{"?ids=missing", "No readable emails found to export"},
		{"?dateFrom=tomorrow", "dateFrom must use YYYY-MM-DD"},
		{"?dateTo=tomorrow", "dateTo must use YYYY-MM-DD"},
		{"?read=either", "read must be true or false"},
	} {
		body := readStandaloneExport(t, api, test.query, http.StatusBadRequest)
		if !bytes.Contains(body, []byte(test.message)) {
			t.Errorf("export %s = %s; want %q", test.query, body, test.message)
		}
	}
}
