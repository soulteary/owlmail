"""Exercise MCP against two local processes and a synthetic, disposable mailbox."""
import argparse
import json
from pathlib import Path
import secrets
import shutil
import subprocess

from run import PINS, equal
from servers import HERE, instance, require
from source_id import source_id

EXPECTED = HERE / "mcp-expected.json"
PROFILES = (("MailDev", "enabled"), ("OwlMail", "enabled"), ("OwlMail", "extra"),
            ("MailDev", "stdio"), ("OwlMail", "stdio"))
EXTRA = "get_attachment,check_email,mark_email_read,delete_email"


def dependencies(folder):
    lock = json.loads((HERE / "package-lock.json").read_bytes())["packages"]
    for name in ("maildev", "@maildev/mcp", "@modelcontextprotocol/sdk"):
        package = json.loads((folder / name / "package.json").read_bytes())
        require(package["name"] == name and package["version"] == lock["node_modules/" + name]["version"],
                "unexpected dependency version: " + name)
    return "@modelcontextprotocol/sdk " + lock["node_modules/@modelcontextprotocol/sdk"]["version"]


def profile(opts, node, product, mode, build):
    label = product + " " + mode
    password = secrets.token_hex(24) if product == "OwlMail" else None
    with instance(product, opts, compat=False) as server:
        if mode == "extra":
            server.command.extend(["-mcp-extra-tools", EXTRA])
        with server.running(mcp=mode != "stdio", web_password=password):
            server.send()
            env = {"HOME": str(server.folder), "TMPDIR": str(server.folder), "TZ": "UTC",
                   "TEST_VERSION": PINS[product]["version"], "TEST_BUILD": build}
            if password:
                env["TEST_PASSWORD"] = password
            check = subprocess.run(
                [node, HERE / "mcp.mjs", product, mode, str(server.web), opts.owlmail, opts.maildev.parent],
                cwd=server.folder, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=45,
            )
            # Child diagnostics can contain credentials, paths, generated IDs or MIME data.
            require(check.returncode == 0, label + " MCP check failed")
            row = json.loads(check.stdout)
        require(not server.sink.deliveries, label + " unexpectedly attempted relay")
    require((row["product"], row["profile"]) == (product, mode), "unexpected MCP profile")
    print(f"{label}: {len(row['tools'])} tools, preserves unread={row['detail_preserves_unread']}", flush=True)
    return row


def observe(opts):
    node = shutil.which("node")
    require(node, "install Node.js before running the MCP comparison")
    sdk = dependencies(opts.maildev.parent)
    build = source_id()
    rows = [profile(opts, node, product, mode, build) for product, mode in PROFILES]
    require(source_id() == build, "source inputs changed during the test")
    return {"sdk": sdk, "sample": "tests/compat/maildev/sample.eml",
            "releases": {name: PINS[name]["version"] for name in ("MailDev", "OwlMail")},
            "observations": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owlmail", type=Path, required=True)
    parser.add_argument("--maildev", type=Path, default=HERE / "node_modules" / "maildev")
    parser.add_argument("--report", type=Path, help="save a verified report at a new path")
    opts = parser.parse_args()
    opts.owlmail, opts.maildev = opts.owlmail.resolve(), opts.maildev.resolve()
    expected = json.loads(EXPECTED.read_bytes())
    actual = observe(opts)
    for row, reference in zip(actual["observations"], expected["observations"]):
        require(equal(row, reference), "MCP behavior changed: " + row["product"] + " " + row["profile"])
    require(equal(actual, expected), "MCP baseline changed")
    if opts.report:
        with opts.report.open("x", encoding="utf-8") as out:
            out.write(json.dumps(actual, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    main()
