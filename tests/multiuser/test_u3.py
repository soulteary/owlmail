"""Offline regressions for the candidate CLI runner. All engine replies are synthetic."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import json
import subprocess
import tempfile
import sys
import unittest
from unittest.mock import Mock, call, patch

import u3


TAG = "fixture:local"
IMAGE = "sha256:" + "a" * 64
OTHER = "sha256:" + "b" * 64
BINARY = "c" * 64
CONTAINERS = ("1" * 64, "2" * 64)
LIVE = (IMAGE + " true\n").encode()
PRIVATE = "synthetic-private-marker"


def setUpModule():
    guard = patch.object(subprocess, "Popen", side_effect=AssertionError("unexpected external process"))
    guard.start()
    unittest.addModuleCleanup(guard.stop)


@patch.object(u3, "run")
class BackendTests(unittest.TestCase):
    def setUp(self):
        # Skip the constructor, which prepares certificates and a Compose project.
        self.lab = object.__new__(u3.CandidateLab)
        self.lab.lab = Path("fixture")
        self.lab.env = {"CANDIDATE_IMAGE": TAG}
        self.lab.image_id = IMAGE
        self.replies = [b"", *(cid.encode() for cid in CONTAINERS)]
        self.lab.compose = Mock(side_effect=self.replies)

    def test_checks_both_live_containers(self, run):
        run.side_effect = [IMAGE.encode(), LIVE * 2]
        self.lab.start()
        self.assertEqual(run.call_args.args[-2:], CONTAINERS)
        self.lab.compose.assert_has_calls([call("ps", "--quiet", name) for name in u3.BACKENDS])

    def test_moved_tag_stops_before_compose(self, run):
        run.return_value = OTHER.encode()
        with self.assertRaisesRegex(RuntimeError, "tag changed"):
            self.lab.start()
        self.lab.compose.assert_not_called()

    def test_requires_one_distinct_container_per_policy(self, run):
        run.return_value = IMAGE.encode()
        first = self.replies[1]
        for second in (first, b"", first + b"\n" + self.replies[2]):
            with self.subTest(second=second):
                self.lab.compose.side_effect = [b"", first, second]
                with self.assertRaisesRegex(RuntimeError, "distinct"):
                    self.lab.start()

    def test_restart_rechecks_actual_images_and_running_state(self, run):
        changed = (OTHER + " true\n").encode()
        stopped = (IMAGE + " false\n").encode()
        for observed in (changed + LIVE, LIVE + changed, LIVE, LIVE + stopped):
            with self.subTest(observed=observed):
                self.lab.compose.side_effect = self.replies * 2  # stop then start
                run.side_effect = [b"0", b"0", IMAGE.encode(), observed]
                with self.assertRaisesRegex(RuntimeError, "differ"):
                    self.lab.advance("restart", "block")

    def test_abnormal_exit_prevents_restart(self, run):
        run.side_effect = [b"0", b"1"]
        with self.assertRaisesRegex(RuntimeError, "abnormally"):
            self.lab.advance("restart", "block")
        self.assertNotIn("up", [c.args[0] for c in self.lab.compose.call_args_list])


class RestrictedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        (folder / "state").mkdir()
        (folder / "config").mkdir()
        (folder / "gorge").mkdir()
        (folder / "config/smtp-cert.pem").write_text("fixture")
        self.routes = folder / "state/routes.yml"
        self.routes.write_text(json.dumps({"http": {
            "services": {"verified": {}, "explicit": {}},
            "routers": {"verified-x": {"service": "verified"}, "explicit-x": {"service": "explicit"}},
        }}))
        with patch.object(u3.NotificationLab, "__init__", return_value=None) as constructor, patch.object(u3, "run"):
            self.lab = u3.CandidateLab(folder, IMAGE, "mock", image_id=IMAGE, explicit_only=True)
        self.overlays = constructor.call_args.args[1]
        self.lab.env = {"CANDIDATE_IMAGE": IMAGE}
        self.lab.lab = folder
        self.lab.compose = Mock()
        self.lab.reports = {}

    def test_only_explicit_is_routed_and_inspected(self):
        self.assertEqual(self.overlays[-1].name, "compose.explicit.yaml")
        http = json.loads(self.routes.read_text())["http"]
        self.assertEqual(list(http["services"]), ["explicit"])
        self.assertEqual(list(http["routers"]), ["explicit-x"])
        self.assertEqual(self.lab.backends, ("hello",))
        self.assertEqual(self.lab.policies, ("explicit",))
        for script in ("notifications.cjs", "identity.cjs"):
            source = self.lab.browser_source(script)
            self.assertLess(source.index('policies.splice(0, policies.length, ...["explicit"]);'),
                            source.index("runMatrix(matrix);"))
        self.lab.project = "mock"
        self.lab.compose.return_value = b""
        with redirect_stdout(StringIO()):
            self.lab.check_stopped()
        self.assertEqual(json.loads(self.lab.compose.call_args.kwargs["data"])["policies"], ["explicit"])

    def test_requires_specific_refusal_before_any_positive_service(self):
        self.lab.stage_delivery = Mock()
        self.lab.start = Mock()
        self.lab.deliver = Mock()
        self.lab.check = Mock()
        fail = subprocess.CalledProcessError(1, ["fixture"], stderr=b"multiuser review requires claim-policy explicit-history")
        self.lab.compose.side_effect = [fail, b""]
        with redirect_stdout(StringIO()):
            self.lab.exercise_cli("mock", "u1")
        self.lab.start.assert_called_once_with(("traefik", "stargate", "mailpit", "hello"))
        self.lab.check.assert_called_once()
        self.assertIn("verified", self.lab.compose.call_args_list[0].args)
        self.assertIn("test ! -e /verified/control/control.sqlite", self.lab.compose.call_args_list[1].args)
        for outcome in (b"", subprocess.CalledProcessError(1, ["fixture"], stderr=PRIVATE.encode())):
            self.lab.compose.side_effect = [outcome]
            self.lab.start.reset_mock()
            with self.assertRaises(RuntimeError) as error:
                self.lab.exercise_cli("mock", "u1")
            self.assertNotIn(PRIVATE, str(error.exception))
            self.lab.start.assert_not_called()

    def test_notification_matrix_never_selects_verified(self):
        self.lab.configure = Mock()
        self.lab.control = Mock()
        self.lab.notify = Mock()
        self.lab.compose.return_value = b"uncertain 502"
        (self.lab.lab / "gorge/gorge.json").write_text('{"serviceToken":"synthetic"}')
        with redirect_stdout(StringIO()):
            self.lab.after_login("post", "finish")
        self.lab.notify.assert_called_once_with("post", "explicit")
        self.assertEqual([row.args[0] for row in self.lab.configure.call_args_list], ["explicit"] * 4)
        self.assertEqual([row.args[0] for row in self.lab.control.call_args_list], ["explicit"] * 4)

    def test_one_running_image_is_required_even_on_restart(self):
        self.lab.compose.side_effect = [b"", CONTAINERS[0].encode()]
        with patch.object(u3, "run", side_effect=[IMAGE.encode(), LIVE]):
            self.lab.start(self.lab.backends)
        self.lab.compose.assert_called_with("ps", "--quiet", "hello")


class RunnerTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.log = StringIO()
        stack.enter_context(redirect_stdout(self.log))
        stack.enter_context(redirect_stderr(self.log))
        argv = ["u3.py", "--stargate", "stargate", "--gorge", "gorge", "--image", TAG, "--sha256", BINARY]
        stack.enter_context(patch.object(sys, "argv", argv))
        stack.enter_context(patch.object(u3.os, "umask"))
        stack.enter_context(patch.object(u3, "build_gorge"))
        stack.enter_context(patch.object(u3, "run", side_effect=self.run_command))
        self.factory = stack.enter_context(patch.object(u3, "CandidateLab"))
        self.factory.return_value.exercise_cli.side_effect = self.exercise
        self.factory.return_value.clean.side_effect = self.clean
        self.now = 0
        self.events = []
        self.failure = None
        stack.enter_context(patch.object(u3, "time")).monotonic.side_effect = lambda: self.now

    def run_command(self, *args, **kwargs):
        if args[:3] == ("docker", "image", "inspect"):
            return IMAGE.encode()
        if args[:2] == ("docker", "run"):
            self.assertEqual(args[-2:], (IMAGE, "/app/owlmail"))
            return (BINARY + "  /app/owlmail").encode()
        if args[:2] == ("docker", "version"):
            return b"arm64"
        if "--out" in args:
            project = args[args.index("--out") + 1]
            project.mkdir()
            (project / "prepared.json").write_text('{"project":"fixture"}')
        elif args[:3] == ("docker", "image", "rm"):
            self.events.append("images")
            self.now += 100
            self.assertNotIn("PASS ", self.log.getvalue())
            if self.failure == "images":
                raise subprocess.CalledProcessError(1, ["docker", PRIVATE], stderr=PRIVATE.encode())
        elif u3.HERE / "phorge/build.py" not in args:
            self.fail("unexpected runner command")

    def exercise(self, binary, suite):
        self.events.append(suite)
        self.now += 4
        if self.failure == suite:
            raise ValueError(PRIVATE)

    def clean(self):
        self.events.append("project")
        self.now += 30
        if self.failure == "project":
            raise subprocess.TimeoutExpired(["docker", PRIVATE], 30, output=PRIVATE.encode())

    def test_restricted_job_refuses_mutable_images_and_propagates_scope(self):
        sys.argv.append("--explicit-only")
        with self.assertRaises(SystemExit) as exc:
            u3.cli()
        self.assertEqual(exc.exception.code, 2)
        self.factory.assert_not_called()
        sys.argv[sys.argv.index(TAG)] = "example.test/review@" + IMAGE
        u3.cli()
        self.assertEqual(self.events, ["u2", "project", "images", "u1", "project", "images"])
        for invocation in self.factory.call_args_list:
            self.assertTrue(invocation.kwargs["explicit_only"])

    def test_mismatched_binary_digest_stops_before_project_setup(self):
        sys.argv[-1] = "d" * 64
        with self.assertRaises(SystemExit) as exc:
            u3.cli()
        self.assertEqual(exc.exception.code, 2)
        self.assertIn("reviewed digest", self.log.getvalue())
        self.factory.assert_not_called()

    def test_both_suites_report_only_after_cleanup_and_exclude_teardown_time(self):
        u3.cli()
        self.assertEqual(self.events, ["u2", "project", "images", "u1", "project", "images"])
        for invocation in self.factory.call_args_list:
            self.assertEqual(invocation.kwargs["image_id"], IMAGE)
            self.assertFalse(invocation.args[0].parent.exists())
        results = [line for line in self.log.getvalue().splitlines() if line.startswith("PASS ")]
        self.assertEqual(results, [f"PASS {suite} on the isolated candidate CLI (4.0s)" for suite in ("u2", "u1")])

    def check_failure(self, stage):
        self.failure = stage
        with self.assertRaises(SystemExit) as exc:
            u3.cli()
        output = self.log.getvalue() + str(exc.exception)
        self.assertNotIn("PASS ", output)
        self.assertNotIn(PRIVATE, output)
        self.assertIn("partial delivery", output)

    def test_second_suite_failure_withholds_first_result_and_cleans_both(self):
        self.check_failure("u1")
        self.assertEqual(self.events, ["u2", "project", "images", "u1", "project", "images"])

    def test_cleanup_failures_still_attempt_image_removal(self):
        for stage in ("project", "images"):
            with self.subTest(stage=stage):
                self.events.clear()
                self.check_failure(stage)
                self.assertEqual(self.events, ["u2", "project", "images"])


if __name__ == "__main__":
    unittest.main()
