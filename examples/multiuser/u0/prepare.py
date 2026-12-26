#!/usr/bin/env python3
"""Prepare a private two-user lab. Never start a service or open a release gate."""
import argparse
import json
import os
from pathlib import Path
import secrets
import ssl
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PINS = json.loads((HERE / "versions.json").read_text())
PROXY = "172.31.86.10"


def run(*args, cwd=None, stdin=None):
    # In particular, do not inherit Compose project, SMTP, or provider settings.
    env = {k: os.environ[k] for k in ("HOME", "PATH", "TMPDIR") if k in os.environ}
    return subprocess.run(args, cwd=cwd, env=env, input=stdin, capture_output=True,
                          text=True, check=True, timeout=60).stdout


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n")


def identity(source, root, project, port, mailbox_port, named_volumes):
    if (Path(run("git", "rev-parse", "--show-toplevel", cwd=source).strip()).resolve() != source
            or run("git", "rev-parse", "HEAD", cwd=source).strip() != PINS["stargate"]
            or run("git", "status", "--porcelain", "--ignored", cwd=source)):
        raise ValueError("use a fresh, clean Stargate checkout at the pinned revision")
    run(sys.executable, "-B", source / "examples/full-stack/configure.py",
        "--mode", "mail", "--output", root, "--project", project,
        "--email", "a@example.test", "--user-id", project + "-a",
        "--port", str(port), "--mailbox-port", str(mailbox_port))
    users = root / "state/users.json"
    first, = json.loads(users.read_text())
    write_json(users, [first, dict(first, user_id=project + "-b", mail="b@example.test")])
    routes = root / "state/routes.yml"
    config = json.loads(routes.read_text())
    http = config["http"]
    headers = ["X-Auth-User", "X-Auth-Email", "X-Auth-Email-Verified"]
    http["middlewares"]["strip"] = {"headers": {"customRequestHeaders": dict.fromkeys(headers, "")}}
    http["middlewares"]["stargate"]["forwardAuth"]["authResponseHeaders"] = headers
    http["routers"]["app"]["middlewares"] = ["strip", "stargate"]
    http["routers"]["auth"]["middlewares"] = ["strip"]
    write_json(routes, config)
    env = root / ".env"
    lines = env.read_text().splitlines()
    for i, line in enumerate(lines):
        if line.startswith("COMPOSE_FILE="):
            files = json.loads(line.split("=", 1)[1]) + os.pathsep + str(HERE / "compose.yaml").replace("$", "$$")
            if named_volumes:
                files += os.pathsep + str(HERE / "compose.volumes.yaml").replace("$", "$$")
            lines[i] = "COMPOSE_FILE=" + json.dumps(files)
    env.write_text("\n".join(lines) + "\n")
    compose = ["docker", "compose"]
    if named_volumes:
        compose += ["--profile", "stage"]
    model = json.loads(run(*compose, "config", "--format", "json", cwd=root))
    services = model["services"]
    if named_volumes and (services["stage"]["network_mode"] != "none"
                          or any(v["type"] == "bind" for s in services.values() for v in s.get("volumes", []))):
        raise ValueError("unexpected staging configuration")
    if (model["name"] != project or any(services[n]["image"] != PINS[n] for n in ("warden", "herald"))
            or services["warden"]["environment"]["REQUIRE_EXPLICIT_USER_ID"] != "true"
            or services["herald"]["environment"]["SMTP_HOST"] != "mailpit"
            or services["herald"]["environment"]["HERALD_TEST_MODE"] != "false"
            or services["traefik"]["networks"]["edge"]["ipv4_address"] != PROXY
            or not model["networks"]["delivery"]["internal"]
            or any(p.get("host_ip") != "127.0.0.1" for s in services.values() for p in s.get("ports", []))):
        raise ValueError("unexpected identity stack configuration")


def capture(root):
    config = root / "config"
    for folder in ("config", "gorge", "phorge", "mail", "control", "backup"):
        (root / folder).mkdir()
    password = secrets.token_hex(24)
    hashed = run("htpasswd", "-niBC", "10", "gorge", stdin=password + "\n").strip().split(":", 1)[1]
    if not hashed.startswith(("$2y$10$", "$2b$10$", "$2a$10$")):
        raise ValueError("htpasswd did not return a bcrypt hash")
    for name in ("accounts.yaml", "owlmail.yaml"):
        template = (HERE.parent / (name + ".example")).read_text()
        (config / name).write_text(template.replace("REPLACE_WITH_BCRYPT_HASH", hashed)
                                   .replace("172.20.0.2/32", PROXY + "/32"))
    # Dedicated short-lived trust anchor for this lab only. Never use the Herald CA.
    cert = config / "smtp-cert.pem"
    key = config / "smtp-key.pem"
    run("openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
        "-nodes", "-days", "7", "-subj", "/CN=owlmail", "-addext", "subjectAltName=DNS:owlmail",
        "-addext", "extendedKeyUsage=serverAuth", "-keyout", key, "-out", cert)
    ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(cert, key)
    run("openssl", "verify", "-CAfile", cert, "-verify_hostname", "owlmail", cert)
    (root / "gorge/ca.pem").write_bytes(cert.read_bytes())
    token = secrets.token_hex(32)
    # Options consumed by PhabricatorMailGorgeAdapter, not a complete Phorge deployment.
    write_json(root / "phorge/adapter-options.json", {
        "uri": "http://gorge:7080", "token": token, "timeout": 10, "supports-message-id": True,
    })
    write_json(root / "gorge/gorge.json", {
        "listenAddr": "0.0.0.0:7080", "serviceToken": token,
        "maxRetries": 0, "retryWaitSec": 0,
        "mailers": [{"key": "owlmail-only", "type": "smtp", "options": {
            "host": "owlmail", "port": "1465", "protocol": "ssl", "user": "gorge", "password": password,
        }}],
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stargate", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--port", type=int, default=18088)
    parser.add_argument("--mailbox-port", type=int, default=18025)
    parser.add_argument("--named-volumes", action="store_true", help="use the optional desktop VM staging step")
    args = parser.parse_args()
    os.umask(0o077)
    source = args.stargate.resolve(strict=True)
    root = args.out.absolute()
    if (any(parent in root.resolve().parents for parent in (source, HERE.parents[2]))
            or any(c in str(root) + str(source) + str(HERE) for c in ":\r\n")):
        parser.error("use a new directory outside both repositories, without path separators ':' or newlines")
    root.mkdir(mode=0o700)  # Refuse to overwrite, reuse or rotate an existing lab.
    project = "owlmail-u0-" + secrets.token_hex(6)
    identity(source, root, project, args.port, args.mailbox_port, args.named_volumes)
    capture(root)
    write_json(root / "prepared.json", {"project": project, "baselines": PINS,
                                        "acceptance": dict.fromkeys(["T02", "T16", "T17"], "pending")})
    print("Private A/B configuration prepared. No services started. T02/T16/T17 pending.")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(f"{Path(error.cmd[0]).name} failed ({error.returncode}). Check prerequisites and use a new output directory.")
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
        sys.exit(f"Preparation failed ({type(error).__name__}). Check paths, pins and local tools. Existing data was not replaced.")
