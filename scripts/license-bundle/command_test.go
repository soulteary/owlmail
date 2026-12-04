package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

func useLicenseCommandFixture(t *testing.T) (string, string) {
	t.Helper()
	root, goRoot, moduleRoot, packages := licenseFixture(t)
	writeFixture(t, moduleRoot, "LICENSE", "Full dependency license\n")
	writeFixture(t, moduleRoot, "NOTICE.txt", "Dependency attribution\n")
	payload, err := json.Marshal(packages[0])
	if err != nil {
		t.Fatal(err)
	}
	bin := t.TempDir()
	name := filepath.Join(bin, "go")
	script := `#!/bin/sh
case "$*" in
"env GOROOT") printf '%s\n' "$BUNDLE_FIXTURE_ROOT";;
"env GOVERSION") printf '%s\n' "go1.27.4";;
"list -deps -json ./cmd/owlmail")
   test "$CGO_ENABLED" = 0 || exit 8
   case "$GOOS/$GOARCH" in linux/arm64|linux/amd64) ;; *) exit 9;; esac
   printf '%s\n' "$BUNDLE_FIXTURE_PACKAGE";;
*) echo "unexpected arguments" >&2; exit 7;;
esac
`
	if err := os.WriteFile(name, []byte(script), 0700); err != nil {
		t.Fatal(err)
	}
	t.Setenv("PATH", bin+string(os.PathListSeparator)+os.Getenv("PATH"))
	t.Setenv("BUNDLE_FIXTURE_ROOT", goRoot)
	t.Setenv("BUNDLE_FIXTURE_PACKAGE", string(payload))
	t.Chdir(root)
	return root, filepath.Join(root, "output")
}

func TestRunWritesVerbatimNoticesAndManifestDigests(t *testing.T) {
	_, output := useLicenseCommandFixture(t)
	if err := run(output, "linux/arm64,linux/amd64"); err != nil {
		t.Fatal(err)
	}
	manifestFile, err := os.ReadFile(filepath.Join(output, "manifest.json"))
	if err != nil {
		t.Fatal(err)
	}
	var report manifest
	if err := json.Unmarshal(manifestFile, &report); err != nil {
		t.Fatal(err)
	}
	if report.GoVersion != "go1.27.4" || !reflect.DeepEqual(report.Platforms, []string{"linux/amd64", "linux/arm64"}) ||
		!reflect.DeepEqual(report.Modules, []string{"example.org/runtime@v1.2.3"}) || len(report.Files) != 5 {
		t.Fatalf("unexpected manifest: %+v", report)
	}
	verifyBundleDigests(t, output, report)
	notices, err := os.ReadFile(filepath.Join(output, "THIRD_PARTY_NOTICES.txt"))
	if err != nil || !strings.Contains(string(notices), "Dependency attribution\n") ||
		!strings.Contains(string(notices), "modules/example.org/runtime@v1.2.3/NOTICE.txt") ||
		strings.Contains(string(notices), "Project copyright") {
		t.Fatalf("unexpected legal text aggregation: %q %v", notices, err)
	}
	if err := run(output, "linux/amd64"); err == nil || !strings.Contains(err.Error(), "not empty") {
		t.Fatalf("rerunning overwrote the existing bundle: %v", err)
	}
}

func verifyBundleDigests(t *testing.T, output string, report manifest) {
	t.Helper()
	for _, file := range report.Files {
		body, err := os.ReadFile(filepath.Join(output, filepath.FromSlash(file.Path)))
		sum := sha256.Sum256(body)
		if err != nil || file.SHA256 != hex.EncodeToString(sum[:]) {
			t.Fatalf("manifest digest does not describe %s: %v", file.Path, err)
		}
	}
}

func TestRunRejectsBadTargetAndDependencyMetadata(t *testing.T) {
	root, output := useLicenseCommandFixture(t)
	for _, tc := range []struct{ target, want string }{{"invalid", "invalid platform"}, {"windows/amd64", "discover windows/amd64 dependencies"}} {
		if err := run(output, tc.target); err == nil || !strings.Contains(err.Error(), tc.want) {
			t.Fatalf("target %q got %v", tc.target, err)
		}
	}
	t.Setenv("BUNDLE_FIXTURE_PACKAGE", "not JSON")
	if err := run(output, "linux/amd64"); err == nil || !strings.Contains(err.Error(), "decode linux/amd64 dependencies") {
		t.Fatalf("malformed dependencies got %v", err)
	}
	if _, err := os.Stat(filepath.Join(root, "output")); !os.IsNotExist(err) {
		t.Fatalf("invalid configuration left a bundle: %v", err)
	}
}
