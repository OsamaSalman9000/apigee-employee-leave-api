# Employee Leave API

An Apigee proxy for listing and submitting employee leave requests. It exposes a versioned REST API, authenticates the calling application, enforces traffic limits and validates submissions before forwarding them to a mock backend.

[OpenAPI 3.0.3](openapi/openapi.yaml) · [Postman collection](postman/Employee-Leave.local.postman_collection.json) · [Architecture](docs/architecture.svg)

## Quick start with Docker Compose

From the repository root, run one command with Docker Compose v2 and Linux containers. The Apigee image targets linux/amd64. The first run downloads the emulator and Python images. No host Python installation, Postman setup, MockAPI account or Google Cloud billing is required for this path.

```sh
docker compose run --rm check
```

The command starts a dedicated Apigee Emulator and an in-memory backend. It builds a temporary proxy bundle, deploys it, provisions the demo application and uses its generated key internally. The source target stays unchanged. The command exits with a nonzero status if a check fails.

**Expected result** — `9/9 checks passed`. The checks exercise list, lookup, missing and invalid keys, invalid input, missing ID, creation, and upstream 500 and 504 responses. The last two use reserved test IDs 900500 and 900504. A synthetic 504 checks error mapping only, not a real network timeout.

The demo gateway binds to `127.0.0.1:18998`. The backend and management API have no published ports. To try a request without credentials, run `curl -i http://127.0.0.1:18998/v1/leave-requests` and expect HTTP 401. Each full run creates one synthetic record. To stop the demo and discard its data, run:

```sh
docker compose down
```

For startup failures see `docker compose logs gateway leavebackend`. Port 18998 must be free. The diagram and manual instructions below describe the alternative external backend setup.

![Request processing and fault handling in the local Apigee gateway](docs/architecture.svg)

## API surface

All operations require the calling application's consumer key in the `x-api-key` header. The manual setup listens on `http://localhost:8998`.

| Method | Path | Successful response |
| --- | --- | --- |
| GET | `/v1/leave-requests` | 200 • JSON array |
| GET | `/v1/leave-requests/{id}` | 200 • One record by positive integer ID |
| POST | `/v1/leave-requests` | 201 • Created record |

### Submit a leave request

Send the following body with `Content-Type: application/json`.

```json
{
  "employeeId": "EMP-1001",
  "leaveType": "ANNUAL",
  "startDate": "2027-02-12",
  "endDate": "2027-02-14",
  "reason": "Family vacation"
}
```

The JavaScript policy checks the employee ID pattern (`EMP-` and four digits), the leave type (`ANNUAL`, `SICK` or `UNPAID`), calendar dates and date order. Same-day requests are valid. Only `reason` is optional, with a limit of 250 characters. The proxy rejects extra fields, sets `status` to `PENDING` and adds a UTC `createdAt` timestamp. The backend assigns the record ID.

## Alternative setup with MockAPI and Postman

These commands use Windows Command Prompt from the repository root. Install Python 3.10+ and Docker Desktop with Linux containers. The deployment script uses the Python standard library. Postman is optional for manual requests.

### 1. Configure a disposable backend

Create a MockAPI resource named `leaveRequests` with an auto-generated ID, string fields for employeeId, leaveType, startDate, endDate, status and reason, and a date field for createdAt. Use synthetic records only. Create a sample record with ID 1 for the collection's lookup test.

Create `.env.backend` at the repository root. Put the full HTTPS resource URL on a single line, without quotes or a variable name. Replace the example host with your own MockAPI host.

```text
https://backend.example.invalid/api/v1/leaveRequests
```

Alternatively, set the `LEAVE_BACKEND_URL` environment variable. It takes precedence. The deployment script injects the URL into the temporary bundle. The checked-in target XML retains a placeholder. Keep `.env.backend`, local credentials and the entire `dist/` directory out of Git.

### 2. Start the emulator

For a new installation, run the following command once. If a container already owns ports 8080 and 8998, reuse it instead of starting another one.

```cmd
docker run -d --name leave-emulator -p 127.0.0.1:8080:8080 -p 127.0.0.1:8998:8998 gcr.io/apigee-release/hybrid/apigee-emulator:2.0.4
```

For subsequent starts of that container, run `docker start leave-emulator`. Wait for the management endpoint to return HTTP 200. An empty array means no proxy is deployed yet.

```cmd
curl.exe -i http://127.0.0.1:8080/v1/emulator/tree
```

### 3. Build and deploy

```cmd
python deploy.py --check
python deploy.py
```

The first command builds and checks the ZIP offline. The second rebuilds it, deploys it to the local test environment and looks for the base path in the route table. Edit the root `apiproxy/` directory for subsequent changes. Route discovery alone does not exercise the backend.

### 4. Load the test app

On a fresh emulator, prepare a separate archive with the fixture JSON files at its root. Repeat only when the test data is missing.

```cmd
python -c "import shutil; shutil.make_archive('dist/leave-test', 'zip', 'emulator/src/main/apigee/tests/leave-test')"
curl.exe -i -X POST "http://127.0.0.1:8080/v1/emulator/setup/tests" -H "Content-Type: zip" --data-binary "@dist/leave-test.zip"
```

The fixtures associate `HR-Portal-App` with `Employee-Leave-Product`. The following Windows command copies the generated consumer key to the clipboard without printing the credentials. Paste it into a private local Postman environment variable named `apiKey`, then clear the clipboard.

```cmd
powershell -NoProfile -Command "$apps = Invoke-RestMethod 'http://127.0.0.1:8080/v1/emulator/test/developerapps'; $app = $apps | Where-Object { $_.name -eq 'HR-Portal-App' }; if (-not $app.credentials[0].consumerKey) { throw 'Test key missing' }; Set-Clipboard -Value $app.credentials[0].consumerKey"
```

If the emulator restarts, check the route table and the test app again. Reload any missing resources.

## Test coverage

Import the linked Postman collection. If Local Mode requests an upgrade, use its v3 conversion. Select the environment containing `apiKey` and use the desktop app or Desktop Agent for localhost. The collection defines `baseUrl` and supplies the API key header on 15 of its 17 requests. The two authentication failure cases intentionally omit or override the key.

| Folder | Requests | Checks |
| --- | ---: | --- |
| Read checks | 8 | List, lookup, missing and invalid keys, missing ID, invalid route and unsupported methods |
| Validation | 8 | Required fields, employee ID, leave type, date order, impossible date, reason length, client-supplied status and malformed JSON |
| Writes one record | 1 | HTTP 201 and gateway-generated fields |

Use a delay of 1100 ms between requests for a functional run. The lookup tests assume ID 1 exists and 99999 does not. The final request creates a record on every run. Use a disposable backend for all tests.

### Traffic and upstream tests

- SpikeArrest is configured at 10 requests per second. A concurrent burst can trigger HTTP 429. The accepted count depends on arrival timing.
- The daily quota is 1,000 requests per application key. To exercise the quota on an isolated emulator, temporarily set the allowance to 3 per minute and send four spaced requests within the same minute. Restore the daily settings and redeploy.
- Use a controlled HTTPS stub to simulate an upstream 500 and 504. Expect 502 and 504 respectively. Also test a delayed response beyond the 10-second target I/O timeout and inspect the actual runtime fault. Restore the original backend and redeploy. These cases are separate from the 17 Postman requests.

## Fault handling

The proxy removes the API key before forwarding the request. Proxy-side rules handle credentials and traffic limits. Target-side rules translate a missing record and selected upstream failures. Handled errors carry the same identifier in `X-Correlation-ID` and `error.correlationId`.

```json
{
  "error": {
    "code": "LEAVE_REQUEST_NOT_FOUND",
    "message": "The requested leave request was not found.",
    "correlationId": "example-request-id"
  }
}
```

| HTTP | Error code | Trigger |
| --- | --- | --- |
| 400 | INVALID_REQUEST | Invalid POST body or content type |
| 401 | UNAUTHORIZED | Missing or invalid application key |
| 404 | LEAVE_REQUEST_NOT_FOUND | Backend reports a missing numeric ID |
| 404 | ROUTE_NOT_FOUND | Unsupported path reaching the proxy's fallback flow |
| 405 | METHOD_NOT_ALLOWED | Unsupported verb on a known route |
| 429 | TOO_MANY_REQUESTS | SpikeArrest or application quota exceeded |
| 502 | BAD_GATEWAY | Other mapped upstream 5xx failures |
| 504 | GATEWAY_TIMEOUT | Target fault identified as a gateway timeout |

### Implementation note

During local testing, the default authentication fault initially reached the client even when the fault condition matched. Removing the explicit new-response assignment from the error policy allowed the custom response to reach the client. The deployment script checks both the 401 and record-level 404 policy bindings in the actual ZIP before upload.

## Scope

This is a local integration demo. The key identifies a client application. There is no employee login or record-level authorization. Anyone with direct access to the mock endpoint can bypass the proxy. Keep the emulator management port local and use synthetic data only.
