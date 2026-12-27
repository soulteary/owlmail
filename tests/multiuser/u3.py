#!/usr/bin/env python3
"""Replay the two real-identity matrices against an isolated candidate image."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from u1 import HERE, ROOT, archive, run
from u2 import NotificationLab, build_gorge

BACKENDS = ("hello", "verified")


def resolve_image(image):
    image_id = run("docker", "image", "inspect", "--format", "{{.Id}}", image, cwd=ROOT).decode().strip()
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id):
        raise RuntimeError("expected one full local candidate image ID")
    return image_id


class CandidateLab(NotificationLab):
    smtp_hosts = {"explicit": ("owlmail", "hello"), "verified": ("owlmail-verified", "verified")}

    backends = BACKENDS

    def __init__(self, lab, image, phorge, *, image_id, explicit_only=False):
        self.image_id = image_id
        overlays = [HERE / "compose.cli.yaml"]
        if explicit_only:
            self.policies = ("explicit",)
            self.backends = ("hello",)
            overlays.append(HERE / "compose.explicit.yaml")
        super().__init__(lab, overlays, {"CANDIDATE_IMAGE": image, "PHORGE_IMAGE": phorge})
        path = lab / "state/routes.yml"
        config = json.loads(path.read_text())
        http = config["http"]
        if explicit_only:
            del http["services"]["verified"]
            for key in list(http["routers"]):
                if http["routers"][key]["service"] == "verified":
                    del http["routers"][key]
        else:
            http["services"]["verified"]["loadBalancer"]["servers"] = [{"url": "http://verified:8081"}]
        path.write_text(json.dumps(config))
        # One short-lived certificate for the two private SMTP endpoints.
        run("openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
            "-nodes", "-days", "1", "-subj", "/CN=owlmail",
            "-addext", "subjectAltName=DNS:owlmail,DNS:owlmail-verified",
            "-addext", "extendedKeyUsage=serverAuth", "-keyout", "smtp-key.pem", "-out", "smtp-cert.pem",
            cwd=lab / "config")
        (lab / "gorge/ca.pem").write_bytes((lab / "config/smtp-cert.pem").read_bytes())

    def stage(self, _binary):
        super().stage(None)
        self.compose("run", "--rm", "-T", "--no-deps", "--entrypoint", "/bin/sh", "stage", "-ec",
                     """umask 077
                     cd /ingress
                     tar xf -
                     chown 10001:10001 owlmail.yaml
                     for root in /explicit /verified; do
                       mkdir "$root/mail" "$root/control"
                       chown 10001:10001 "$root" "$root/mail" "$root/control"
                     done""", data=archive(self.lab / "config", ["owlmail.yaml"]))

    def reject_unapproved(self):
        # This profile is disabled for normal up. Run it once, before any
        # login or delivery, with an independent, disposable data volume.
        try:
            self.compose("run", "--rm", "-T", "--no-deps", "verified", timeout=20)
        except subprocess.CalledProcessError as exc:
            logs = (exc.stdout or b"") + (exc.stderr or b"")
            if exc.returncode != 1 or b"multiuser review requires claim-policy explicit-history" not in logs:
                raise RuntimeError("unexpected policy refusal") from None
        else:
            raise RuntimeError("verified-email was not refused")
        self.compose("run", "--rm", "-T", "--no-deps", "--entrypoint", "/bin/sh", "stage", "-ec",
                     "test ! -e /verified/control/control.sqlite")
        print("Rejected verified-email before control initialization", flush=True)

    def start(self, services=()):
        if resolve_image(self.env["CANDIDATE_IMAGE"]) != self.image_id:
            raise RuntimeError("the candidate tag changed before startup")
        self.compose("up", "--no-build", "-d", "--wait", "--wait-timeout", "150", *services, timeout=280)
        # Check the actual container images after every start, including U1
        # restarts. A mutable tag can move while Compose is starting services.
        containers = [self.compose("ps", "--quiet", service).decode().strip() for service in self.backends]
        if len(set(containers)) != len(self.backends) or any(not re.fullmatch(r"[0-9a-f]{12,64}", cid) for cid in containers):
            raise RuntimeError("expected one distinct running container per policy")
        observed = run("docker", "inspect", "--type", "container", "--format", "{{.Image}} {{.State.Running}}",
                       *containers, cwd=self.lab, env=self.env).decode().splitlines()
        if observed != [self.image_id + " true"] * len(self.backends):
            raise RuntimeError("one or both running backends differ from the reviewed image")

    def stop(self):
        self.compose("stop", "--timeout", "20", *self.backends)
        for service in self.backends:
            container = self.compose("ps", "--all", "--quiet", service).decode().strip()
            code = run("docker", "inspect", "--format", "{{.State.ExitCode}}", container,
                       cwd=self.lab, env=self.env)
            if code.strip() != b"0":
                raise RuntimeError("candidate exited abnormally: " + service)

    def check_stopped(self):
        output = self.compose("run", "--rm", "-T", "--no-deps", "inspect-state",
                              (HERE / "inspect_offline.py").read_text(),
                              data=json.dumps({"project": self.project, "reports": self.reports,
                                               "policies": self.policies}).encode())
        print(output.decode().strip(), flush=True)

    def deliver(self, phase):
        credentials = json.loads((self.lab / "gorge/gorge.json").read_text())["mailers"][0]["options"]
        self.compose("run", "--rm", "-T", "--no-deps", "controls", (HERE / "identity_smtp.py").read_text(),
                     phase, data=json.dumps({"password": credentials["password"], "policies": self.policies,
                                             "ca": (self.lab / "config/smtp-cert.pem").read_text()}).encode())
        print("Authenticated SMTP", phase, flush=True)

    def change(self, service, action):
        # The original processes are stopped. Check the exact current revision
        # before asking the candidate's own CLI to plan and apply each change.
        def invoke(flags):
            return json.loads(self.compose("run", "--rm", "-T", "--no-deps", service, "recipient-route",
                                           "-control-database", "/data/control/control.sqlite",
                                           "-identity-namespace", "main", *flags))

        for alias in ("a", "b") if action == "block" else ("a",):
            args = ["-address", alias + "@example.test"]
            owner = invoke(args)
            if not owner["route_id"] or owner["subject"] != self.project + "-" + alias:
                raise RuntimeError("unexpected operator route")
            args.extend(["-action", action, "-expected-route-id", owner["route_id"],
                         "-expected-revision", str(owner["revision"]), "-reason", "Isolated test address rotation"])
            if action == "reassign":
                args.extend(["-target-subject", self.project + "-b"])
            plan = invoke(args)
            if plan["applied"] or not plan["confirm_plan"] or plan["next_revision"] != owner["revision"] + 1:
                raise RuntimeError("unexpected route change plan")
            result = invoke([*args, "-apply", "-offline", "-confirm-plan", plan["confirm_plan"]])
            if not result["applied"] or not result["audit_id"] or result["next_revision"] != plan["next_revision"]:
                raise RuntimeError("route change was not audited")

    def advance(self, current, following):
        if current == "future":
            self.deliver(current)
            return
        self.stop()
        if current == "finish":
            self.check_stopped()
            return
        if current in ("block", "reassign"):
            self.compose("run", "--rm", "-T", "--no-deps", "--entrypoint", "/bin/sh", "stage", "-ec",
                         'mkdir /backup/$1; cp -a /explicit /verified /backup/$1/', "sh", current)
            with ThreadPoolExecutor(max_workers=2) as pool:
                list(pool.map(lambda service: self.change(service, current), self.backends))
        self.start(self.backends)
        if current in ("block", "reassign"):
            self.deliver(current)

    def exercise_cli(self, binary, suite):
        self.stage_delivery(binary)
        if "verified" not in self.policies:
            self.reject_unapproved()
        if suite == "u1":
            self.start(("traefik", "stargate", "mailpit", *self.backends))
            self.deliver("past")
            self.check()
        else:
            self.start()
            token = json.loads((self.lab / "gorge/gorge.json").read_text())["serviceToken"]
            self.compose("exec", "-T", "phorge", "/lab/control", "init", data=(token + "\n").encode(), timeout=240)
            self.notify("pre", "explicit")
            if "verified" in self.policies:
                self.configure("verified")
                self.notify("pre", "verified")
            self.browser("notifications.cjs", ["post", "finish"], self.after_login)

    def clean(self):
        self.compose("--profile", "*", "down", "--volumes", "--timeout", "8", timeout=180)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stargate", type=Path, required=True)
    parser.add_argument("--gorge", type=Path, required=True)
    parser.add_argument("--phorge", type=Path)
    parser.add_argument("--image", required=True, help="isolated, already built candidate image")
    parser.add_argument("--sha256", required=True, help="reviewed /app/owlmail binary digest inside that image")
    parser.add_argument("--explicit-only", action="store_true",
                        help="review explicit-history only, with verified-email as a refusal control")
    parser.add_argument("--suite", choices=("u1", "u2", "both"), default="both")
    args = parser.parse_args()
    os.umask(0o077)
    if not re.fullmatch("[a-f0-9]{64}", args.sha256):
        parser.error("use the full binary SHA-256")
    if args.explicit_only and not re.fullmatch(r"(?:[a-z0-9][a-z0-9./:_-]*@)?sha256:[a-f0-9]{64}", args.image):
        parser.error("use an immutable local image ID or a repository digest")
    image_id = resolve_image(args.image)
    checksum = run("docker", "run", "--rm", "--pull", "never", "--network", "none", "--entrypoint",
                   "sha256sum", image_id, "/app/owlmail", cwd=ROOT).decode().split()[0]
    if checksum != args.sha256:
        parser.error("candidate binary does not match the reviewed digest")
    print("Candidate image", image_id, "binary", checksum, flush=True)
    arch = run("docker", "version", "--format", "{{.Server.Arch}}", cwd=ROOT).decode().strip()
    if arch not in ("amd64", "arm64"):
        parser.error("expected a native Linux amd64 or arm64 engine")
    results = []
    with tempfile.TemporaryDirectory(prefix="owlmail-u3-") as folder:
        tmp = Path(folder)
        mailer = tmp / "gorge-mailer"
        build_gorge(args.gorge.resolve(), mailer, dict(os.environ, CGO_ENABLED="0", GOOS="linux", GOARCH=arch))
        for suite in ("u2", "u1") if args.suite == "both" else (args.suite,):
            lab = tmp / suite
            run(sys.executable, "-B", ROOT / "examples/multiuser/u0/prepare.py", "--stargate", args.stargate.resolve(),
                "--out", lab, "--named-volumes", "--port", "80", cwd=ROOT)
            project = json.loads((lab / "prepared.json").read_text())["project"]
            phorge_image = project + "-phorge:local"
            test = CandidateLab(lab, args.image, phorge_image, image_id=image_id, explicit_only=args.explicit_only)
            built = []
            try:
                if suite == "u2":
                    run(sys.executable, "-B", HERE / "phorge/build.py", "--work", tmp / "phorge-build",
                        "--image", phorge_image, "--gorge", args.gorge.resolve(),
                        *(["--phorge", args.phorge.resolve()] if args.phorge else []), cwd=ROOT, timeout=1200)
                    built.append(phorge_image)
                test.compose("build", "stargate", timeout=900)
                built.append(project + "-stargate:local")
                started = time.monotonic()
                try:
                    test.exercise_cli(mailer, suite)
                    elapsed = time.monotonic() - started
                finally:
                    test.clean()
            finally:
                if built:
                    run("docker", "image", "rm", *built, cwd=lab, env=test.env)
            results.append((suite, elapsed))
    # Temporary configuration, project images and volumes must all be gone.
    for suite, elapsed in results:
        print("PASS", suite, "on the isolated candidate CLI", f"({elapsed:.1f}s)", flush=True)


def cli():
    try:
        main()
    except (subprocess.SubprocessError, OSError, ValueError, LookupError, RuntimeError) as error:
        # Do not echo argv, Compose output, worker output or private paths.
        sys.exit(f"Candidate lab failed ({type(error).__name__}). "
                 "Check for possible partial delivery before another run.")


if __name__ == "__main__":
    cli()
