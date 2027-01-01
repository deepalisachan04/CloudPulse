"""Transactional monitoring engine. All dates are server epoch seconds."""
from contextlib import contextmanager
import hashlib
import math
import random
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS services(
 id INTEGER PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE NOT NULL,
 digest TEXT, period INTEGER NOT NULL, due INTEGER, broken INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS samples(
 id INTEGER PRIMARY KEY, service INTEGER REFERENCES services, at INTEGER,
 ok INTEGER, ms INTEGER, reason TEXT
);
CREATE INDEX IF NOT EXISTS recent ON samples(service,id DESC);
CREATE TABLE IF NOT EXISTS incidents(
 id INTEGER PRIMARY KEY, service INTEGER REFERENCES services,
 opened INTEGER, reason TEXT, acknowledged INTEGER, resolved INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS active ON incidents(service) WHERE resolved IS NULL;
CREATE TABLE IF NOT EXISTS notes(
 id INTEGER PRIMARY KEY, incident INTEGER REFERENCES incidents, at INTEGER, body TEXT
);
"""


@contextmanager
def transaction(path, write=True):
    db = sqlite3.connect(path, timeout=8)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
    finally:
        db.close()


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def record(db, sid, now, ok, ms=None, reason="Reported failure"):
    db.execute("INSERT INTO samples(service,at,ok,ms,reason) VALUES(?,?,?,?,?)",
               (sid, now, ok, ms, None if ok else reason))
    db.execute("""DELETE FROM samples WHERE service=? AND id <=
                  (SELECT id FROM samples WHERE service=? ORDER BY id DESC LIMIT 1 OFFSET 120)""",
               (sid, sid))
    if ok:
        db.execute("UPDATE incidents SET resolved=? WHERE service=? AND resolved IS NULL",
                   (now, sid))
    else:
        db.execute("""INSERT INTO incidents(service,opened,reason) VALUES(?,?,?)
                      ON CONFLICT(service) WHERE resolved IS NULL DO NOTHING""",
                   (sid, now, reason))


def demo_sample(db, service, now):
    ms = random.randint(45, 135) + service["id"] * 14
    record(db, service["id"], now, not service["broken"], ms, "Simulated outage")
    db.execute("UPDATE services SET due=? WHERE id=?", (now + 30, service["id"]))


def initialize(path, demo):
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
    db.close()
    with transaction(path) as db:
        if demo and not db.execute("SELECT 1 FROM services").fetchone():
            now = int(time.time())
            for i, name in enumerate(["API Gateway", "Checkout", "Identity", "Search", "Notifications"]):
                sid = db.execute("INSERT INTO services(name,period,due) VALUES(?,30,?)",
                                 (name, now + 30)).lastrowid
                for j in range(59, -1, -1):
                    ok = not (i == 1 and 12 <= j <= 14 or i == 3 and j == 36)
                    record(db, sid, now - j * 30, ok, random.randint(50, 145) + i * 15,
                           "Simulated outage")


def expire(db, service, now):
    if service["due"] is not None and service["due"] <= now:
        record(db, service["id"], now, False, reason="Heartbeat overdue")
        db.execute("UPDATE services SET due=NULL WHERE id=?", (service["id"],))


def tick(path):
    with transaction(path) as db:
        now = int(time.time())
        for row in db.execute("SELECT * FROM services WHERE due<=?", (now,)).fetchall():
            if row["digest"] is None:
                demo_sample(db, row, now)
            else:
                expire(db, row, now)


def metrics(samples):
    times = sorted(s["ms"] for s in samples if s["ok"] and s["ms"] is not None)
    return {
        "success": round(100 * sum(s["ok"] for s in samples) / len(samples), 2) if samples else None,
        "p95": times[math.ceil(.95 * len(times)) - 1] if times else None,
    }


def overview(db):
    services = []
    for row in db.execute("SELECT id,name,period,digest IS NULL AS demo FROM services ORDER BY id"):
        history = [dict(s) for s in db.execute(
            "SELECT at,ok,ms,reason FROM samples WHERE service=? ORDER BY id", (row["id"],))]
        services.append({**row, **metrics(history), "history": history})
    issues = []
    for row in db.execute("""SELECT incidents.*, services.name FROM incidents
                             JOIN services ON services.id=incidents.service
                             ORDER BY resolved IS NULL DESC, opened DESC, incidents.id DESC"""):
        notes = [dict(n) for n in db.execute(
            "SELECT at,body FROM notes WHERE incident=? ORDER BY id", (row["id"],))]
        issues.append({**row, "notes": notes})
    return {"services": services, "incidents": issues, "now": int(time.time())}
