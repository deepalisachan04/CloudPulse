# Monitor the monitor

The operator server runs a one-second watchdog. Its unauthenticated `GET /healthz` returns HTTP 200 after a successful tick and a read of the service table. A missing tick, a tick older than ten seconds or a database error returns 503. A stopped server cannot answer at all.

Run `monitor.py` in another terminal on the same computer. Every ten seconds it checks health and reads the authenticated overview. Two consecutive failures raise one warning. A valid snapshot clears it. A wrong operator key can also trigger this warning. Keep the observer running while restarting the server with the same key and database.

## Windows PowerShell

Start the server normally with `app.py`. In a second terminal in the same folder, use the operator key printed at startup. This prompt hides input and keeps the value out of shell history.

```powershell
$env:PULSE_KEY = [Net.NetworkCredential]::new('', (Read-Host 'Operator key' -AsSecureString)).Password
.\.venv\Scripts\python.exe monitor.py
```

On Bash, use `read -rs PULSE_KEY`, then `export PULSE_KEY` and `.venv/bin/python monitor.py`. Set PORT in both terminals if you changed it. A newly generated key requires restarting the observer with the new value.

## Optional Telegram delivery

Console alerts work without credentials. For Telegram, start a private chat with your bot and set both variables in the observer terminal before launching it. Use a private destination you control.

```powershell
$env:PULSE_BOT_TOKEN = [Net.NetworkCredential]::new('', (Read-Host 'Bot token' -AsSecureString)).Password
$env:PULSE_CHAT_ID = Read-Host 'Private chat ID'
.\.venv\Scripts\python.exe monitor.py
```

On Bash, use the same hidden prompt pattern for PULSE_BOT_TOKEN and PULSE_CHAT_ID and export both. Close the terminal when done. Never commit credentials or put them in the hosted demo.

Only real heartbeat services send incident alerts. Messages include the service name, incident number, opening reason or recovery, plus separate observer health warnings. Notes, URLs and operator keys are excluded. Telegram receives the chat ID and message. Use non-sensitive service names.

## Verify without sending messages

Leave Telegram unset. Follow [the lab](LAB.md). Stop the target, wait for the first failed report, then restart it. Expect one opening and one recovery. Stop the agent for two reporting intervals plus a polling interval to see an overdue incident. Stop CloudPulse for two polls to see the observer warning.

The observer remembers transitions in memory. On first contact it reports existing open incidents and skips resolved history. A restart may repeat an open alert. Failed deliveries retry on later polls while the event is visible. Delivery is best effort and a failing destination can delay later alerts. Restart the observer if you replace the database. A machine outage can stop both processes. Render checks the public sandbox separately at /healthz for process liveness. That endpoint does not check the local operator or guarantee uptime.
