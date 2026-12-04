package api

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/gorilla/websocket"
)

func TestBroadcastRemovesFailedConnectionButStillDeliversToOtherClients(t *testing.T) {
	failed, _ := broadcastPeer(t)
	healthy, reader := broadcastPeer(t)
	if err := failed.Close(); err != nil {
		t.Fatal(err)
	}
	api := &API{wsClients: map[*websocket.Conn]*sync.Mutex{failed: {}, healthy: {}}}
	api.broadcastMessage(map[string]string{"type": "updated", "id": "fixture"})
	if _, retained := api.wsClients[failed]; retained || len(api.wsClients) != 1 {
		t.Fatalf("failed broadcast client still registered: %d clients", len(api.wsClients))
	}
	if err := reader.SetReadDeadline(time.Now().Add(3 * time.Second)); err != nil {
		t.Fatal(err)
	}
	var message map[string]string
	if err := reader.ReadJSON(&message); err != nil {
		t.Fatalf("healthy client failed to receive broadcast: %v", err)
	}
	if message["type"] != "updated" || message["id"] != "fixture" {
		t.Fatalf("healthy client received %v", message)
	}
}

func broadcastPeer(t *testing.T) (*websocket.Conn, *websocket.Conn) {
	t.Helper()
	upgrader := websocket.Upgrader{}
	type result struct {
		connection *websocket.Conn
		err        error
	}
	accepted := make(chan result, 1)
	receiver := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		conn, err := upgrader.Upgrade(w, r, nil)
		accepted <- result{conn, err}
	}))
	t.Cleanup(receiver.Close)
	client, _, err := websocket.DefaultDialer.DialContext(t.Context(), "ws"+strings.TrimPrefix(receiver.URL, "http"), nil)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = client.Close() })
	select {
	case result := <-accepted:
		if result.err != nil {
			t.Fatal(result.err)
		}
		t.Cleanup(func() { _ = result.connection.Close() })
		return result.connection, client
	case <-time.After(3 * time.Second):
		t.Fatal("WebSocket handshake did not complete")
		return nil, nil
	}
}
