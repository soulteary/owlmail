"""Offline SIM-01 trace checks and engine metadata tests. No services required."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
import unittest
from unittest.mock import patch

import native_delivery as delivery
import native_probe as probe


class FirstDelivery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inv, cls.trace = delivery.simulation()

    def test_mock(self):
        summary = delivery.verify(self.inv, self.trace, mock=True)
        self.assertEqual(summary["status"], "mock_consistent")
        self.assertFalse(any(summary[k] for k in ("target_tested", "live_delivery", "release_approved")))
        self.assertEqual(summary["public_gate"], "keep_closed")

    def test_reject_drift(self):
        for group, key, value in [
                ("producer", "event_ref", None), ("producer", "owner_ref", "SIM-A"),
                ("worker", "consumer_ref", "SIM-Changed"), ("worker", "queue_ref", "SIM-Other"),
                ("worker", "outbox_ref", "SIM-Different"), ("worker", "lease_valid", 1),
                ("worker", "authorized", False), ("ledger", "task_ref", "SIM-Other"),
                ("ledger", "attempts", True), ("ledger", "attempts", 2), ("ledger", "state", "unknown"),
                ("ledger", "smtp_target_ref", "SIM-Other"), ("receiver", "copies", 0),
                ("receiver", "copies", 2), ("receiver", "body_sha256", "f"*64),
                ("receiver", "ics_sha256", "c"*64), ("receiver", "source_ref", "SIM-Ledger"),
                ("receiver", "delivery_ref", "SIM-Other"), ("receiver", "owner_ref", "SIM-A"),
                ("receiver", "private", "forbidden"), ("projection", "revision", 1),
                ("projection", "mail_ref", "SIM-Other"), ("projection", "pending", True)]:
            trace = deepcopy(self.trace)
            trace[group][key] = value
            with self.subTest(group=group, key=key, value=value), self.assertRaises(ValueError):
                delivery.verify(self.inv, trace, mock=True)

    def test_mock_cannot_be_used_as_target(self):
        with self.assertRaises(ValueError):
            delivery.verify(self.inv, self.trace)
        with self.assertRaises(ValueError):
            delivery.verify(self.inv, dict(self.trace, inventory_sha256="0"*64), mock=True)
        with self.assertRaises(ValueError):
            delivery.verify(self.inv, self.trace, mock=True, binary_sha256="a"*64)

    def test_synthetic_independent_schema(self):
        # Never persist a filled target template. Use distinct invented identifiers.
        import test_evidence
        fake = test_evidence.EvidenceIndex()
        fake.setUp()
        fake.fill(oci=True)
        inv = fake.inv
        trace = delivery.check.read(Path(__file__).with_name("native_delivery.example.json"))
        trace["inventory_sha256"] = delivery.evidence.inventory_digest(inv)
        for name, row in trace.items():
            if isinstance(row, dict):
                for key in row:
                    if key.endswith("_ref"):
                        row[key] = "Example-" + (name if key == "source_ref" else key)
        trace["worker"].update(lease_valid=True, authorized=True)
        trace["ledger"].update(smtp_target_ref=inv["common"]["inbox_ref"], attempts=1, state="accepted", revision=5)
        trace["projection"].update(state="accepted", revision=5, pending=False)
        trace["receiver"]["copies"] = 1
        for name in ("producer", "receiver"):
            trace[name].update(owner_ref=inv["T02.0"]["participant_b_ref"], body_sha256="e"*64, ics_sha256="f"*64)
        result = delivery.verify(inv, trace, binary_sha256=inv["T17.0"]["candidate_sha256"])
        self.assertEqual(result["status"], "needs_human_review")
        self.assertNotIn("Example", str(result))
        for section, key, new in [("T16.0", "delivery_mode", "legacy"), ("common", "run_ref", "Another"),
                                  ("T02.0", "claim_policy", "verified-email")]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                changed = deepcopy(inv)
                changed[section][key] = new
                delivery.verify(changed, trace)
        trace["worker"]["delivery_ref"] = "SIM-Delivery-01"
        with self.assertRaises(ValueError):
            delivery.verify(inv, trace)

    def test_lab_programs_are_excluded(self):
        self.assertEqual(len(delivery.check.P04_LAB_HASHES), 2)
        for digest in delivery.check.P04_LAB_HASHES:
            self.assertFalse(delivery.check.valid("candidate_sha256", digest, mock=False))

    def test_cli_no_echo_or_target_fallback(self):
        out = StringIO()
        with redirect_stderr(out), redirect_stdout(out):
            self.assertNotEqual(delivery.main(["--inventory", "private-name", "--evidence", "missing"]), 0)
            self.assertNotEqual(delivery.main(["--mock", "--evidence", "private-name"]), 0)
        self.assertNotIn("private-name", out.getvalue())


class NativeImage(unittest.TestCase):
    def setUp(self):
        self.image = "sha256:" + "1"*64
        self.ref = "example.test/owlmail@sha256:" + "3"*64
        self.health = dict(Test=["CMD-SHELL", probe.COMMAND], Interval=30000000000, Timeout=3000000000,
                           StartPeriod=5000000000, Retries=3)
        self.record = dict(Architecture="arm64", Os="linux", Id=self.image, RepoDigests=[self.ref],
                           Config=dict(User="owlmail", Entrypoint=["/app/owlmail"], Healthcheck=self.health))

    def validate(self, image=None, explicit=False, host="arm64", engine="linux/aarch64"):
        return probe.validate_image(image or self.image, "2"*64, host, engine, self.record, explicit)

    def test_metadata(self):
        self.assertEqual(self.validate(self.ref)["probe"], "default")
        self.record["Healthcheck"] = self.record["Config"].pop("Healthcheck")
        self.record["Id"] = self.image[7:]
        self.assertTrue(self.validate()["packaged_metadata"])
        del self.record["Healthcheck"]
        with self.assertRaises(ValueError):
            self.validate()
        self.assertFalse(self.validate(explicit=True)["packaged_metadata"])

    def test_restricted_image_labels(self):
        version = (Path(__file__).resolve().parents[2] / "VERSION").read_text().strip()
        labels = {"org.opencontainers.image.revision": "c"*40,
                  "org.opencontainers.image.version": version}
        self.record["Config"]["Labels"] = labels
        def verify():
            return probe.validate_image(self.image, "2"*64, "arm64", "linux/arm64", self.record, False, "c"*40)
        self.assertTrue(verify()["review_labels_checked"])
        for key in labels:
            with patch.dict(labels, {key: "drift"}), self.assertRaises(ValueError):
                verify()
        del self.record["Config"]["Labels"]
        with self.assertRaises(ValueError):
            verify()

    def test_drift(self):
        for kwargs in (dict(image="example.test/owlmail:latest"), dict(image="sha256:" + "4"*64),
                       dict(image=self.ref.replace("3", "9")), dict(host="amd64"), dict(engine="linux/x86_64")):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.validate(**kwargs)
        for key, val in (("Volumes", {"/mail": {}}), ("User", "0"), ("Entrypoint", ["sh"]),
                         ("Healthcheck", dict(self.health, Test=["CMD", "true"])),
                         ("Healthcheck", dict(self.health, Interval=1000000))):
            with patch.dict(self.record["Config"], {key: val}), self.subTest(key=key), self.assertRaises(ValueError):
                self.validate()

    def test_live_engine_evidence(self):
        doc = dict(Image=self.image, State=dict(Running=True, Health=dict(Status="healthy", Log=[dict(ExitCode=0)])))
        self.assertTrue(probe.check_state(doc, self.image))
        doc["State"]["Health"]["Log"] = []
        self.assertFalse(probe.check_state(doc, self.image))
        for field in (dict(Image="other"), dict(Mounts=[{"Type": "bind"}]), dict(State=dict(Running=False))):
            with self.assertRaises(ValueError):
                probe.check_state(dict(doc, **field), self.image)

    def test_invalid_reference_never_runs_engine(self):
        with patch.object(probe.subprocess, "run", side_effect=AssertionError("unexpected process")):
            with self.assertRaises(ValueError):
                probe.run(probe.argparse.Namespace(image="--bad"), Path("."))
