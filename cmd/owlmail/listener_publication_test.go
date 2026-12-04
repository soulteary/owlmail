package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/api"
	"github.com/soulteary/owlmail/internal/config"
	"github.com/soulteary/owlmail/internal/mailserver"
)

func TestListenInfoPublicationRequiresReservedAndBoundListeners(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.SMTPPort, cfg.WebPort, cfg.MailDir = 0, 0, t.TempDir()
	cfg.ListenInfoFile = filepath.Join(cfg.MailDir, "listen.json")
	server, err := createMailServer(cfg)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = server.Close() })
	if err := publishListenInfo(cfg, server, nil); err == nil || !strings.Contains(err.Error(), "not reserved") {
		t.Fatalf("publication before reservation = %v", err)
	}
	release, err := prepareListenInfo(cfg.ListenInfoFile)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(release)
	if err := publishListenInfo(cfg, server, nil); err == nil || !strings.Contains(err.Error(), "SMTP listener has not bound") {
		t.Fatalf("publication before SMTP bind = %v", err)
	}
	startPublicationFixture(t, server)
	web := api.NewAPI(server, 0, "127.0.0.1")
	t.Cleanup(func() { _ = web.Close() })
	if err := publishListenInfo(cfg, server, web); err == nil || !strings.Contains(err.Error(), "HTTP listener has not bound") {
		t.Fatalf("publication before HTTP bind = %v", err)
	}
}

func TestListenInfoPublicationCleansTemporaryFileOnRenameError(t *testing.T) {
	cfg := config.DefaultConfig()
	cfg.SMTPPort, cfg.MailDir = 0, t.TempDir()
	cfg.DisableWeb, cfg.ListenInfoFile = true, filepath.Join(cfg.MailDir, "listener.json")
	server, err := createMailServer(cfg)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = server.Close() })
	startPublicationFixture(t, server)
	release, err := prepareListenInfo(cfg.ListenInfoFile)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(release)
	if err := os.Mkdir(cfg.ListenInfoFile, 0700); err != nil {
		t.Fatal(err)
	}
	if err := publishListenInfo(cfg, server, nil); err == nil || !strings.Contains(err.Error(), "publish listener information") {
		t.Fatalf("publication over a directory = %v", err)
	}
	matches, err := filepath.Glob(filepath.Join(cfg.MailDir, ".owlmail-listen-info-*"))
	if err != nil || len(matches) != 0 {
		t.Fatalf("temporary listener files = %v, error = %v", matches, err)
	}
}

func startPublicationFixture(t *testing.T, server *mailserver.MailServer) {
	t.Helper()
	ready, done := make(chan struct{}), make(chan error, 1)
	go func() { done <- server.ListenWithReady(func() { close(ready) }) }()
	select {
	case <-ready:
	case err := <-done:
		t.Fatalf("SMTP did not bind: %v", err)
	case <-time.After(5 * time.Second):
		t.Fatal("timed out waiting for SMTP bind")
	}
	t.Cleanup(func() {
		if err := server.Close(); err != nil {
			t.Error(err)
		}
		select {
		case err := <-done:
			if err != nil {
				t.Error(err)
			}
		case <-time.After(5 * time.Second):
			t.Error("timed out waiting for SMTP shutdown")
		}
	})
}
