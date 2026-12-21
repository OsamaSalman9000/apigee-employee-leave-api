"""Build, deploy, provision and exercise a dedicated local Apigee emulator."""
import json
import shutil
import time
import xml.etree.ElementTree as ET
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory

from deploy import NAME, BASE, SRC, validate

ADMIN = "/v1/emulator/"
API = "/" + BASE
BACKEND = "/api/v1/leaveRequests"


def call(port, path, body=None, headers=None):
    host = "leavebackend" if port == 8081 else "gateway"
    conn = HTTPConnection(host, port, timeout=90 if body is not None else 8)
    try:
        conn.request("GET" if body is None else "POST", path, body, headers or {})
        response = conn.getresponse()
        raw = response.read()
        try:
            data = json.loads(raw) if raw else None
        except ValueError:
            data = None
        return response.status, data
    finally:
        conn.close()


def wait(label, probe, timeout=180):
    print("Waiting for", label, flush=True)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            result = probe()
            if result:
                return result
        except (OSError, HTTPException):
            pass
        time.sleep(2)
    raise SystemExit("Timeout waiting for " + label + ". Check docker compose logs gateway leavebackend")


def bundles(root):
    stage = root / SRC
    proxy = stage / "apiproxies" / NAME / "apiproxy"
    shutil.copytree("apiproxy", proxy)
    shutil.copytree("environment", stage / "environments/test")
    for sub in ("sharedflows", "tests"):
        (stage / sub).mkdir()
    target = proxy / "targets/default.xml"
    doc = ET.parse(target)
    doc.find("./HTTPTargetConnection/URL").text = "http://leavebackend:8081" + BACKEND
    doc.write(target, encoding="utf-8", xml_declaration=True)
    archive = Path(shutil.make_archive(str(root / "proxy"), "zip", root, "src"))
    validate(archive)
    fixtures = Path(shutil.make_archive(str(root / "test"), "zip", "fixtures"))
    return archive.read_bytes(), fixtures.read_bytes()


def upload(action, data):
    status, _ = call(8080, ADMIN + action, data, {"Content-Type": "zip"})
    if status != 200:
        raise SystemExit(f"{action} failed (HTTP {status}). Check docker compose logs gateway")
    print("PASS", action)


def get_key():
    status, apps = call(8080, ADMIN + "test/developerapps")
    if status == 204:
        return None
    if status != 200 or not isinstance(apps, list):
        raise SystemExit(f"Cannot read demo apps (HTTP {status})")
    for app in apps:
        if app.get("name") == "HR-Portal-App":
            for cred in app.get("credentials", []):
                if cred.get("status") == "approved" and cred.get("consumerKey"):
                    return cred["consumerKey"]


def main():
    with TemporaryDirectory() as tmp:
        proxy, fixtures = bundles(Path(tmp))
    wait("local backend", lambda: call(8081, BACKEND)[0] == 200)
    wait("Apigee", lambda: call(8080, ADMIN + "tree")[0] == 200)
    upload("deploy?environment=test", proxy)
    if not get_key():
        upload("setup/tests", fixtures)
    key = wait("app credentials", get_key, 45)
    headers = {"x-api-key": key, "Content-Type": "application/json"}
    wait("authenticated GET", lambda: call(8998, API, headers=headers)[0] == 200, 75)
    valid = {"employeeId": "EMP-1001", "leaveType": "ANNUAL",
             "startDate": "2027-02-12", "endDate": "2027-02-14"}
    checks = [
        ("list", "", headers, None, 200, None),
        ("lookup", "/1", headers, None, 200, None),
        ("missing key", "", {}, None, 401, "UNAUTHORIZED"),
        ("invalid key", "", {"x-api-key": "invalid-key"}, None, 401, "UNAUTHORIZED"),
        ("validation", "", headers, {}, 400, "INVALID_REQUEST"),
        ("missing ID", "/99999", headers, None, 404, "LEAVE_REQUEST_NOT_FOUND"),
        ("create", "", headers, valid, 201, None),
        ("upstream 500", "/900500", headers, None, 502, "BAD_GATEWAY"),
        ("upstream 504", "/900504", headers, None, 504, "GATEWAY_TIMEOUT"),
    ]
    failures = 0
    for title, suffix, auth, payload, expected, code in checks:
        time.sleep(0.5)
        raw = None if payload is None else json.dumps(payload).encode()
        status, data = call(8998, API + suffix, raw, auth)
        ok = status == expected
        if code:
            error = data.get("error") if isinstance(data, dict) else None
            ok = ok and isinstance(error, dict) and error.get("code") == code and error.get("correlationId")
        elif title == "list":
            ok = ok and isinstance(data, list) and len(data) > 0
        elif title == "lookup":
            ok = ok and isinstance(data, dict) and data.get("id") == "1"
        else:
            ok = ok and isinstance(data, dict) and data.get("status") == "PENDING" and data.get("createdAt")
        print("PASS" if ok else "FAIL", title, f"HTTP {status} (expected {expected})")
        failures += int(not ok)
    print(f"{len(checks)-failures}/{len(checks)} checks passed")
    if failures:
        raise SystemExit(1)
    print("Demo ready at http://127.0.0.1:18998" + API)


if __name__ == "__main__":
    main()
