"""SIM-Orchard release staging. No service, credentials, tag creation or image execution."""

import io
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
import textwrap
import unittest

import bundle


ROOT = Path(__file__).resolve().parents[2]
SIM = json.loads((ROOT / "tests/multiuser/preflight/mock.json").read_bytes())
WORKFLOW = (ROOT / "scripts/release/p03/release.yml").read_text()


def raw(item):
    return json.dumps(item, sort_keys=True).encode()


def archive(files):
    result = io.BytesIO()
    with tarfile.open(fileobj=result, mode="w") as output:
        for name, data in files.items():
            header = tarfile.TarInfo(name)
            header.mode = 0o755
            header.size = len(data)
            output.addfile(header, io.BytesIO(data))
    return result.getvalue()


def image(metadata, *, archs=("amd64", "arm64"), missing=None, wrong_subject=False, binary=b"SIM-01"):
    files = {"oci-layout": raw({"imageLayoutVersion": "1.0.0"})}

    def add(content):
        if not isinstance(content, bytes):
            content = raw(content)
        sha = bundle.digest(content)
        files["blobs/sha256/" + sha] = content
        return {"digest": "sha256:" + sha, "size": len(content)}

    descriptors = []
    for arch in archs:
        platform = {"os": "linux", "architecture": arch}
        labels = {"org.opencontainers.image.revision": metadata["commit"],
                  "org.opencontainers.image.version": metadata["version"]}
        config = add(dict(platform, config={"Labels": labels}))
        layer = add(archive({"app/owlmail": binary + b"-" + arch.encode()}))
        desc = add({"config": config, "layers": [layer]})
        descriptors.append(dict(desc, platform=platform))
        statements = []
        for kind in ("https://spdx.dev/Document", "https://slsa.dev/provenance/v1"):
            if kind != missing:
                target = "0" * 64 if wrong_subject else desc["digest"][7:]
                statements.append(add({"predicateType": kind, "subject": [{"digest": {"sha256": target}}]}))
        proof = add({"config": add({}), "layers": statements})
        proof["annotations"] = {"vnd.docker.reference.type": "attestation-manifest",
                                "vnd.docker.reference.digest": desc["digest"]}
        descriptors.append(proof)
    files["index.json"] = raw({"manifests": [add({"manifests": descriptors})]})
    return archive(files)


class Staging(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        common = SIM["common"]
        self.assertEqual((common["environment_ref"], common["run_ref"]), ("SIM-Orchard", "SIM-01"))
        self.assertTrue(SIM["T17.0"]["build_only"])
        self.meta = {"version": common["run_ref"], "commit": common["config_ref"],
                     "tree": common["environment_ref"], "build_date": "2026-12-26T00:00:00Z",
                     "inputs": {"go.sum": "SIM-lock"}}
        for name in bundle.ASSETS:
            payload = raw({"spdxVersion": "SPDX-2.3"}) if name.endswith(".json") else ("SIM-" + name).encode()
            (self.root / name).write_bytes(payload)
        (self.root / "image.tar").write_bytes(image(self.meta))
        self.checksums()
        self.file = self.root / "private.tar"
        self.out = self.root / "checked"
        self.pin = bundle.stage(self.root, self.file, self.meta)

    def checksums(self):
        (self.root / "checksums.txt").write_text("".join(
            f"{bundle.checksum(self.root / n)}  {n}\n" for n in sorted(bundle.ASSETS)))

    def test_identical_private_bytes_and_platform_metadata(self):
        bundle.verify(self.file, self.pin, self.out, self.meta)
        for name in bundle.FILES:
            self.assertEqual((self.root / name).read_bytes(), (self.out / name).read_bytes())
        record = json.loads((self.out / "manifest.json").read_bytes())
        self.assertEqual(record["source"], self.meta)
        self.assertEqual(record["image"]["platforms"][SIM["T17.0"]["platform"]]["binary_sha256"],
                         bundle.digest(b"SIM-01-arm64"))
        self.assertEqual(self.pin, bundle.stage(self.out, self.root / "second.tar", self.meta))

    def test_archive_substitution_and_absent_digest(self):
        for pin in ("", "A" * 64, "0" * 64):
            with self.subTest(pin=pin), self.assertRaises(ValueError):
                bundle.verify(self.file, pin, self.out, self.meta)
        self.assertFalse(self.out.exists())

    def test_new_commit_version_clock_and_dependency_drift(self):
        for key in self.meta:
            with self.subTest(key=key), self.assertRaises(ValueError):
                bundle.verify(self.file, self.pin, self.out, dict(self.meta, **{key: "changed"}))
            self.assertFalse(self.out.exists())

    def test_rebuilt_cli_sbom_license_and_image_change_pin(self):
        for i, name in enumerate(bundle.ASSETS + ("image.tar",)):
            with self.subTest(name=name):
                path = self.root / name
                old = path.read_bytes()
                path.write_bytes(image(self.meta, binary=b"changed") if name == "image.tar" else old + b" ")
                self.checksums()
                rebuilt = self.root / f"rebuilt-{i}.tar"
                bundle.stage(self.root, rebuilt, self.meta)
                with self.assertRaises(ValueError):
                    bundle.verify(rebuilt, self.pin, self.out, self.meta)
                path.write_bytes(old)

    def test_recomputed_archive_digest_does_not_hide_manifest_drift(self):
        with tarfile.open(self.file) as package:
            files = {name: package.extractfile(name).read() for name in bundle.ARCHIVE}
        files["image.tar"] = image(self.meta, binary=b"new-program")
        self.file.write_bytes(archive(files))
        with self.assertRaisesRegex(ValueError, "drift"):
            bundle.verify(self.file, bundle.checksum(self.file), self.out, self.meta)
        self.assertFalse(self.out.exists())

    def test_oci_platform_and_attestation_failures(self):
        for mutation in (dict(archs=["arm64"]), dict(archs=["amd64"] * 2), dict(wrong_subject=True),
                         dict(missing="https://spdx.dev/Document"), dict(missing="https://slsa.dev/provenance/v1")):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                (self.root / "image.tar").write_bytes(image(self.meta, **mutation))
                bundle.manifest(self.root, self.meta)

    def test_damaged_oci_layer(self):
        path = self.root / "image.tar"
        path.write_bytes(path.read_bytes().replace(b"SIM-01-arm64", b"changed-data"))
        with self.assertRaisesRegex(ValueError, "blob drift"):
            bundle.manifest(self.root, self.meta)

    def test_missing_sbom_and_changed_checksums(self):
        (self.root / "checksums.txt").write_text("")
        with self.assertRaisesRegex(ValueError, "missing asset"):
            bundle.manifest(self.root, self.meta)
        self.checksums()
        (self.root / (bundle.BINARIES[0] + ".spdx.json")).unlink()
        with self.assertRaisesRegex(ValueError, "missing asset"):
            bundle.manifest(self.root, self.meta)

    def test_unsafe_names_and_existing_destination(self):
        self.out.mkdir()
        with self.assertRaisesRegex(ValueError, "must be new"):
            bundle.verify(self.file, self.pin, self.out, self.meta)
        self.file.write_bytes(archive({"../unexpected": b"SIM-01"}))
        with self.assertRaisesRegex(ValueError, "unexpected set"):
            bundle.verify(self.file, bundle.checksum(self.file), self.root / "fresh", self.meta)
        self.assertFalse((self.root / "unexpected").exists())


class Workflow(unittest.TestCase):
    def test_staging_has_no_distribution_or_upload(self):
        stage, rest = WORKFLOW.split("\n  verify:\n")
        verify, promote = rest.split("\n  release:\n")
        for marker in ("contents: write", "packages: write", "id-token: write", "upload-artifact@",
                       "push: true", "docker/login-action@", "action-gh-release@", "cosign sign"):
            self.assertNotIn(marker, stage + verify)
        for marker in ("release-stage", "If-None-Match: *", "push: false", "type=oci", "stage --tag",
                       'DOCKER_BUILD_RECORD_UPLOAD: "false"', "git show -s --format=%ct"):
            self.assertIn(marker, stage)
        self.assertEqual(stage.count("steps.release.outputs.build-date"), 2)
        self.assertNotIn("date -u +", stage)
        for marker in ("github.event_name == 'workflow_dispatch'", "inputs.archive_sha256 != ''",
                       "environment: release-review", "QA_ACCEPTED_SHA256", "RELEASE_APPROVED_SHA256"):
            self.assertIn(marker, verify)
        for marker in ("needs: verify", "environment: release-publish", "skopeo copy --all --preserve-digests",
                       "skopeo inspect --raw", "cosign sign-blob", "attest-build-provenance@"):
            self.assertIn(marker, promote)
        self.assertLess(promote.index("- *verify"), promote.index("cosign sign-blob"))
        self.assertLess(promote.index("- *guard"), promote.index("promote "))
        self.assertNotIn("go build", promote)
        self.assertNotIn("build-push-action@", promote)

    def test_disjoint_environment_pins_fail_closed(self):
        code = WORKFLOW.split("          STAGE_GET_URL:", 1)[1].split("run: |\n", 1)[1].split('          archive=', 1)[0]
        pin = bundle.digest(raw(SIM))
        for job, review, release, ok in (("verify", pin, "", True), ("release", "", pin, True),
                                         ("verify", "", pin, False), ("release", pin, "", False),
                                         ("release", pin, "0" * 64, False), ("other", pin, pin, False)):
            env = dict(GITHUB_JOB=job, EXPECTED=pin, REVIEW_PIN=review, RELEASE_PIN=release)
            with self.subTest(job=job, expected=ok):
                result = subprocess.run(["bash", "-c", textwrap.dedent(code)], env=env)
                self.assertEqual(result.returncode == 0, ok)


if __name__ == "__main__":
    unittest.main()
