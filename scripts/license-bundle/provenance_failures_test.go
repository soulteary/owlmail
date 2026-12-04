package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestCollectRejectsMissingOrInconsistentPackageProvenance(t *testing.T) {
	root, goRoot, moduleRoot, packages := licenseFixture(t)
	for _, tc := range []struct {
		name string
		pkg  pkg
		want string
	}{
		{"missing provenance", pkg{Dir: moduleRoot}, "no module or standard-library provenance"},
		{"toolchain outside root", pkg{Dir: moduleRoot, Standard: true}, "outside GOROOT"},
		{"dependency outside module", pkg{Dir: goRoot, Module: packages[0].Module}, "outside module"},
		{"first-party only", pkg{Dir: root, Module: &module{Main: true}}, "no runtime dependency modules"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			data, ids, err := collect(root, goRoot, []pkg{tc.pkg})
			if data != nil || ids != nil || err == nil || !strings.Contains(err.Error(), tc.want) {
				t.Fatalf("collect returned data=%v ids=%v error=%v", data, ids, err)
			}
		})
	}
}

func TestCollectKeepsVersionedReplacementIdentity(t *testing.T) {
	root, goRoot, moduleRoot, packages := licenseFixture(t)
	const license = "Complete license grant for the replacement\n"
	writeFixture(t, moduleRoot, "LICENSE", license)
	original := packages[0].Module
	packages[0].Module = &module{Path: "example.org/original", Version: "v1.0.0", Replace: original}
	files, ids, err := collect(root, goRoot, packages)
	if err != nil || len(ids) != 1 || ids[0] != "example.org/runtime@v1.2.3" || string(files["modules/example.org/runtime@v1.2.3/LICENSE"]) != license {
		t.Fatalf("replacement bundle has IDs %v and error %v", ids, err)
	}
}

func TestRunPreservesFileAtOutputPath(t *testing.T) {
	root, output := useLicenseCommandFixture(t)
	writeFixture(t, root, filepath.Base(output), "existing material")
	if err := run(output, "linux/amd64"); err == nil {
		t.Fatal("accepted a file as a bundle directory")
	}
	data, err := os.ReadFile(output)
	if err != nil || string(data) != "existing material" {
		t.Fatalf("output collision changed existing material: %q, %v", data, err)
	}
}
