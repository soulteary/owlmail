package main

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/mailserver"
)

func TestPrepareListenInfoRemovesReservationIfOldRecordCannotBeCleared(t *testing.T) {
	path := filepath.Join(t.TempDir(), "listen.json")
	if err := os.Mkdir(path, 0700); err != nil {
		t.Fatal(err)
	}
	child := filepath.Join(path, "existing")
	if err := os.WriteFile(child, []byte("preserve"), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := prepareListenInfo(path); err == nil || !strings.Contains(err.Error(), "clear old listener information") {
		t.Fatalf("reserve an occupied record = %v", err)
	}
	if _, err := os.Stat(path + ".lock"); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("failed reservation left a lock: %v", err)
	}
	if data, err := os.ReadFile(child); err != nil || string(data) != "preserve" {
		t.Fatalf("existing member changed: %q, %v", data, err)
	}
}

func TestReadListenInfoRejectsNonregularOversizedAndMalformedRecords(t *testing.T) {
	path := filepath.Join(t.TempDir(), "listen.json")
	if err := os.Mkdir(path, 0700); err != nil {
		t.Fatal(err)
	}
	checkListenRecordError(t, path, "private regular file")
	if err := os.Remove(path); err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct{ contents, want string }{
		{strings.Repeat(" ", maximumListenInfoBytes+1), "too large"},
		{"{", "parse listener information"},
		{"{}", "invalid listener information"},
	} {
		if err := os.WriteFile(path, []byte(tc.contents), 0600); err != nil {
			t.Fatal(err)
		}
		checkListenRecordError(t, path, tc.want)
	}
}

func checkListenRecordError(t *testing.T, path, want string) {
	t.Helper()
	if _, err := readListenInfo(path); err == nil || !strings.Contains(err.Error(), want) {
		t.Fatalf("read listener record = %v, want %q", err, want)
	}
}

func TestListenInfoCleanupPreservesRecordOwnedByAnotherReservation(t *testing.T) {
	path := filepath.Join(t.TempDir(), "listen.json")
	release, err := prepareListenInfo(path)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(release)
	info := listenInfo{
		Version: 1, PID: os.Getpid(), Owner: "replacement-owner", CreatedAt: time.Now(),
		SMTP: mailserver.ListenerAddress{Host: "127.0.0.1", Port: 2525}, DisableWeb: true,
	}
	data, err := json.Marshal(info)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, data, 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path+".lock", []byte(info.Owner), 0600); err != nil {
		t.Fatal(err)
	}
	release()
	got, err := readListenInfo(path)
	if err != nil || got.Owner != info.Owner || got.SMTP != info.SMTP {
		t.Fatalf("replacement owner lost its record: %+v, %v", got, err)
	}
}
