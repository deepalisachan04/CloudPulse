# How CloudPulse works

## Start with the question

A checkout page can fail even when the machine hosting it is running. CloudPulse checks the HTTP response from one agent's point of view. A second problem arises when the agent dies. The last report could stay green forever. A server-side deadline gives the monitor a way to detect silence.

A **sample** is one observation. An **incident** groups a continuous run of problems. An **acknowledgement** records that someone saw the problem. **Recovery** requires a successful observation.

## System diagram

```mermaid
flowchart TD
  Target[HTTP health endpoint] -->|response| Agent[Python agent]
  Agent -->|authenticated report| API[FastAPI]
  UI[Browser] -->|poll and act| API
  API -->|snapshot| UI
  API --> Engine[Monitoring engine]
  Timer[Watchdog] -->|due services| Engine
  Engine -->|atomic updates| DB[(SQLite)]
  DB -->|history and state| Engine
```

The agent initiates the GET to the target. Only the agent knows the target URL. The dashboard cannot direct the server to fetch arbitrary addresses. The diagram separates responsibilities. The API, watchdog and engine live in one Python process.

## Read the code in this order

1. [app.py](../app.py) starts Uvicorn on loopback. FastAPI's lifespan calls `initialize`, starts a background asyncio task and cancels it at shutdown. Static files mount after API routes so the catch-all path cannot shadow them.
2. [engine.py](../engine.py) creates tables, enables write-ahead logging and optionally seeds five services. Each gets 60 simulated observations spaced 30 seconds apart. Two synthetic outages make it possible to explore history immediately. Random latency values vary by run.
3. [web/index.html](../web/index.html) defines the sign-in form, dashboard and native dialog. [style.css](../web/style.css) switches from a grid to stacked rows below 761 pixels. [ui.js](../web/ui.js) keeps the key in memory, requests an overview, renders each service and polls every five seconds outside dialogs. A request counter prevents older responses overwriting newer snapshots. User-entered text is escaped before HTML rendering.
4. `add` creates an ID and a random service token. SQLite stores its SHA-256 digest. The raw token appears in the creation response once. `rotate` replaces only the digest. This preserves all previous observations.
5. [agent.py](../agent.py) uses a monotonic clock for elapsed time, performs a GET with a three-second socket timeout and sends JSON with the result. The default HTTP client follows redirects. Latency covers getting response headers, excluding report delivery and full body download. The agent checks final 2xx status and does not validate response content. Use trusted URLs only.
6. `report` validates the JSON model, verifies the token for the requested service, handles an overdue deadline, records the incoming observation and sets a new deadline. One SQLite transaction commits the entire change. Server time defines event order together with increasing row IDs.
7. `overview` reads a consistent snapshot and calculates metrics. `render` converts it into rows. Clicking a row opens the service or incident detail. Save actions request a new snapshot before closing the editing dialog.

## Trace an example by hand

Assume a ten-second interval. The first deadline is registration time plus 20 seconds. Times below are offsets in seconds from registration.

| Time | Event | Service | Incident | Next deadline |
| --- | --- | --- | --- | --- |
| 0 | Register | Waiting | None | 20 |
| 5 | OK, 80 ms | Healthy | None | 25 |
| 15 | Failed, 400 ms | Down | #1 opens | 35 |
| 20 | Operator acknowledges | Down | #1 acknowledged | 35 |
| 25 | Failed, 300 ms | Down | #1 remains active | 45 |
| 35 | OK, 120 ms | Healthy | #1 resolves | 55 |
| 55 | Watchdog observes silence | Down | #2 opens | None |
| 65 | OK, 90 ms | Healthy | #2 resolves | 85 |

At second 65 there are six samples. Three succeeded, so the success rate is 50%. The successful latencies sort to 80, 90, 120. Nearest-rank P95 selects rank ceil(0.95 × 3) = 3, giving 120 ms. The failed 400 ms observation is excluded. Acknowledgement has no effect on either metric.

The displayed rate is sample-based. A long silence generates one missed sample, so this rate cannot establish time-based uptime or an SLA. A service can be healthy today and still have a low recent success rate. Only the last 120 samples per service are retained. The strip shows the last 40 and the detail shows five. Missing latency displays a dash. A zero-millisecond check is valid.

## State transitions

```mermaid
stateDiagram-v2
  [*] --> Waiting
  Waiting --> Healthy: Success
  Waiting --> Open: Failure or deadline
  Healthy --> Open: Failure or deadline
  Open --> Acknowledged: Operator accepts
  Open --> Open: Further failures
  Acknowledged --> Acknowledged: Further failures
  Open --> Healthy: Success resolves
  Acknowledged --> Healthy: Success resolves
```

Open and Acknowledged both display Down on the service row. Resolved is retained in incident history. A later failure creates a new incident ID. The opening reason stays fixed even if the underlying failure changes.

### Why two detection paths?

`tick` runs roughly once a second using `asyncio.to_thread` so SQLite work does not occupy the event loop. When `now >= due`, `expire` writes a failed sample and clears the deadline. That prevents duplicate samples every second. A fresh report arms a new deadline even when the report itself says false.

A report can arrive just after its deadline but before the next tick. `report` calls the same expiry function before accepting that report. A late success can therefore open and close an incident within the same second. Its timestamp is when the lapse was detected. The system cannot infer the exact start of the outage.

Demo services use the same recording code but a different timer rule. The clock emits one synthetic sample when due. The drill changes the persisted broken flag and records an immediate sample. No simulated event sends a network request. No missing samples are backfilled while the app is stopped.

## Data model and correctness

| Table | Important columns | Relationship or invariant |
| --- | --- | --- |
| services | id, name, digest, period, due, broken | Case-insensitive unique name under SQLite NOCASE. NULL digest identifies a demo. |
| samples | id, service, at, ok, ms, reason | Many per service. Index on service and descending ID supports trimming. |
| incidents | id, service, opened, reason, acknowledged, resolved | Partial unique index permits one row per service where resolved is NULL. |
| notes | id, incident, at, body | Many per incident, including after recovery. |

`BEGIN IMMEDIATE` reserves write access before reading shared state. Two concurrent failure reports serialize. The first creates the active incident. The second inserts its sample and the unique-index conflict makes incident creation a no-op. A crash before commit rolls back the sample and transition together. A read transaction sees either side of a commit. WAL lets readers continue during a write, but SQLite still has a single writer.

Reports are not idempotent. Replaying one counts another sample. Retries of acknowledgement preserve the first timestamp and identical drill requests skip the state change. Out-of-order reports are processed by arrival order. Agent sequence numbers plus a unique service/event identifier would improve retry and ordering semantics.

## Limits and next design

- **Single point of failure.** A dead CloudPulse process cannot alert on itself. The [observer](ALERTS.md) runs separately and checks for a recent watchdog tick and readable storage. It supports console and optional Telegram delivery. A host failure still needs an outside monitor.
- **Scale.** Each overview loads all incidents and notes through multiple queries. Sorting up to 120 values per service is bounded, but incident history grows. Start by paginating incidents, batching related queries and pruning old history. At larger scale use PostgreSQL, an indexed deadline queue, worker leases and deduplicated delivery through an outbox.
- **Trust.** A shared operator key provides no individual attribution. The token digest design assumes high-entropy random tokens. Secrets travel in bearer headers. Use loopback only. Before remote access add TLS, individual accounts, roles, rate limits, audit logs and secret management. Protect the database and terminal output.
- **Signal quality.** A single failed report opens an incident. A single success resolves it. This is easy to demonstrate and can be noisy. A production policy could require consecutive failures and consecutive recoveries, with the detection delay evaluated explicitly.
- **Scope.** HTTP status alone cannot measure whether checkout completed, CPU saturation or the root cause. Additional content checks, logs and traces would answer different questions.
