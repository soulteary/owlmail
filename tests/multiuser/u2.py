#!/usr/bin/env python3
"""Exercise native Phorge Calendar notifications, Gorge and two personal inboxes."""
import argparse
import json
import os
import secrets
from pathlib import Path
import subprocess
import sys
import tempfile

from u1 import HERE, ROOT, Lab, archive, run

PHORGE = HERE / "phorge"


def build_gorge(source, binary, env):
    pin = json.loads((ROOT / "examples/multiuser/u0/versions.json").read_text())["gorge"]
    if (run("git", "rev-parse", "HEAD", cwd=source).decode().strip() != pin
            or run("git", "status", "--porcelain", "--untracked-files=all", cwd=source)):
        raise ValueError("use a clean checkout of the pinned Gorge revision")
    run("go", "build", "-mod=readonly", "-buildvcs=true", "-o", binary, "./cmd/gorge-mailer",
        cwd=source / "go", env=dict(env, GOWORK="off", GOFLAGS=""), timeout=900)
    info = run("go", "version", "-m", binary, cwd=ROOT).decode().splitlines()
    if ("\tbuild\tvcs.revision=" + pin not in info or "\tbuild\tvcs.modified=false" not in info
            or run("git", "status", "--porcelain", "--untracked-files=all", cwd=source)):
        raise RuntimeError("missing clean Gorge build evidence")
    print("Gorge", pin, "vcs.modified=false", flush=True)


class NotificationLab(Lab):
    smtp_hosts = {"explicit": ("owlmail", "hello"), "verified": ("owlmail", "hello")}

    def __init__(self, lab, overlays=(), variables=None):
        name = json.loads((lab / "prepared.json").read_text())["project"]
        self.image = name + "-phorge:local"
        super().__init__(lab, (HERE / "compose.notifications.yaml", PHORGE / "compose.phorge.yaml", *overlays),
                         {"PHORGE_IMAGE": self.image, **(variables or {})})
        self.reports = {}

    def stage_delivery(self, binary):
        self.stage(binary)
        fault = self.lab / "uncertain"
        fault.mkdir()
        run("openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
            "-nodes", "-days", "1", "-subj", "/CN=uncertain", "-addext", "subjectAltName=DNS:uncertain",
            "-addext", "extendedKeyUsage=serverAuth", "-keyout", "smtp-key.pem", "-out", "smtp-cert.pem",
            cwd=fault)
        self.compose("run", "--rm", "-T", "--no-deps", "--entrypoint", "/bin/sh", "stage", "-ec",
                     "cd /probe; test ! -e gorge-mailer; tar xf -; chmod 555 gorge-mailer",
                     data=archive(binary.parent, ["gorge-mailer"]))
        self.compose("run", "--rm", "-T", "--no-deps", "--entrypoint", "/bin/sh", "stage", "-ec",
                     """umask 077
                     cd /tmp
                     tar xf -
                     test ! -e /ingress/accounts.yaml
                     mkdir /mailer/empty
                     cp config/* /ingress/
                     cp gorge/* /mailer/
                     cp uncertain/* /uncertain/
                     cat uncertain/smtp-cert.pem >> /mailer/ca.pem
                     chmod 600 /uncertain/* /ingress/* /mailer/*.pem /mailer/*.json
                     chown 10001:10001 /uncertain/* /ingress/* /mailer/*""",
                     data=archive(self.lab, ["uncertain/smtp-cert.pem", "uncertain/smtp-key.pem",
                                             "config/accounts.yaml", "config/smtp-cert.pem",
                                             "config/smtp-key.pem", "gorge/gorge.json", "gorge/ca.pem"]))

    def configure(self, policy, failure=None):
        # Each batch is fully drained before the next backend is selected.
        # Phorge always targets one fixed Gorge URL. Never install a fallback.
        config = json.loads((self.lab / "gorge/gorge.json").read_text())
        options = config["mailers"][0]["options"]
        options["host"], wrong_name = self.smtp_hosts[policy]
        options["port"] = {"explicit": "1465", "verified": "1466"}[policy]
        if failure == "uncertain":
            config.update(maxRetries=2, retryWaitSec=1)
            options.update(host="uncertain", port="1468", user="test", password=secrets.token_hex(16))
        if failure == "tls":
            options["host"] = wrong_name  # Same endpoint, name absent from its certificate.
        if failure == "offline":
            options["port"] = "1467"  # Reserved unused test port.
        self.compose("run", "--rm", "-T", "--no-deps", "--entrypoint", "/bin/sh", "stage", "-ec",
                     "umask 077; cd /mailer; cat > next; chown 10001:10001 next; mv next gorge.json",
                     data=json.dumps(config).encode())
        self.compose("restart", "gorge")
        self.compose("exec", "-T", "gorge", "sh", "-ec",
                     "until wget -q -O /dev/null http://127.0.0.1:7080/readyz; do sleep 0.2; done", timeout=30)

    def control(self, policy, case):
        code = (HERE / "controls.py").read_text()
        result = self.compose("run", "--rm", "-T", "--no-deps", "controls", code, case,
                              {"explicit": "8080", "verified": "8081"}[policy], self.smtp_hosts[policy][0],
                              data=(self.lab / "gorge/gorge.json").read_bytes())
        expected = {"domain": 422, "shared": 200, "tls": 502, "offline": 502}[case]
        if result.strip() != f"{case} {expected}".encode():
            raise RuntimeError("transport control failed: " + case)
        print(policy, case, expected, flush=True)

    def notify(self, period, policy):
        batch = period + "-" + policy
        raw = self.compose("exec", "-T", "phorge", "/lab/control", "notify", batch, timeout=120)
        report = json.loads(raw)
        if (report["batch"] != batch or report["publish"] != 3 or report["send"] != 4
                or set(report["events"]) != {"A", "B", "AB"}):
            raise RuntimeError("unexpected worker report")
        self.reports[batch] = report["events"]
        print(batch, "3 events, 4 completed mail tasks", flush=True)

    def after_login(self, phase, _following):
        if phase == "finish":
            self.advance("finish", None)
            return
        for policy in ("explicit", "verified"):
            self.configure(policy)
            self.notify("post", policy)
            for case in ("shared", "domain", "tls", "offline"):
                if case in ("tls", "offline"):
                    self.configure(policy, case)
                self.control(policy, case)
        self.configure("verified", "uncertain")
        token = json.loads((self.lab / "gorge/gorge.json").read_text())["serviceToken"]
        result = self.compose("run", "--rm", "-T", "--no-deps", "--use-aliases", "controls",
                              (HERE / "uncertain.py").read_text(), data=(token + "\n").encode())
        if result.strip() != b"uncertain 502":
            raise RuntimeError("ambiguous delivery result was not preserved")
        print("uncertain 502, one DATA submission, reconcile before retry", flush=True)
        return self.reports

    def exercise(self, binary):
        try:
            self.stage_delivery(binary)
            self.compose("up", "--no-build", "-d", "--wait", "--wait-timeout", "150", timeout=260)
            token = json.loads((self.lab / "gorge/gorge.json").read_text())["serviceToken"]
            self.compose("exec", "-T", "phorge", "/lab/control", "init", data=(token + "\n").encode(), timeout=240)
            self.notify("pre", "explicit")
            self.compose("exec", "-T", "hello", "sh", "-ec", "umask 077; cat > /tmp/u2-retained.json",
                         data=json.dumps(self.reports["pre-explicit"]).encode())
            self.configure("verified")
            self.notify("pre", "verified")
            self.browser("notifications.cjs", ["post", "finish"], self.after_login)
        finally:
            self.compose("--profile", "stage", "down", "--volumes", "--timeout", "8", timeout=120)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stargate", type=Path, required=True)
    parser.add_argument("--gorge", type=Path, required=True)
    parser.add_argument("--phorge", type=Path, help="clean pinned Phorge checkout, otherwise fetched")
    args = parser.parse_args()
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="owlmail-u2-") as folder:
        tmp = Path(folder)
        lab = tmp / "lab"
        binary = tmp / "identity.test"
        run(sys.executable, ROOT / "examples/multiuser/u0/prepare.py", "--stargate", args.stargate.resolve(),
            "--out", lab, "--named-volumes", "--port", "80", cwd=ROOT)
        test = NotificationLab(lab)
        arch = run("docker", "version", "--format", "{{.Server.Arch}}", cwd=ROOT).decode().strip()
        if arch not in ("amd64", "arm64"):
            raise ValueError("expected an amd64 or arm64 Linux container engine")
        env = dict(os.environ, CGO_ENABLED="0", GOOS="linux", GOARCH=arch)
        build_gorge(args.gorge.resolve(), tmp / "gorge-mailer", env)
        run("go", "test", "-c", "-tags", "multiuser_u1,multiuser_u2", "-o", binary, "./cmd/owlmail",
            cwd=ROOT, env=env, timeout=600)
        print("Building pinned Phorge and Stargate", flush=True)
        run(sys.executable, PHORGE / "build.py", "--work", tmp / "build", "--image", test.image,
            "--gorge", args.gorge.resolve(), *(["--phorge", args.phorge.resolve()] if args.phorge else []),
            cwd=ROOT, timeout=1200)
        try:
            test.compose("build", "stargate", timeout=900)
            try:
                test.exercise(binary)
            finally:
                run("docker", "image", "rm", test.project + "-stargate:local", cwd=lab, env=test.env)
        finally:
            run("docker", "image", "rm", test.image, cwd=lab, env=test.env)
    print("PASS U2 notification component matrix. Production acceptance remains pending.")


if __name__ == "__main__":
    try:
        main()
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        # Never include expanded Compose output, mail, credentials or browser state.
        sys.exit(f"{error.cmd[0]} {error.cmd[1]} failed ({type(error).__name__}). "
                 "An interrupted delivery may have succeeded. Reconcile before retrying.")
