package mailserver

import (
	"errors"
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

type interruptedStorageReader struct{}

func (interruptedStorageReader) Read([]byte) (int, error) { return 0, io.ErrUnexpectedEOF }

func TestIncomingStorageCleansStagingWhenSourceReaderFails(t *testing.T) {
	server := storageAccountingServer(t)
	const id = "interrupted-message"
	input := io.MultiReader(strings.NewReader("Subject: partial\r\n\r\n"), interruptedStorageReader{})
	err := server.storeIncomingEmail(id, input, nil)
	if !errors.Is(err, io.ErrUnexpectedEOF) || !strings.Contains(err.Error(), "write temporary email") {
		t.Fatalf("interrupted storage returned %v", err)
	}
	assertNoIncomingArtifacts(t, server, id)
	if err := server.storeIncomingEmail(id, strings.NewReader("Subject: retry\r\n\r\ncomplete"), nil); err != nil {
		t.Fatalf("retry after input failure returned %v", err)
	}
	if mail, err := server.GetEmail(id); err != nil || mail.Subject != "retry" {
		t.Fatalf("retry published %+v, %v", mail, err)
	}
}

func assertNoIncomingArtifacts(t *testing.T, server *MailServer, id string) {
	t.Helper()
	for _, path := range []string{filepath.Join(server.mailDir, id+".eml"), server.metadataPath(id), rollbackFencePath(server.mailDir, id)} {
		if _, err := os.Stat(path); !errors.Is(err, os.ErrNotExist) {
			t.Fatalf("failed delivery published %s: %v", path, err)
		}
	}
	matches, err := filepath.Glob(filepath.Join(server.mailDir, storageTempPrefix+id+"-*"))
	if err != nil || len(matches) != 0 {
		t.Fatalf("failed delivery retained staging: %v, %v", matches, err)
	}
}
