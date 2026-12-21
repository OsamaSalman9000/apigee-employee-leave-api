"""Build and deploy the Employee Leave proxy to the local test emulator."""
import argparse
import json
import shutil
import tempfile
import xml.etree.ElementTree as ET
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from zipfile import ZipFile, BadZipFile

ROOT = Path(__file__).resolve().parent
NAME = "employee-leave-api-v1"
BASE = "v1/leave-requests"
SRC = Path("src/main/apigee")


def validate(archive):
    prefix = f"src/main/apigee/apiproxies/{NAME}/apiproxy/"
    with ZipFile(archive) as z:
        docs = {}
        for path in z.namelist():
            if path.startswith(prefix) and path.endswith(".xml"):
                try:
                    docs[path[len(prefix):]] = ET.fromstring(z.read(path))
                except ET.ParseError as exc:
                    raise ValueError(f"{path}: {exc}") from exc
        manifest = docs[NAME + ".xml"]
        policies = {p.get("name") for path, p in docs.items()
                    if path.startswith("policies/")}
        for node in manifest.findall("./Policies/Policy"):
            if (node.text or "").strip() not in policies:
                raise ValueError(f"Missing policy: {node.text}")
        for folder, policy in [("proxies", "AM-Unauthorized"),
                               ("targets", "AM-LeaveRequestNotFound")]:
            path = folder + "/default.xml"
            endpoint = docs[path]
            for step in endpoint.findall(".//Step/Name"):
                if (step.text or "").strip() not in policies:
                    raise ValueError(f"{path}: unknown policy {step.text}")
            names = endpoint.findall("./FaultRules/FaultRule/Step/Name")
            if not any((n.text or "").strip() == policy for n in names):
                raise ValueError(f"{path}: missing FaultRule for {policy}")
            if docs[f"policies/{policy}.xml"].find("AssignTo") is not None:
                raise ValueError(f"Unexpected AssignTo in {policy}. Check your saved source.")
            print(f"PASS {path} -> {policy}")


def configure_backend(target):
    """Inject the local destination into the temporary bundle only."""
    from os import environ
    from urllib.parse import urlsplit

    url = environ.get("LEAVE_BACKEND_URL", "").strip()
    config = ROOT / ".env.backend"
    if not url and config.is_file():
        url = config.read_text(encoding="utf-8-sig").strip()
    parts = urlsplit(url)
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None
            or parts.query or parts.fragment or any(c.isspace() for c in url)
            or parts.hostname.endswith(".invalid")):
        raise ValueError("Set LEAVE_BACKEND_URL or put one full HTTPS resource URL in .env.backend")
    doc = ET.parse(target, parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))
    node = doc.find("./HTTPTargetConnection/URL")
    if node is None or node.text.strip() != "https://backend.example.invalid/api/v1/leaveRequests":
        raise ValueError("Expected the placeholder URL in targets/default.xml")
    node.text = url.rstrip("/")
    doc.write(target, encoding="utf-8", xml_declaration=True)


def build():
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    result = dist / "emulator.zip"
    with tempfile.TemporaryDirectory(dir=dist) as tmp:
        stage = Path(tmp) / SRC
        workspace = ROOT / "emulator" / SRC
        shutil.copytree(ROOT / "apiproxy", stage / "apiproxies" / NAME / "apiproxy")
        configure_backend(stage / "apiproxies" / NAME / "apiproxy" / "targets" / "default.xml")
        env = Path("environments/test")
        shutil.copytree(workspace / env, stage / env)
        json.loads((stage / env / "deployments.json").read_bytes())
        if (workspace / "sharedflows").is_dir():
            shutil.copytree(workspace / "sharedflows", stage / "sharedflows")
        else:
            (stage / "sharedflows").mkdir()
        (stage / "tests").mkdir()
        archive = Path(shutil.make_archive(str(Path(tmp) / "bundle"), "zip", tmp, "src"))
        validate(archive)
        archive.replace(result)
    print(f"Built {result}")
    return result


def request(path, data=None):
    conn = HTTPConnection("127.0.0.1", 8080, timeout=60)
    try:
        headers = {"Content-Type": "zip"} if data is not None else {}
        conn.request("POST" if data is not None else "GET",
                     "/v1/emulator/" + path, data, headers)
        response = conn.getresponse()
        body = response.read()
        if response.status != 200:
            raise ValueError(f"HTTP {response.status}: {body[:800].decode(errors='replace')}")
        return json.loads(body)
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Build and validate offline only")
    args = parser.parse_args()
    archive = build()
    if args.check:
        return
    revision = request("deploy?environment=test", archive.read_bytes())["revision"]
    print(f"Deployment accepted. Revision {revision}")
    if not any(p.get("application") == NAME and p.get("basePath", "").strip("/") == BASE
               for p in request("tree")):
        raise ValueError("Deployment accepted but route not yet found. Check /v1/emulator/tree.")
    print(f"Route found: http://localhost:8998/{BASE}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, HTTPException, BadZipFile) as exc:
        raise SystemExit(f"ERROR: {exc}")
