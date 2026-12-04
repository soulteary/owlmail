package main

import (
	"bytes"
	"context"
	"errors"
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/soulteary/owlmail/internal/common"
)

func TestMCPStdioStartsWhenSingleMailboxEntryCannotBeRead(t *testing.T) {
	loggerEventTestMu.Lock()
	defer loggerEventTestMu.Unlock()
	directory := t.TempDir()
	// The filename is invalid, so the read-only refresh must skip this entry
	// without rewriting or quarantining the source.
	path := filepath.Join(directory, "not a valid mail id.eml")
	raw := []byte("Subject: fixture\r\n\r\nbody")
	if err := os.WriteFile(path, raw, 0600); err != nil {
		t.Fatal(err)
	}
	input, err := os.Open(os.DevNull)
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = input.Close() }()
	previous := os.Stdin
	os.Stdin = input
	defer func() { os.Stdin = previous }()
	defer common.InitLogger(common.LogLevelNormal)
	ctx, cancel := context.WithTimeout(t.Context(), 5*time.Second)
	defer cancel()
	var stderr bytes.Buffer
	err = runMCPStdio(ctx, []string{"-mail-directory", directory}, &stderr)
	if err != nil && !errors.Is(err, io.EOF) {
		t.Fatalf("partial read prevented MCP startup: %v", err)
	}
	if !strings.Contains(stderr.String(), "mailbox loaded with skipped entries") {
		t.Fatalf("partial refresh was not logged: %s", stderr.String())
	}
	after, err := os.ReadFile(path)
	if err != nil || !bytes.Equal(raw, after) {
		t.Fatalf("read-only startup changed source message: %v", err)
	}
}
