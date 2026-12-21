"""SQLite storage for leads, plus a read-only runner for AI-written SQL."""

import os
import re
import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = os.environ.get("LEADSCOUT_DB", os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "leads.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
    osm_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT,
    phone TEXT,
    email TEXT,
    website TEXT,
    site_ok INTEGER,
    address TEXT,
    area TEXT,
    pincode TEXT,
    city TEXT,
    lat REAL,
    lon REAL,
    opening_hours TEXT,
    socials TEXT,
    is_chain INTEGER DEFAULT 0,
    maps_link TEXT,
    score INTEGER,
    temperature TEXT,
    score_reasons TEXT,
    software TEXT,
    pitch_reason TEXT,
    call_script TEXT,
    email_subject TEXT,
    email_body TEXT,
    status TEXT DEFAULT 'new',
    search TEXT,
    found_at TEXT
);
CREATE TABLE IF NOT EXISTS geo_cache (key TEXT PRIMARY KEY, area TEXT, pincode TEXT);
"""

# What the AI sees when it writes SQL.
SCHEMA_FOR_AI = """Table leads (one row per business):
  name TEXT, category TEXT (one of: dentist, clinic, hospital, pharmacy, cafe, restaurant, gym, salon, school,
  coaching, hotel, real_estate, bakery, clothing, electronics, car_service, jewellery, optician, vet, lawyer,
  accountant, supermarket, other),
  phone TEXT (comma-separated, '' if none), email TEXT ('' if none), website TEXT ('' if none),
  site_ok INTEGER (1 website loads, 0 down, NULL not checked), address TEXT, area TEXT, pincode TEXT, city TEXT,
  lat REAL, lon REAL, opening_hours TEXT, socials TEXT, is_chain INTEGER (1 = brand/chain),
  maps_link TEXT, score INTEGER (0-100, higher = better lead), temperature TEXT ('Hot','Warm','Cold'),
  score_reasons TEXT, software TEXT (recommended product), pitch_reason TEXT, call_script TEXT,
  email_subject TEXT, email_body TEXT, status TEXT ('new','contacted','interested','won','lost'),
  search TEXT (the search that found it), found_at TEXT (ISO time)"""

UPDATE_COLS = ["name", "category", "phone", "email", "website", "site_ok", "address", "area", "pincode", "city",
               "lat", "lon", "opening_hours", "socials", "is_chain", "maps_link", "score", "temperature",
               "score_reasons", "search"]


def connect(path: str = DB_PATH) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    con = sqlite3.connect(path, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def upsert_leads(con: sqlite3.Connection, leads: list[dict], search: str) -> int:
    now = datetime.now().isoformat(timespec="seconds")
    cols = ["osm_id"] + UPDATE_COLS + ["software", "found_at"]
    # keep non-empty old values when a new scrape has blanks (e.g. email found earlier)
    sets = ", ".join(f"{c}=COALESCE(NULLIF(excluded.{c}, ''), leads.{c})" for c in UPDATE_COLS)
    sql = (f"INSERT INTO leads ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))}) "
           f"ON CONFLICT(osm_id) DO UPDATE SET {sets}, software=COALESCE(leads.software, excluded.software)")
    rows = [[l.get(c) if c not in ("search", "found_at") else (search if c == "search" else now) for c in cols] for l in leads]
    con.executemany(sql, rows)
    con.commit()
    return len(rows)


def update_lead(con: sqlite3.Connection, osm_id: str, **fields) -> None:
    if not fields:
        return
    allowed = {k: v for k, v in fields.items() if k in ("software", "pitch_reason", "call_script", "email_subject", "email_body", "status", "area", "pincode")}
    if not allowed:
        return
    con.execute(f"UPDATE leads SET {', '.join(f'{k}=?' for k in allowed)} WHERE osm_id=?", [*allowed.values(), osm_id])
    con.commit()


def geo_get(con, key):
    r = con.execute("SELECT area, pincode FROM geo_cache WHERE key=?", (key,)).fetchone()
    return dict(r) if r else None


def geo_put(con, key, area, pincode):
    con.execute("INSERT OR REPLACE INTO geo_cache VALUES (?,?,?)", (key, area, pincode))
    con.commit()


# ---- read-only SQL for text-to-SQL ----

FORBIDDEN = re.compile(r"\b(insert|update|delete|drop|alter|create|replace|attach|detach|pragma|vacuum|reindex|trigger)\b", re.I)


def check_select(sql: str) -> str:
    """Allow one SELECT/WITH statement only. Returns the cleaned SQL or raises ValueError."""
    s = re.sub(r"^```(sql)?|```$", "", sql.strip(), flags=re.I).strip().rstrip(";").strip()
    if ";" in s:
        raise ValueError("Only one statement is allowed.")
    if not re.match(r"^(select|with)\b", s, re.I):
        raise ValueError("Only SELECT queries are allowed.")
    if FORBIDDEN.search(s):
        raise ValueError("Query contains a write/admin keyword.")
    return s


def run_readonly(sql: str, path: str = DB_PATH, limit: int = 2000):
    s = check_select(sql)
    con = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    ok = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION}
    con.set_authorizer(lambda action, *_: sqlite3.SQLITE_OK if action in ok else sqlite3.SQLITE_DENY)
    try:
        cur = con.execute(s)
        cols = [d[0] for d in cur.description]
        return cols, cur.fetchmany(limit)
    finally:
        con.close()
