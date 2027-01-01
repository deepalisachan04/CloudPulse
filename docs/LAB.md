# Lab · Diagnose two different failures

Start from the [README](../README.md). Keep three PowerShell terminals open in the project directory. Terminal A runs CloudPulse, B runs a small website and C runs the monitor agent. You can do this offline once the Python packages are installed.

## 1. Create a local target in B

```powershell
New-Item -ItemType Directory -Force demo-site
Set-Content demo-site/index.html 'Orders API is ready'
python -m http.server 8765 --bind 127.0.0.1 --directory demo-site
```

Visit [the test site](http://127.0.0.1:8765/) and expect a short message. Serving just this directory keeps the project database out of the test website.

## 2. Connect the agent in C

Prepare these commands first. In the dashboard click **Add service**, enter **Orders**, choose **5** seconds and click **Create service**. The timer begins now. Substitute the numeric ID shown in the dialog for 6. Copy the one-time service token. The prompt below keeps the token out of shell history.

```powershell
$env:HEALTH_URL = 'http://127.0.0.1:8765/'
$env:REPORT_URL = 'http://127.0.0.1:8000/api/services/6/report'
$env:PERIOD = '5'
$env:SERVICE_TOKEN = [System.Net.NetworkCredential]::new('', (Read-Host 'Service token' -AsSecureString)).Password
python agent.py
```

For Bash, run the same server command in B with an existing empty `demo-site` folder and a file named `index.html`. In C use

```bash
export HEALTH_URL=http://127.0.0.1:8765/
export REPORT_URL=http://127.0.0.1:8000/api/services/6/report
export PERIOD=5
read -rs -p 'Service token: ' SERVICE_TOKEN
export SERVICE_TOKEN
python3 agent.py
```

The agent only needs Python's standard library. Look for `Sent {'ok': True, 'ms': ...}` and a healthy row. An initial overdue incident is normal if setup takes ten seconds or more. It resolves on the first successful report. Close the dialog to resume automatic dashboard polling.

## 3. Break one component at a time

| Action | Observe | What it establishes |
| --- | --- | --- |
| Stop B using Ctrl+C and leave C running | C sends false. The incident trigger says Reported failure. | The agent reached CloudPulse but could not obtain a healthy HTTP response. |
| Leave B stopped for three checks | Three failed samples and one open incident | The event count and incident count answer different questions. |
| Acknowledge the incident and write “Test site stopped” | Status changes to Acknowledged, service stays down | An operator saw the problem. The target still needs attention. |
| Restart B with its last server command | The next successful check resolves the incident | Recovery follows evidence. |
| Stop C while B still works | After two intervals plus scheduling and UI delay, Heartbeat overdue appears | CloudPulse lost visibility. The website itself can still be healthy. |
| Restart C with `python agent.py` in the same terminal | The new incident resolves | Silence and an explicit failure both return to healthy through a successful report. |

On a five-second interval allow roughly 16 seconds for silence to appear in the UI. Background browser tabs, slow probes or contention can increase this. Times use your browser's timezone. An open detail dialog is a snapshot. Close and reopen it for fresh results.

## 4. Inspect the evidence

In another terminal from the project folder run `python -m sqlite3 pulse.db` with Python 3.12. Paste these read-only queries one at a time. Use `.quit` to leave.

```sql
SELECT id,name,period,datetime(due,'unixepoch') FROM services;
SELECT at,ok,ms,reason FROM samples
WHERE service=(SELECT id FROM services WHERE name='Orders')
ORDER BY id DESC LIMIT 8;
SELECT i.id,s.name,i.reason,i.resolved-i.opened AS observed_seconds
FROM incidents i JOIN services s ON s.id=i.service ORDER BY i.id DESC;
SELECT incident,body FROM notes ORDER BY id DESC LIMIT 5;
```

A NULL duration means the incident remains active. A zero duration can mean two events happened during the same second. Database timestamps are epoch seconds. SQLite's datetime expression above displays UTC.

## Operations

| Setting for A | Default | Purpose |
| --- | --- | --- |
| `PULSE_DB` | pulse.db | Local SQLite file. Use a different path for a fresh lab without overwriting history. |
| `PULSE_DEMO` | 1 | Set to 0 with a fresh database for real services only. Existing demo rows remain in an existing database. |
| `PULSE_KEY` | random per launch | For a stable key use a long random ASCII secret with no surrounding spaces. Minimum 16 characters. |
| `PORT` | 8000 | If busy, choose another port and update the browser URL and REPORT_URL. |

Example for a separate workspace in A, after stopping the server

```powershell
$env:PULSE_DEMO = '0'
$env:PULSE_DB = 'clean.db'
.\.venv\Scripts\python.exe app.py
```

- **401** — Operator keys open the dashboard. Service tokens authorize only their matching report path. If lost, select the service, choose Rotate token and update C. The previous token stops working immediately.
- **Repeated overdue alerts** — Match PERIOD to the configured interval. Check whether C is running and whether it prints Sent. Sent means CloudPulse accepted the observation. Check the ok value to determine target health.
- **No changes** — Check the Updated time. Close the detail dialog. Verify A is running. Re-enter the new key after a server restart.
- **Backup** — Stop A cleanly and copy the database and any associated WAL files together to private storage. Restore to a separate path and set PULSE_DB. Never commit local data or credentials.
- **Cleanup** — Stop all three processes. Close C to discard the environment token. The service stays registered and will become overdue next time A runs without its agent. Use a fresh DB for another session. Service deletion is intentionally absent from this version.
