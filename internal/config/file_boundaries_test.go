package config

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestConfigFileRejectsNonexistentDirectoryAndOversizedInputs(t *testing.T) {
	directory := t.TempDir()
	if cfg, err := LoadConfigFile(filepath.Join(directory, "missing.yaml")); cfg != nil || !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("missing config = %v, %v", cfg, err)
	}
	if cfg, err := LoadConfigFile(directory); cfg != nil || err == nil {
		t.Fatalf("directory config = %v, %v", cfg, err)
	}
	path := filepath.Join(directory, "large.yaml")
	if err := os.WriteFile(path, nil, 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.Truncate(path, maximumConfigFileBytes+1); err != nil {
		t.Fatal(err)
	}
	if cfg, err := LoadConfigFile(path); cfg != nil || err == nil || !strings.Contains(err.Error(), "config file exceeds") {
		t.Fatalf("oversized config = %v, %v", cfg, err)
	}
}

func TestConfigFileReportsDuplicateKeyInvalidValueAndMalformedDocuments(t *testing.T) {
	for _, tc := range []struct{ name, fixture, want string }{
		{"duplicated setting", "web: 8000\nweb: 9000\n", "duplicate config file key"},
		{"configuration recursion", "config: other.yaml\n", "invalid config file key"},
		{"empty setting name", "'' : 123\n", "invalid config file key"},
		{"invalid typed value", "web: text\n", "config file key \"web\""},
		{"non-object", "- web\n", "one flat object"},
		{"malformed main document", "web: [\n", "parse config file"},
		{"malformed additional document", "web: 8000\n---\nweb: [\n", "parse additional config document"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			path := filepath.Join(t.TempDir(), "settings.yaml")
			if err := os.WriteFile(path, []byte(tc.fixture), 0600); err != nil {
				t.Fatal(err)
			}
			if cfg, err := LoadConfigFile(path); cfg != nil || err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("LoadConfigFile returned %v, %v, want %q", cfg, err, tc.want)
			}
		})
	}
}
