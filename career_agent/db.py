"""SQLite storage: jobs seen, applications and an audit trail."""
from __future__ import annotations
import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from . import config
from .models import Job

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs(
  id TEXT PRIMARY KEY, data TEXT NOT NULL, score INTEGER, verdict TEXT, fetched_at TEXT);
CREATE TABLE IF NOT EXISTS applications(
  id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL, dedupe_key TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL, method TEXT, warnings TEXT, score INTEGER, out_dir TEXT,
  created_at TEXT, updated_at TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS audit(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, app_id INTEGER, event TEXT, detail TEXT);
"""

STATUSES = {"pending_approval", "approved", "submitted", "needs_manual", "rejected", "failed"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect():
    config.ensure_dirs()
    con = sqlite3.connect(config.DB_PATH)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    try:
        yield con
        con.commit()
    finally:
        con.close()


def dedupe_key(job: Job) -> str:
    raw = "|".join(x.strip().lower() for x in (job.company, job.title, job.location))
    return hashlib.sha1(raw.encode()).hexdigest()


def save_job(job: Job, score: int | None, verdict: str | None) -> None:
    with connect() as con:
        con.execute(
            "INSERT INTO jobs(id,data,score,verdict,fetched_at) VALUES(?,?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET data=excluded.data, score=excluded.score, "
            "verdict=excluded.verdict, fetched_at=excluded.fetched_at",
            (job.id, job.model_dump_json(), score, verdict, _now()))


def get_job(job_id: str) -> Job | None:
    with connect() as con:
        row = con.execute("SELECT data FROM jobs WHERE id=?", (job_id,)).fetchone()
    return Job.model_validate_json(row["data"]) if row else None


def find_application(job: Job) -> sqlite3.Row | None:
    with connect() as con:
        return con.execute("SELECT * FROM applications WHERE dedupe_key=?", (dedupe_key(job),)).fetchone()


def create_application(job: Job, status: str, method: str, warnings: list[str],
                       score: int, out_dir: str) -> int:
    with connect() as con:
        cur = con.execute(
            "INSERT INTO applications(job_id,dedupe_key,status,method,warnings,score,out_dir,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (job.id, dedupe_key(job), status, method, json.dumps(warnings), score, out_dir, _now(), _now()))
        app_id = cur.lastrowid
        con.execute("INSERT INTO audit(ts,app_id,event,detail) VALUES(?,?,?,?)",
                    (_now(), app_id, "created", status))
    return app_id


def get_application(app_id: int) -> sqlite3.Row | None:
    with connect() as con:
        return con.execute("SELECT * FROM applications WHERE id=?", (app_id,)).fetchone()


def list_applications(status: str | None = None, limit: int = 50) -> list[dict]:
    q, args = "SELECT a.*, j.data AS job_data FROM applications a JOIN jobs j ON j.id=a.job_id", []
    if status:
        q += " WHERE a.status=?"
        args.append(status)
    q += " ORDER BY a.id DESC LIMIT ?"
    args.append(limit)
    with connect() as con:
        rows = con.execute(q, args).fetchall()
    out = []
    for r in rows:
        job = json.loads(r["job_data"])
        out.append({"app_id": r["id"], "status": r["status"], "score": r["score"],
                    "company": job["company"], "title": job["title"], "url": job["url"],
                    "method": r["method"], "warnings": json.loads(r["warnings"] or "[]"),
                    "out_dir": r["out_dir"], "updated_at": r["updated_at"]})
    return out


def set_status(app_id: int, status: str, note: str = "") -> None:
    if status not in STATUSES:
        raise ValueError(f"bad status {status}")
    with connect() as con:
        con.execute("UPDATE applications SET status=?, updated_at=?, note=? WHERE id=?",
                    (status, _now(), note, app_id))
        con.execute("INSERT INTO audit(ts,app_id,event,detail) VALUES(?,?,?,?)",
                    (_now(), app_id, "status", f"{status}: {note}"))


def audit(app_id: int | None, event: str, detail: str = "") -> None:
    with connect() as con:
        con.execute("INSERT INTO audit(ts,app_id,event,detail) VALUES(?,?,?,?)",
                    (_now(), app_id, event, detail))


def submitted_today() -> int:
    today = datetime.now(timezone.utc).date().isoformat()
    with connect() as con:
        return con.execute(
            "SELECT COUNT(*) c FROM audit WHERE event='status' AND detail LIKE 'submitted:%' AND ts LIKE ?",
            (today + "%",)).fetchone()["c"]


def counts() -> dict[str, int]:
    with connect() as con:
        rows = con.execute("SELECT status, COUNT(*) c FROM applications GROUP BY status").fetchall()
    return {r["status"]: r["c"] for r in rows}
