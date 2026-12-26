"""Private U2 control. Lose the final SMTPS reply after one complete DATA."""
import json
import socket
import ssl
import sys
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection


def submit(token):
    message = {
        "from": {"address": "controls@example.test"},
        "to": [{"address": "a@example.test"}],
        "subject": "U2-control-uncertain",
        "textBody": "One submission, no final acknowledgement.",
    }
    payload = {"message": message, "mailerKeys": ["owlmail-only"]}
    headers = {"X-Service-Token": token, "Content-Type": "application/json"}
    conn = HTTPConnection("gorge", 7080, timeout=15)
    try:
        conn.request("POST", "/api/mailer/send", json.dumps(payload), headers)
        response = conn.getresponse()
        body = json.loads(response.read())
        return (response.status == 502 and "data" not in body
                and body["error"]["code"] == "ERR_OUTCOME_UNKNOWN"
                and "smtp data acceptance unknown" in body["error"]["message"])
    finally:
        conn.close()


def receive(client):
    # A single synthetic session from the pinned Gorge SMTPS adapter. Accept
    # the fixture's AUTH command without decoding or logging its payload.
    with client.makefile("rb") as stream:
        client.sendall(b"220 uncertain ESMTP\r\n")
        if not stream.readline(1024).startswith(b"EHLO "):
            raise ValueError
        client.sendall(b"250-uncertain\r\n250 AUTH PLAIN\r\n")
        if not stream.readline(1024).startswith(b"AUTH PLAIN "):
            raise ValueError
        client.sendall(b"235 OK\r\n")
        for command in (b"MAIL FROM:<controls@example.test>\r\n", b"RCPT TO:<a@example.test>\r\n"):
            if stream.readline(1024) != command:
                raise ValueError
            client.sendall(b"250 OK\r\n")
        if stream.readline(1024) != b"DATA\r\n":
            raise ValueError
        client.sendall(b"354 Send message\r\n")
        found = False
        for _ in range(128):
            line = stream.readline(1024)
            if not line.endswith(b"\r\n"):
                raise ValueError
            if line == b".\r\n" and found:
                return  # Close immediately, with no final 250 or rejection.
            if line == b"Subject: U2-control-uncertain\r\n":
                found = True
        raise ValueError


def main():
    token = sys.stdin.readline().strip()
    if not token:
        raise ValueError
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain("/ingress/smtp-cert.pem", "/ingress/smtp-key.pem")
    # Gorge retries synchronously. Keep accepting throughout the HTTP request,
    # then watch for an unexpected additional connection after its response.
    transactions = 0
    with socket.create_server(("0.0.0.0", 1468)) as server, ThreadPoolExecutor(1) as pool:
        server.settimeout(0.2)
        result = pool.submit(submit, token)
        while not result.done():
            try:
                conn, _ = server.accept()
            except socket.timeout:
                continue
            with conn:
                conn.settimeout(5)
                with tls.wrap_socket(conn, server_side=True) as client:
                    receive(client)
                    transactions += 1
        if not result.result() or transactions != 1:
            raise ValueError
        server.settimeout(2)
        try:
            extra, _ = server.accept()
        except socket.timeout:
            print("uncertain 502")
            return
        extra.close()
        raise ValueError


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # Never print HTTP errors, message bodies, AUTH bytes or the token.
        sys.exit("uncertain delivery control failed")
