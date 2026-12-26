"""Extra transport controls run inside the closed network, independently of Phorge."""
import base64
import json
import sys
from http.client import HTTPConnection


def request(host, port, method, path, headers, body=None):
    conn = HTTPConnection(host, port, timeout=15)
    try:
        conn.request(method, path, body, headers)
        response = conn.getresponse()
        return response.status, response.read()
    finally:
        conn.close()


def main():
    case, api = sys.argv[1], int(sys.argv[2])
    config = json.load(sys.stdin)
    options = config["mailers"][0]["options"]
    auth = base64.b64encode(("gorge:" + options["password"]).encode()).decode()
    host = sys.argv[3] if len(sys.argv) > 3 else "owlmail"
    assert host in ("owlmail", "owlmail-verified")
    status, _ = request(host, api, "GET", "/api/v1/emails", {"Authorization": "Basic " + auth})
    assert status == 401
    headers = {"X-Service-Token": config["serviceToken"], "Content-Type": "application/json"}
    status, body = request("gorge", 7080, "GET", "/api/mailer/mailers", headers)
    assert status == 200
    assert [(item["key"], item["type"]) for item in json.loads(body)["data"]] == [("owlmail-only", "smtp")]
    message = {
        "from": {"address": "controls@example.test"},
        "to": [{"address": "a@example.test"}],
        "cc": [{"address": "b@example.test"}],
        "subject": "U2-control-" + case,
        "headers": [{"name": "X-OwlMail-Run-ID", "value": "u2-same"}],
        "textBody": "Two recipients, one run",
        "htmlBody": "<p>Two recipients, one run</p>",
    }
    if case == "domain":
        message["to"] = [{"address": "blocked@other.test"}]
        del message["cc"]
    payload = {"message": message, "mailerKeys": ["owlmail-only"]}
    status, body = request("gorge", 7080, "POST", "/api/mailer/send", headers, json.dumps(payload))
    if case == "shared":
        assert status == 200 and json.loads(body)["data"]["mailerKey"] == "owlmail-only"
    elif case == "domain":
        assert status == 422 and b"ERR_PERMANENT_FAILURE" in body
    else:
        reason = {"tls": b"x509:", "offline": b"connection refused"}[case]
        assert status == 502 and b"ERR_SEND_FAILED" in body and reason in body
    print(case, status)


if __name__ == "__main__":
    main()
