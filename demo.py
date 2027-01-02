"""Free hosted sandbox. Never mounts the operator API or reads its database."""
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import Drill, Note
from engine import demo_sample, initialize, overview, tick, transaction

WEB = Path(__file__).parent / "web"
sessions = {}
cookie = "__Host-cloudpulse"


def cleanup():
    now = time.monotonic()
    for key, (folder, touched) in list(sessions.items()):
        if now - touched > 1200:
            sessions.pop(key)
            folder.cleanup()


@asynccontextmanager
async def lifespan(app):
    async def sweep():
        while True:
            cleanup()
            await asyncio.sleep(60)
    task = asyncio.create_task(sweep())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        for folder, _ in sessions.values():
            folder.cleanup()
        sessions.clear()


app = FastAPI(lifespan=lifespan, openapi_url=None)


@app.middleware("http")
async def protect(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'"
    return response


@app.get("/healthz")
async def health():
    return {"status": "ok"}


# Requests run in one worker. Session lookup and short SQLite operations
# contain no await points, so cleanup cannot remove a database mid-operation.
@app.get("/api/overview")
async def snapshot(request: Request):
    key = request.cookies.get(cookie)
    cleanup()
    if key not in sessions:
        if len(sessions) >= 64:
            raise HTTPException(503, "Demo busy. Try again later.")
        key = secrets.token_urlsafe(32)
        folder = TemporaryDirectory()
        initialize(Path(folder.name) / "demo.db", True)
    else:
        folder, _ = sessions[key]
    sessions[key] = folder, time.monotonic()
    path = Path(folder.name) / "demo.db"
    tick(path)
    with transaction(path, False) as db:
        response = JSONResponse(overview(db))
    response.set_cookie(cookie, key, secure=True, httponly=True, samesite="strict", max_age=1200)
    return response


def workspace(request):
    item = sessions.get(request.cookies.get(cookie))
    if not item or time.monotonic() - item[1] > 1200:
        raise HTTPException(409, "Demo expired. Reload to start again.")
    return transaction(Path(item[0].name) / "demo.db")


@app.put("/api/services/{sid}/drill")
async def drill(request: Request, sid: int, data: Drill):
    with workspace(request) as db:
        row = db.execute("SELECT * FROM services WHERE id=?", (sid,)).fetchone()
        if not row:
            raise HTTPException(404, "Unknown demo service")
        if row["broken"] != data.broken:
            if db.execute("SELECT count(*) FROM incidents").fetchone()[0] >= 100 and data.broken:
                raise HTTPException(409, "Demo limit reached. Reset demo to continue.")
            db.execute("UPDATE services SET broken=? WHERE id=?", (data.broken, sid))
            demo_sample(db, {**row, "broken": data.broken}, int(time.time()))
    return {"broken": data.broken}


@app.put("/api/incidents/{iid}/ack")
async def ack(request: Request, iid: int):
    with workspace(request) as db:
        if not db.execute("""UPDATE incidents SET acknowledged=coalesce(acknowledged,?)
                             WHERE id=? AND resolved IS NULL""", (int(time.time()), iid)).rowcount:
            raise HTTPException(409, "Incident no longer active")
    return {"acknowledged": True}


@app.post("/api/incidents/{iid}/notes", status_code=201)
async def note(request: Request, iid: int, data: Note):
    with workspace(request) as db:
        if not db.execute("SELECT 1 FROM incidents WHERE id=?", (iid,)).fetchone():
            raise HTTPException(404, "Unknown incident")
        if db.execute("SELECT count(*) FROM notes").fetchone()[0] >= 100:
            raise HTTPException(409, "Demo limit reached. Reset demo to continue.")
        db.execute("INSERT INTO notes(incident,at,body) VALUES(?,?,?)", (iid, int(time.time()), data.body))
    return {"saved": True}


@app.post("/api/reset")
async def reset(request: Request):
    item = sessions.pop(request.cookies.get(cookie), None)
    if item:
        item[0].cleanup()
    response = JSONResponse({"reset": True})
    response.delete_cookie(cookie, secure=True, httponly=True, samesite="strict")
    return response


@app.get("/")
async def home():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(html.replace('<html lang="en">','<html lang="en" data-demo>').replace(
        'id="login"', 'id="login" hidden').replace('id="dashboard" hidden>',
        'id="dashboard" hidden><p><b>Interactive demo</b> · Try API Gateway → Simulate outage, then open Incidents to acknowledge it. '
        'Use fictional notes only. This session is temporary.</p>'
        '<details><summary>How to finish the drill</summary><p>Reopen the incident, save a note, reopen it and select '
        'View service → Restore service. Check the timeline for recovery. Reset demo starts over.</p>'
        '<p><a href="https://github.com/deepalisachan04/CloudPulse">Source code and walkthrough</a></p></details>'))


@app.get("/index.html")
async def index():
    return await home()


app.mount("/", StaticFiles(directory=WEB))
