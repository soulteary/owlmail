package mailserver

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

type customStorageReader func([]byte) (int, error)

func (read customStorageReader) Read(p []byte) (int, error) { return read(p) }

func TestMailStoragePreservesAttachmentDestinationOccupiedDuringRead(t *testing.T) {
	server := storageAccountingServer(t)
	const id = "attachment-destination"
	dest := filepath.Join(server.mailDir, id)
	data := strings.NewReader(migrationTestMIME)
	received := false
	reader := customStorageReader(func(p []byte) (int, error) {
		if !received {
			received = true
			if err := os.Mkdir(dest, 0700); err != nil {
				return 0, err
			}
			if err := os.WriteFile(filepath.Join(dest, "original"), []byte("existing attachment"), 0600); err != nil {
				return 0, err
			}
		}
		return data.Read(p)
	})
	err := server.storeIncomingEmail(id, reader, nil)
	if err == nil || !strings.Contains(err.Error(), "commit attachments") {
		t.Fatalf("store with occupied attachment destination = %v", err)
	}
	if data, err := os.ReadFile(filepath.Join(dest, "original")); err != nil || string(data) != "existing attachment" {
		t.Fatalf("original attachment = %q, %v", data, err)
	}
	if _, err := os.Stat(filepath.Join(server.mailDir, id+".eml")); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("failed attachment publication left accepted mail: %v", err)
	}
	if _, err := server.GetEmail(id); !errors.Is(err, ErrEmailNotFound) {
		t.Fatalf("failed attachment publication changed runtime state: %v", err)
	}
}

func TestMailStoragePreservesEmailDestinationOccupiedDuringRead(t *testing.T) {
	server := storageAccountingServer(t)
	const id = "mail-destination"
	dest := filepath.Join(server.mailDir, id+".eml")
	data := strings.NewReader(migrationTestMIME)
	received := false
	reader := customStorageReader(func(p []byte) (int, error) {
		if !received {
			received = true
			if err := os.Mkdir(dest, 0700); err != nil {
				return 0, err
			}
		}
		return data.Read(p)
	})
	err := server.storeIncomingEmail(id, reader, nil)
	if err == nil || !strings.Contains(err.Error(), "commit email") {
		t.Fatalf("store with occupied mail destination = %v", err)
	}
	if info, err := os.Stat(dest); err != nil || !info.IsDir() {
		t.Fatalf("existing destination = %v, %v", info, err)
	}
	if _, err := os.Stat(filepath.Join(server.mailDir, id)); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("failed mail publication left committed attachments: %v", err)
	}
	if _, err := server.GetEmail(id); !errors.Is(err, ErrEmailNotFound) {
		t.Fatalf("failed mail publication changed runtime state: %v", err)
	}
}
