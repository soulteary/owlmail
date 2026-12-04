package api

import (
	"net/http"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/types"
)

func TestMailDevDeletionKeepsAnActiveRelaySource(t *testing.T) {
	api, server, directory := setupTestAPI(t)
	defer func() { _ = server.Close() }()
	api.SetMailDevRESTCompat(true)
	for _, id := range []string{"leased", "other"} {
		writeCompatFixture(t, server, directory, &types.Email{ID: id, Subject: id, Time: time.Now()}, &types.Envelope{}, nil)
	}
	_, release, err := server.AcquireEmailSource("leased")
	if err != nil {
		t.Fatal(err)
	}
	defer release()
	for _, tc := range []struct {
		method, path, body, message string
	}{
		{http.MethodDelete, "/api/email/leased", "", "Email has a pending relay job"},
		{http.MethodPost, "/api/email/delete", `{"ids":["leased","other"]}`, "Email has a pending relay job"},
		{http.MethodDelete, "/api/email/all", "", "An email has a pending relay job"},
	} {
		response := compatRequest(t, api, tc.method, tc.path, []byte(tc.body), "application/json")
		assertMailDevError(t, response, http.StatusConflict, tc.message)
	}
	if _, err := server.GetEmail("leased"); err != nil {
		t.Fatal(err)
	}
	release()
	var deleted bool
	decodeCompatJSON(t, compatRequest(t, api, http.MethodDelete, "/api/email/leased", nil, ""), &deleted)
	if !deleted {
		t.Fatal("released message was not deleted")
	}
	if _, err := server.GetEmail("leased"); err == nil {
		t.Fatal("released message is still visible")
	}
}

func TestMailDevAttachmentDistinguishesMissingMessageMetadataAndFile(t *testing.T) {
	api, server, directory := setupTestAPI(t)
	defer func() { _ = server.Close() }()
	api.SetMailDevRESTCompat(true)
	writeCompatFixture(t, server, directory, &types.Email{ID: "plain", Subject: "plain", Time: time.Now()}, &types.Envelope{}, nil)
	writeCompatFixture(t, server, directory, &types.Email{
		ID: "attached", Subject: "with attachment", Time: time.Now(),
		Attachments: []*types.Attachment{{FileName: "document.txt", GeneratedFileName: "safe.txt", Size: 7}},
	}, &types.Envelope{}, []byte("content"))
	if err := os.Remove(filepath.Join(directory, "attached", "safe.txt")); err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct{ path, message string }{
		{"/api/email/missing/attachment/safe.txt", "Email was not found"},
		{"/api/email/plain/attachment/safe.txt", "Email has no attachments"},
		{"/api/email/attached/attachment/wrong.txt", "Attachment not found"},
	} {
		assertMailDevError(t, compatRequest(t, api, http.MethodGet, tc.path, nil, ""), http.StatusNotFound, tc.message)
	}
	resp := compatRequest(t, api, http.MethodGet, "/api/email/attached/attachment/safe.txt", nil, "")
	defer func() { _ = resp.Body.Close() }()
	if resp.StatusCode != http.StatusNotFound {
		t.Fatalf("unavailable attachment status = %d", resp.StatusCode)
	}
}
