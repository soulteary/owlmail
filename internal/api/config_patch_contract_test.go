package api

import (
	"encoding/json"
	"net/http"
	"testing"

	"github.com/soulteary/owlmail/internal/outgoing"
)

func TestOutgoingPatchUpdatesPhaseTimeoutsAndClearsCredentials(t *testing.T) {
	api, server, _ := setupTestAPI(t)
	defer func() { _ = server.Close() }()
	current := &outgoing.OutgoingConfig{
		Host: "relay.example.test", Port: 587, TLSMode: outgoing.TLSModeSTARTTLS,
		User: "relay-fixture", Password: "fixture-password",
	}
	if err := server.SetOutgoingConfig(current); err != nil {
		t.Fatal(err)
	}
	expected := map[string]string{
		"connectTimeout": "2s", "tlsHandshakeTimeout": "3s", "authTimeout": "4s",
		"envelopeTimeout": "5s", "dataTimeout": "6s", "quitTimeout": "7s", "password": "",
	}
	raw, err := json.Marshal(expected)
	if err != nil {
		t.Fatal(err)
	}
	result := patchOutgoingFixture(t, api, raw)
	for name, want := range expected {
		if name == "password" {
			if _, exists := result[name]; exists {
				t.Fatal("outgoing response included password field")
			}
			continue
		}
		if got := result[name]; got != want {
			t.Errorf("%s = %v, want %s", name, got, want)
		}
	}
	got := server.GetOutgoingConfig()
	if got.User != "" || got.Password != "" || got.Host != current.Host || got.Port != current.Port {
		t.Fatalf("patch changed endpoint or did not clear credentials, user=%q host=%q port=%d", got.User, got.Host, got.Port)
	}
}

func TestOutgoingPatchRejectsInvalidTimeoutWithoutReplacingActiveConfig(t *testing.T) {
	api, server, _ := setupTestAPI(t)
	defer func() { _ = server.Close() }()
	current := &outgoing.OutgoingConfig{Host: "relay.example.test", Port: 587, ConnectTimeout: "3s"}
	if err := server.SetOutgoingConfig(current); err != nil {
		t.Fatal(err)
	}
	resp := compatRequest(t, api, http.MethodPatch, "/api/v1/settings/outgoing", []byte(`{"connectTimeout":"not-a-duration","port":2525}`), "application/json")
	defer func() { _ = resp.Body.Close() }()
	if resp.StatusCode != http.StatusBadRequest {
		t.Fatalf("invalid timeout response = %d", resp.StatusCode)
	}
	got := server.GetOutgoingConfig()
	if got.ConnectTimeout != current.ConnectTimeout || got.Port != current.Port {
		t.Fatalf("invalid patch changed timeout/port: %q/%d", got.ConnectTimeout, got.Port)
	}
}

func TestOutgoingPatchReportsClosedRelayAsUnavailable(t *testing.T) {
	api, server, _ := setupTestAPI(t)
	if err := server.Close(); err != nil {
		t.Fatal(err)
	}
	resp := compatRequest(t, api, http.MethodPatch, "/api/v1/settings/outgoing", []byte(`{"host":"relay.example.test","port":2525}`), "application/json")
	defer func() { _ = resp.Body.Close() }()
	var response map[string]any
	if err := json.NewDecoder(resp.Body).Decode(&response); err != nil {
		t.Fatal(err)
	}
	if resp.StatusCode != http.StatusServiceUnavailable || response["code"] != ErrorCodeConfigUpdateFailed {
		t.Fatalf("unavailable config status = %d, response = %v", resp.StatusCode, response)
	}
}

func patchOutgoingFixture(t *testing.T, api *API, payload []byte) map[string]any {
	t.Helper()
	resp := compatRequest(t, api, http.MethodPatch, "/api/v1/settings/outgoing", payload, "application/json")
	var body struct {
		Config map[string]any `json:"config"`
	}
	decodeCompatJSON(t, resp, &body)
	if body.Config == nil {
		t.Fatal("missing outgoing configuration")
	}
	return body.Config
}
