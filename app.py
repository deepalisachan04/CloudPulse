"""Run with python app.py. One process owns the watchdog."""
import asyncio
from contextlib import asynccontextmanager
import logging
import os
from pathlib import Path
import secrets
import sqlite3
import time

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict
import uvicorn

from engine import demo_sample, digest, expire, initialize, overview, record, tick, transaction


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid", strict=True)


class Service(Input):
    name: str = Field(min_length=1, max_length=48)
    period: int = Field(default=30, ge=5, le=3600)


class Report(Input):
    ok: bool
    ms: int | None = Field(default=None, ge=0, le=3600000)


class Drill(Input):
    broken: bool


class Note(Input):
    body: str = Field(min_length=1, max_length=500)


def create_app(path, key, demo=True):
    if len(key.strip()) < 16 or not key.isascii() or key.strip() != key:
        raise ValueError("Use an ASCII operator key of 16+ characters without surrounding spaces")

    last_tick = None

    async def watchdog():
        nonlocal last_tick
        while True:
            try:
                await asyncio.to_thread(tick, path)
                last_tick = time.monotonic()
            except sqlite3.Error:
                logging.exception("Watchdog database error")
            await asyncio.sleep(1)

    @asynccontextmanager
    async def lifespan(app):
        initialize(path, demo)
        task = asyncio.create_task(watchdog())
        try:
            yield
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    api = FastAPI(title="CloudPulse", lifespan=lifespan, docs_url=None, redoc_url=None)

    @api.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'"
        return response

    def operator(authorization: str = Header("")):
        if not secrets.compare_digest(authorization.encode(), f"Bearer {key}".encode()):
            raise HTTPException(401, "Check your operator key")

    admin = [Depends(operator)]

    @api.get("/healthz")
    def health():
        if last_tick is None or time.monotonic() - last_tick > 10:
            raise HTTPException(503, "Watchdog unavailable")
        try:
            with transaction(path, False) as db:
                db.execute("SELECT id FROM services LIMIT 1").fetchone()
        except sqlite3.Error:
            raise HTTPException(503, "Storage unavailable") from None
        return {"status": "ok"}

    @api.get("/api/overview", dependencies=admin)
    def dashboard():
        with transaction(path, False) as db:
            return overview(db)

    @api.post("/api/services", dependencies=admin, status_code=201)
    def add(item: Service):
        token = secrets.token_urlsafe(32)
        with transaction(path) as db:
            try:
                sid = db.execute("INSERT INTO services(name,digest,period,due) VALUES(?,?,?,?)",
                                 (item.name, digest(token), item.period,
                                  int(time.time()) + 2 * item.period)).lastrowid
            except sqlite3.IntegrityError:
                raise HTTPException(409, "Service name already used")
            return {"id": sid, "token": token}

    @api.post("/api/services/{sid}/rotate", dependencies=admin)
    def rotate(sid: int):
        token = secrets.token_urlsafe(32)
        with transaction(path) as db:
            if not db.execute("UPDATE services SET digest=? WHERE id=? AND digest IS NOT NULL",
                              (digest(token), sid)).rowcount:
                raise HTTPException(404, "Choose a heartbeat service")
            return {"id": sid, "token": token}

    @api.post("/api/services/{sid}/report")
    def report(sid: int, data: Report, authorization: str = Header("")):
        with transaction(path) as db:
            row = db.execute("SELECT * FROM services WHERE id=?", (sid,)).fetchone()
            if not (row and row["digest"] and authorization.startswith("Bearer ")
                    and secrets.compare_digest(row["digest"], digest(authorization[7:]))):
                raise HTTPException(401, "Invalid service credentials")
            now = int(time.time())
            expire(db, row, now)
            record(db, sid, now, data.ok, data.ms)
            db.execute("UPDATE services SET due=? WHERE id=?", (now + 2 * row["period"], sid))
            return {"accepted": True}

    @api.put("/api/services/{sid}/drill", dependencies=admin)
    def drill(sid: int, data: Drill):
        with transaction(path) as db:
            row = db.execute("SELECT * FROM services WHERE id=? AND digest IS NULL", (sid,)).fetchone()
            if not row:
                raise HTTPException(404, "Choose a demo service")
            if row["broken"] != data.broken:
                db.execute("UPDATE services SET broken=? WHERE id=?", (data.broken, sid))
                demo_sample(db, {**row, "broken": data.broken}, int(time.time()))
            return {"broken": data.broken}

    @api.put("/api/incidents/{iid}/ack", dependencies=admin)
    def acknowledge(iid: int):
        with transaction(path) as db:
            if not db.execute("""UPDATE incidents SET acknowledged=coalesce(acknowledged,?)
                                 WHERE id=? AND resolved IS NULL""", (int(time.time()), iid)).rowcount:
                raise HTTPException(409, "No active incident with this ID")
            return {"acknowledged": True}

    @api.post("/api/incidents/{iid}/notes", dependencies=admin, status_code=201)
    def annotate(iid: int, data: Note):
        with transaction(path) as db:
            if not db.execute("SELECT 1 FROM incidents WHERE id=?", (iid,)).fetchone():
                raise HTTPException(404, "Incident unavailable")
            db.execute("INSERT INTO notes(incident,at,body) VALUES(?,?,?)",
                       (iid, int(time.time()), data.body))
            return {"saved": True}

    api.mount("/", StaticFiles(directory=Path(__file__).parent / "web", html=True))
    return api


if __name__ == "__main__":
    key = os.getenv("PULSE_KEY")
    if not key:
        key = secrets.token_urlsafe(24)
        print("Temporary operator key (keep private):", key, flush=True)
    uvicorn.run(create_app(os.getenv("PULSE_DB", "pulse.db"), key, os.getenv("PULSE_DEMO") != "0"),
                host="127.0.0.1", port=int(os.getenv("PORT", "8000")))
