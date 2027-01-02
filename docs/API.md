# API and verification

Run [CloudPulse](../README.md) first. All URLs are relative to `http://127.0.0.1:8000`. Send `Authorization: Bearer <operator key>` except on the public health probe and the report route, where you supply that service's token. Use JSON for request bodies. The generated [OpenAPI schema](http://127.0.0.1:8000/openapi.json) is available while the server runs.

| Method and path | Request body | Successful result |
| --- | --- | --- |
| GET /healthz | None | 200 · watchdog recent and storage readable, otherwise 503 |
| GET /api/overview | None | 200 · now, services and incidents |
| POST /api/services | `{"name":"Orders","period":30}` | 201 · id and one-time token |
| POST /api/services/{sid}/rotate | None | 200 · id and new token. Old token stops working. |
| POST /api/services/{sid}/report | `{"ok":true,"ms":90}` | 200 · accepted true |
| PUT /api/services/{sid}/drill | `{"broken":true}` or false to restore | 200 · broken state, demo only |
| PUT /api/incidents/{iid}/ack | None | 200 · acknowledged true |
| POST /api/incidents/{iid}/notes | `{"body":"Restarted worker"}` | 201 · saved true |

Names must contain 1–48 characters after trimming. The period is an integer from 5 to 3600 seconds, default 30. Notes allow 1–500 trimmed characters. The ok and broken fields require real booleans. Optional ms accepts null or an integer from 0 to 3,600,000. Extra fields are rejected.

- **401** — Missing or incorrect key, wrong token or unknown report target.
- **404** — Missing note target or incorrect service type for a drill or rotation.
- **409** — Duplicate service name or an attempt to acknowledge an inactive or missing incident.
- **422** — Request validation failure. Read the detail array for the invalid field.

## Try the API without the UI

Open a second PowerShell terminal. Use a fresh service name each time. These commands leave a registered monitor in your database. Start an agent afterward to avoid an overdue alert or use a separate lab database.

```powershell
$base = 'http://127.0.0.1:8000/api'
$key = [System.Net.NetworkCredential]::new('', (Read-Host 'Operator key' -AsSecureString)).Password
$admin = @{Authorization = "Bearer $key"}
$svc = Invoke-RestMethod "$base/services" -Method Post -Headers $admin -ContentType 'application/json' -Body '{"name":"Inventory","period":60}'
$sender = @{Authorization = "Bearer $($svc.token)"}
$url = "$base/services/$($svc.id)/report"
Invoke-RestMethod $url -Method Post -Headers $sender -ContentType 'application/json' -Body '{"ok":false,"ms":240}'
$state = Invoke-RestMethod "$base/overview" -Headers $admin
$issue = $state.incidents | Where-Object { $_.service -eq $svc.id -and $null -eq $_.resolved }
Invoke-RestMethod "$base/incidents/$($issue.id)/ack" -Method Put -Headers $admin
Invoke-RestMethod "$base/incidents/$($issue.id)/notes" -Method Post -Headers $admin -ContentType 'application/json' -Body '{"body":"Restarted test worker"}'
Invoke-RestMethod $url -Method Post -Headers $sender -ContentType 'application/json' -Body '{"ok":true,"ms":55}'
(Invoke-RestMethod "$base/overview" -Headers $admin).incidents | Where-Object { $_.id -eq $issue.id } | ConvertTo-Json -Depth 5
```

Expected result if completed within the deadline window — the matching incident has opened, acknowledged and resolved timestamps and one note. Two observations give 50% success with P95 of 55 ms. The response for a service includes id, name, period, demo (0 or 1), history (oldest first), success and p95. Use the last history entry to determine current status. Empty history means waiting.

## Reproduce the tests

From the repository root on Windows

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m unittest -v
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe browser_test.py
```

On macOS or Linux substitute `.venv/bin/python` for the Windows interpreter path. For an existing Chromium executable, set `CHROME_BIN` to its full path instead of downloading a browser. Linux may require Chromium system libraries. The tests use temporary databases. No external HTTP target is required.

| Evidence | What it checks |
| --- | --- |
| [test_app.py](../test_app.py) · nine tests | Authorization boundaries, token replacement, strict input validation, lifecycle, deadline boundary, late arrival, simultaneous failures, retention across reopening and percentile math |
| [test_demo.py](../test_demo.py) · two tests | Hosted drill guide, session isolation, reset and operator restrictions |
| [test_monitor.py](../test_monitor.py) · six tests | Watchdog freshness, timeout, transitions, deduplication, delivery retry and mocked Telegram request |
| [browser_test.py](../browser_test.py) · one scenario | Launches real Uvicorn and Chromium, signs in, simulates an outage, acknowledges it, saves literal HTML-like text, reopens the incident, restores service and creates a monitor. Probes a local 404 and 200, checks a 390-pixel viewport, waits for real silence and signs out. |
| [Three-process lab](LAB.md) | Exercises the standalone agent loop against a separate server. Stop and restart the target, then stop the agent. |

The browser test caught a UI timing bug. The editor used to close before the refreshed snapshot arrived. A fast reopen could show stale notes. The corrected flow waits for refresh before closing. The regression test reopens the incident immediately and checks the saved text.

Verified locally with Python 3.12 and headless Chromium. The HTTP test client may print a Starlette warning about httpx support. The pinned combination passed. These checks do not measure maximum throughput, long-term reliability, Windows execution or public deployment readiness.
