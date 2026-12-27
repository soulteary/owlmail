"""Private child processes and a non-forwarding SMTP observer for the release comparison."""
import contextlib
import http.client
import json
from pathlib import Path
import re
import shutil
import smtplib
import socket
import socketserver
import subprocess
import tempfile
import threading
import time

HERE = Path(__file__).resolve().parent
HOST = "127.0.0.1"
SAMPLE = (HERE / "sample.eml").read_text().replace("\n", "\r\n").encode()
TO = "qa@example.test"


def require(ok, reason):
    if not ok:
        raise AssertionError(reason)


class Receiver(socketserver.StreamRequestHandler):
    """Collect envelope recipients only. Discard DATA and never forward it."""

    def handle(self):
        self.request.settimeout(50)
        self.wfile.write(b"220 localhost test receiver\r\n")
        recipients = []
        while line := self.rfile.readline(4096):
            verb = line.split()[0].upper()
            if verb == b"QUIT":
                self.wfile.write(b"221 bye\r\n")
                return
            if verb == b"MAIL":
                recipients = []
            elif verb == b"RCPT":
                recipients.append(re.search(rb"<([^>]+)>", line).group(1).decode())
            elif verb == b"DATA":
                self.wfile.write(b"354 send data\r\n")
                while True:
                    part = self.rfile.readline(4096)
                    if not part:
                        return
                    if part == b".\r\n":
                        break
                self.server.deliveries.append(recipients)
                self.server.received.set()
                if not self.server.resume.wait(45) or self.server.reject:
                    self.wfile.write(b"550 5.7.1 local test rejection\r\n")
                    continue
            self.wfile.write(b"250 localhost\r\n")


@contextlib.contextmanager
def observer():
    with socketserver.ThreadingTCPServer((HOST, 0), Receiver) as sink:
        sink.deliveries = []
        sink.received = threading.Event()
        sink.resume = threading.Event()
        sink.resume.set()
        sink.reject = False
        thread = threading.Thread(target=sink.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            yield sink
        finally:
            sink.resume.set()
            sink.shutdown()
            thread.join()


class Server:
    def __init__(self, product, options, sink, folder, *, compat=True, rules=None):
        self.product = product
        self.sink = sink
        self.folder = folder
        self.listener = folder / "listeners.json"
        (folder / "mail").mkdir()
        port = str(sink.server_address[1])
        if rules:
            (folder / "rules.json").write_text(json.dumps(rules))
        if product == "MailDev":
            node = shutil.which("node")
            require(node is not None, "install Node.js before running compatibility tests")
            self.command = [node, HERE / "start-maildev.mjs",
                            options.maildev / "dist" / "index.js", port]
            if rules:
                self.command.append(str(folder / "rules.json"))
        else:
            self.command = [
                options.owlmail, "-ip", HOST, "-web-ip", HOST, "-smtp", "0", "-web", "0",
                "-listen-info-file", self.listener, "-mail-directory", folder / "mail",
                "-outgoing-host", HOST, "-outgoing-port", port, "-outgoing-data-timeout", "45s",
            ]
            if compat:
                self.command.append("-maildev-rest-compat")
            if rules:
                self.command += ["-auto-relay", "-auto-relay-rules", folder / "rules.json"]

    @contextlib.contextmanager
    def running(self, explicit=False, *, mcp=False, web_password=None):
        command = list(self.command)
        if explicit:
            # Use a free non-default SMTP port. The Web port always comes
            # directly from the child and we verify the bound SMTP port too.
            with socket.socket() as listener:
                listener.bind((HOST, 0))
                port = listener.getsockname()[1]
            if self.product == "MailDev":
                command.extend(["", str(port)])
            else:
                command[command.index("-smtp") + 1] = str(port)
        self.listener.unlink(missing_ok=True)
        env = {"HOME": str(self.folder), "TMPDIR": str(self.folder), "TZ": "UTC"}
        if mcp:
            if self.product == "MailDev":
                env["TEST_MAILDEV_MCP"] = "1"
            else:
                command.append("-mcp-enabled")
        if web_password:
            require(self.product == "OwlMail", "unexpected web credentials")
            env.update(OWLMAIL_WEB_USER="test", OWLMAIL_WEB_PASSWORD=web_password)
        with subprocess.Popen(command, cwd=self.folder, env=env,
                              stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL) as proc:
            self.process = proc
            ready = False
            try:
                # Importing the npm package on a busy worker can exceed 15 s.
                # This startup bound is independent of all request deadlines.
                deadline = time.monotonic() + (60 if self.product == "MailDev" else 15)
                while not self.listener.is_file():
                    require(proc.poll() is None, self.product + " exited before binding")
                    require(time.monotonic() < deadline, self.product + " startup timed out")
                    time.sleep(0.04)
                info = json.loads(self.listener.read_text())
                require(info["pid"] == proc.pid, "unexpected listener owner")
                for name in ("smtp", "web"):
                    require(info[name]["host"] == HOST and info[name]["port"] > 0, "unexpected listener")
                    setattr(self, name, info[name]["port"])
                if explicit:
                    require(self.smtp == port, "unexpected explicit port")
                ready = True
                yield self
            finally:
                self.sink.resume.set()
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                if ready:
                    require(proc.returncode == 0, self.product + " exited abnormally")

    def request(self, method, path, payload=None):
        require(self.process.poll() is None, "test server stopped")
        with contextlib.closing(http.client.HTTPConnection(HOST, self.web, timeout=45)) as client:
            data = None if payload is None else json.dumps(payload)
            headers = {} if data is None else {"Content-Type": "application/json"}
            client.request(method, path, data, headers)
            result = client.getresponse()
            content = result.read()
            kind = result.getheader("Content-Type", "")
            if kind.startswith("application/json"):
                content = json.loads(content)
            return result.status, kind, content, result.headers

    def send(self, sample=SAMPLE, to=TO):
        require(self.process.poll() is None, "test server stopped")
        with smtplib.SMTP(HOST, self.smtp, local_hostname="fixture.test", timeout=12) as smtp:
            require(not smtp.sendmail("sender@example.test", [to], sample), "unexpected SMTP refusal")


@contextlib.contextmanager
def instance(product, options, **kwargs):
    with tempfile.TemporaryDirectory(prefix="owlmail-compat-") as folder, observer() as sink:
        yield Server(product, options, sink, Path(folder).resolve(), **kwargs)
