# CloudPulse

[**Try the interactive demo**](https://cloudpulse-sachan.onrender.com/) · [Watch the 55-second walkthrough](docs/CloudPulse-Walkthrough.mp4) · No sign-in required. The free server may take a minute to wake up.

A single-operator service monitor with a built-in outage lab. Run it on a laptop, watch an HTTP service fail, acknowledge the incident, and check that recovery closes it automatically. No cloud account, paid API or frontend build required.

![CloudPulse dashboard with five simulated services and their recent checks](docs/dashboard.png)

**What the screenshot means** · Checkout is healthy now, even though three recent checks failed. Its success rate is 57/60 = 95%. The green and coral strips show the latest 40 observations. All five preloaded services are simulations.

## Try the hosted drill

Select **API Gateway → Simulate outage**. Under **Incidents**, acknowledge the new incident. Notice that only four services are healthy. Reopen the incident and choose **View service → Restore service**. Verify the recovery in the timeline. Each visitor gets a separate sandbox.

## Start locally

Use Python 3.12. If the repository is private, sign into GitHub first or use Code → Download ZIP and open the extracted folder.

```sh
git clone https://github.com/deepalisachan04/CloudPulse.git
cd CloudPulse
python -m venv .venv
```

On Windows PowerShell, use the virtual environment directly. No activation or execution policy change is necessary.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

On macOS or Linux use `python3` to create the environment if required.

```sh
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python app.py
```

Open [localhost](http://127.0.0.1:8000), paste the temporary operator key printed in the terminal and keep that terminal running. Refreshing signs you out. Stop with Ctrl+C. Data lives in `pulse.db` across restarts. A new temporary operator key is printed on each launch unless you set `PULSE_KEY`.

## Your first outage

1. Select **API Gateway → Simulate outage**. Healthy drops from five to four.
2. Open **Incidents → API Gateway → Acknowledge**. The incident remains open.
3. Reopen it, add a note such as “Reverted the test release” and save.
4. Open that incident again and choose **View service → Restore service**. Look for the recovery time in the timeline.
5. Try [the real HTTP exercise](docs/LAB.md) to see the difference between a failed check and an agent that stops sending data.

## Verification

Install `requirements-dev.txt` in the same environment and run `python -m unittest -v` with its interpreter. The 17 tests cover the operator API, isolated sandbox and independent observer. The separate [browser scenario](docs/API.md) requires Chromium.

## Study path

| Read | Practise |
| --- | --- |
| [Lab and operations](docs/LAB.md) | Run three local processes, reproduce failures, inspect the database and troubleshoot |
| [Architecture and code walkthrough](docs/DESIGN.md) | Draw the system, trace a report, derive the metrics and explain concurrency |
| [API and test guide](docs/API.md) | Make requests by hand, interpret responses and reproduce the automated tests |

## Scope

FastAPI serves a vanilla JavaScript dashboard and REST endpoints. SQLite stores observations, incidents and notes. A Python agent measures HTTP health from wherever it runs. This is a local learning project with a shared operator key. An optional [independent observer](docs/ALERTS.md) checks the watchdog and reports real incidents to the console or Telegram. Local mode uses one operator account. Keep the local operator server bound to loopback. See the design guide for scaling and security trade-offs.

## Hosted demo

The hosted version runs `uvicorn demo:app --host 0.0.0.0 --port $PORT` with one worker. Each browser receives a secure cookie pointing to an isolated temporary SQLite database with simulated services. The dashboard refresh drives simulated checks. Try a failure, acknowledge it, add a fictional note and restore the service. Reset demo clears that session. Sessions expire after about 20 minutes without an overview request or when the host restarts. The demo limits concurrent sessions to 64 and allows up to 100 incidents and 100 notes per session.

Operator login, real service registration, key rotation and agent ingestion are available only in the local app. Use the local instructions above for those features. Never enter private data in the public demo.
