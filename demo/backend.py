"""Disposable records for the Compose demo. No public host port."""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit

BASE = "/api/v1/leaveRequests"
records = [{"id": "1", "employeeId": "EMP-1001", "leaveType": "ANNUAL",
            "startDate": "2027-01-10", "endDate": "2027-01-15",
            "status": "PENDING", "reason": "Sample leave",
            "createdAt": "2026-12-20T19:30:00Z"}]


class Backend(BaseHTTPRequestHandler):
    def reply(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlsplit(self.path).path.rstrip("/")
        if "x-api-key" in self.headers:
            return self.reply(500, "Unexpected credentials")
        if path == BASE:
            return self.reply(200, records)
        for status in (500, 504):
            if path == BASE + "/900" + str(status):
                return self.reply(status, "Synthetic upstream fault")
        for row in records:
            if path == BASE + "/" + row["id"]:
                return self.reply(200, row)
        self.reply(404, "Not found")

    def do_POST(self):
        if "x-api-key" in self.headers:
            return self.reply(500, "Unexpected credentials")
        if urlsplit(self.path).path.rstrip("/") != BASE:
            return self.reply(404, "Not found")
        try:
            if self.headers.get("Transfer-Encoding", "").lower() == "chunked":
                data = bytearray()
                while True:
                    n = int(self.rfile.readline(128).split(b";")[0], 16)
                    if n == 0:
                        break
                    if n < 0 or len(data) + n > 65536:
                        return self.reply(413, "Body too large")
                    data.extend(self.rfile.read(n))
                    self.rfile.read(2)
            else:
                n = int(self.headers.get("Content-Length", 0))
                if not 0 < n <= 65536:
                    return self.reply(400, "Invalid length")
                data = self.rfile.read(n)
            row = json.loads(data)
            if not isinstance(row, dict):
                raise ValueError()
        except ValueError:
            return self.reply(400, "Invalid payload")
        row["id"] = str(len(records)+1)
        records.append(row)
        self.reply(201, row)


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 8081), Backend).serve_forever()
