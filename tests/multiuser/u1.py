#!/usr/bin/env python3
"""Run the isolated identity and claim matrix. No host ports or production state."""
import argparse
import copy
import io
import json
import os
from pathlib import Path
import selectors
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BROWSER = "docker.io/browserless/chrome@sha256:d8a29ef947a1aa2b54bdb9e46a21075b222d0a94c193ac01092cdf883f297543"


def run(*args, cwd, data=None, timeout=90, env=None):
    return subprocess.run(args, cwd=cwd, env=env, input=data, capture_output=True, check=True, timeout=timeout).stdout


def routes(lab):
    """All paths require real forward-auth. Negative controls omit evidence only."""
    path = lab / "state/routes.yml"
    config = json.loads(path.read_text())
    http = config["http"]
    mw = http["middlewares"]
    # The post-login landing page must not bind a mailbox before our first assertion.
    mw["landing"] = {"replacePath": {"path": "/healthz"}}
    http["routers"]["app"]["middlewares"] = ["strip", "stargate", "landing"]
    for auth, fields in (("subject", ["X-Auth-User", "X-Auth-Email"]), ("missing", ["X-Auth-Email"])):
        mw[auth] = copy.deepcopy(mw["stargate"])
        mw[auth]["forwardAuth"]["authResponseHeaders"] = fields
    for name, port in (("explicit", 8080), ("verified", 8081)):
        http["services"][name] = {"loadBalancer": {"servers": [{"url": f"http://hello:{port}"}]}}
        for auth in ("stargate", "subject", "missing"):
            key = name + "-" + auth
            prefix = "/" + key
            mw[key] = {"stripPrefix": {"prefixes": [prefix]}}
            http["routers"][key] = {
                "rule": "Host(`hello.test.localhost`) && PathPrefix(`" + prefix + "/`)",
                "service": name, "entryPoints": ["web"], "middlewares": ["strip", auth, key],
            }
    path.write_text(json.dumps(config))


def archive(root, files):
    data = io.BytesIO()
    with tarfile.open(mode="w", fileobj=data) as stream:
        for file in files:
            stream.add(root / file, arcname=file, recursive=False)
    return data.getvalue()


class Lab:
    policies = ("explicit", "verified")

    def __init__(self, lab, overlays=(), variables=None):
        self.lab = lab
        self.project = json.loads((lab / "prepared.json").read_text())["project"]
        self.env = {k: os.environ[k] for k in ("HOME", "PATH", "TMPDIR", "DOCKER_HOST", "DOCKER_CONTEXT") if k in os.environ}
        self.env.update(variables or {})
        self.args = ["docker", "compose", "--progress", "plain", "-p", self.project]
        routes(lab)
        dot = lab / ".env"
        lines = dot.read_text().splitlines()
        for i, line in enumerate(lines):
            if line.startswith("COMPOSE_FILE="):
                files = json.loads(line.split("=", 1)[1])
                for path in (HERE / "compose.yaml", *overlays):
                    overlay = str(path).replace("$", "$$")
                    if overlay not in files.split(os.pathsep):
                        files += os.pathsep + overlay
                lines[i] = "COMPOSE_FILE=" + json.dumps(files)
        dot.write_text("\n".join(lines) + "\n")
        model = json.loads(self.compose("--profile", "stage", "config", "--format", "json"))
        if (model["name"] != self.project or any(s.get("ports") for s in model["services"].values())
                or not all(n.get("internal") for n in model["networks"].values())
                or any(v["type"] == "bind" for s in model["services"].values() for v in s.get("volumes", []))):
            raise ValueError("lab must be private, with no host mounts or published ports")
        self.networks = [model["networks"][key]["name"] for key in ("edge", "delivery")]

    def compose(self, *args, **kwargs):
        return run(*self.args, *args, cwd=self.lab, env=self.env, **kwargs)

    def stage(self, binary):
        self.compose("run", "--rm", "-T", "--no-deps", "stage", data=archive(self.lab / "state", [
            "users.json", "routes.yml", "provider-ca.pem", "local-smtp/smtp-cert.pem", "local-smtp/smtp-key.pem",
        ]))
        if binary is None:  # The candidate image already has a production CLI.
            return
        self.compose("run", "--rm", "-T", "--no-deps", "--entrypoint", "/bin/sh", "stage", "-ec",
                     "cd /probe; test ! -e identity.test; tar xf -; chmod 555 identity.test",
                     data=archive(binary.parent, ["identity.test"]))

    def rotate(self):
        users = json.loads((self.lab / "state/users.json").read_text())
        users[0]["mail"], users[1]["mail"] = "new@example.test", "a@example.test"
        self.compose("run", "--rm", "-T", "--no-deps", "--entrypoint", "/bin/sh", "stage", "-ec",
                     "cd /directory; test -s users.json; cat > next; chmod 644 next; mv next users.json",
                     data=json.dumps(users).encode())

    def advance(self, current, following):
        self.compose("exec", "-T", "hello", "sh", "-ec",
                     f'test "$(cat /tmp/u1-ready)" = {current}; touch /tmp/u1-{current}')
        if following:
            self.compose("exec", "-T", "hello", "sh", "-ec",
                         f'until test "$(cat /tmp/u1-ready)" = {following}; do sleep 0.2; done', timeout=40)
        else:
            # The Go test closes both backends and must exit successfully.
            proc = self.compose("ps", "--all", "--quiet", "hello").strip().decode()
            if run("docker", "wait", proc, cwd=self.lab, env=self.env, timeout=30).strip() != b"0":
                raise RuntimeError("Go component test failed")

    def check(self):
        phases = ["future", "restart", "block", "rotate", "reassign", "reopen", "finish"]

        def on_phase(phase, following):
            if phase == "rotate":
                self.rotate()
            else:
                self.advance(phase, "reassign" if following == "rotate" else following)

        self.browser("identity.cjs", phases, on_phase)

    def browser_source(self, script):
        # Keep the pinned SIM-01 login client unchanged. Select the matrix
        # before evaluating the suite in its isolated browser process.
        bootstrap = "policies.splice(0, policies.length, ..." + json.dumps(self.policies) + ");"
        return "\n".join(((HERE / "browser.cjs").read_text(), bootstrap, (HERE / script).read_text()))

    def browser(self, script, phases, on_phase):
        source = self.browser_source(script)
        name = self.project + "-browser"
        command = ["docker", "run", "--rm", "-i", "--name", name, "--network", self.networks[0],
                   "--network", self.networks[1], "--security-opt", "no-new-privileges",
                   "--cap-drop", "ALL", "--entrypoint", "node", BROWSER, "-e", source]
        with subprocess.Popen(command, cwd=self.lab, env=self.env, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, bufsize=0, stderr=subprocess.DEVNULL) as browser:
            try:
                with selectors.DefaultSelector() as events:
                    events.register(browser.stdout, selectors.EVENT_READ)
                    for i, phase in enumerate(phases):
                        result = browser.stdout.readline().strip() if events.select(160) else b""
                        if result != phase.encode():
                            line = result.removeprefix(b"failed-line-")
                            extra = " at line " + line.decode() if line.isdigit() else ""
                            raise RuntimeError("browser check failed before " + phase + extra)
                        print("Browser assertions passed before", phase, flush=True)
                        reply = on_phase(phase, phases[i+1] if i+1 < len(phases) else None)
                        message = "ok" if reply is None else json.dumps(reply)
                        browser.stdin.write((message + "\n").encode())
                if browser.wait(timeout=20) != 0:
                    raise RuntimeError("browser did not finish")
            finally:
                if browser.poll() is None:
                    subprocess.run(["docker", "stop", "--time", "3", name], cwd=self.lab, env=self.env,
                                   capture_output=True, timeout=15)
                    browser.terminate()

    def exercise(self, binary):
        try:
            self.stage(binary)
            self.compose("up", "--no-build", "-d", "--wait", "--wait-timeout", "120", timeout=240)
            self.check()
        finally:
            self.compose("--profile", "stage", "down", "--volumes", "--timeout", "8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stargate", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="owlmail-u1-") as folder:
        tmp = Path(folder)
        lab = tmp / "lab"
        binary = tmp / "identity.test"
        print("Preparing two isolated test backends", flush=True)
        run(sys.executable, ROOT / "examples/multiuser/u0/prepare.py", "--stargate", args.stargate.resolve(),
            "--out", lab, "--named-volumes", "--port", "80", cwd=ROOT)
        test = Lab(lab)
        arch = run("docker", "version", "--format", "{{.Server.Arch}}", cwd=ROOT).decode().strip()
        if arch not in ("amd64", "arm64"):
            raise ValueError("expected an amd64 or arm64 Linux container engine")
        run("go", "test", "-c", "-tags", "multiuser_u1", "-o", binary, "./cmd/owlmail",
            cwd=ROOT, env=dict(os.environ, CGO_ENABLED="0", GOOS="linux", GOARCH=arch), timeout=600)
        print("Building pinned Stargate", flush=True)
        test.compose("build", "stargate", timeout=900)
        try:
            test.exercise(binary)
        finally:
            run("docker", "image", "rm", test.project + "-stargate:local", cwd=lab, env=test.env)
    print("PASS U1 component matrix. Production acceptance remains pending.")


if __name__ == "__main__":
    try:
        main()
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        # Never include expanded Compose output, mail, or browser state.
        sys.exit(f"{error.cmd[0]} {error.cmd[1]} failed ({type(error).__name__})")
