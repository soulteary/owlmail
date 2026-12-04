package main

import (
	"bytes"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/soulteary/owlmail/internal/config"
)

func TestContainerProbePublicationPreservesPreviousRecordOnBuildFailure(t *testing.T) {
	dir := t.TempDir()
	stat, path := filepath.Join(dir, "stat"), filepath.Join(dir, "probe.json")
	writeProbeProcessStat(t, stat, "42")
	cfg := config.DefaultConfig()
	if err := publishContainerProbeConfig(cfg, dir, path, stat); err != nil {
		t.Fatal(err)
	}
	before, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	cfg.HTTPSEnabled = true
	oversized := make([]byte, maxContainerProbeConfigBytes)
	if err := publishContainerProbeConfig(cfg, dir, path, stat, oversized); err == nil || !strings.Contains(err.Error(), "exceeds size limit") {
		t.Fatalf("oversized configuration = %v", err)
	}
	if err := publishContainerProbeConfig(cfg, dir, path, stat+".missing"); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("missing process identity = %v", err)
	}
	after, err := os.ReadFile(path)
	if err != nil || !bytes.Equal(before, after) {
		t.Fatalf("failed update changed published probe: %v", err)
	}
}

func TestContainerProbePublicationCleansTemporaryFileOnDestinationFailure(t *testing.T) {
	dir := t.TempDir()
	stat := filepath.Join(dir, "stat")
	writeProbeProcessStat(t, stat, "42")
	path := filepath.Join(dir, "probe.json")
	if err := os.Mkdir(path, 0700); err != nil {
		t.Fatal(err)
	}
	if err := publishContainerProbeConfig(config.DefaultConfig(), dir, path, stat); err == nil {
		t.Fatal("publication replaced a directory")
	}
	leftovers, err := filepath.Glob(filepath.Join(dir, ".owlmail-container-probe-*"))
	if err != nil || len(leftovers) != 0 {
		t.Fatalf("publication left temporary files: %v, %v", leftovers, err)
	}
}
