# src/db.py
import sqlite3
from pathlib import Path
from typing import Iterable, Dict, Any, Optional
import json
from datetime import datetime

DEFAULT_DB_PATH = Path("markets_cache.db")

SCHEMA = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;

CREATE TABLE IF NOT EXISTS meta (
  k TEXT PRIMARY KEY,
  v TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS markets_polymarket (
  condition_id   TEXT PRIMARY KEY,
  question       TEXT,
  subtitle       TEXT,
  closed         INTEGER,
  active         INTEGER,
  end_time_iso   TEXT,
  section_key    TEXT,
  section_title  TEXT,
  tags_json      TEXT,
  tokens_json    TEXT,     -- raw array for reference/debug
  last_seen_ts   TEXT
);
CREATE INDEX IF NOT EXISTS idx_poly_section ON markets_polymarket(section_key);

CREATE TABLE IF NOT EXISTS poly_tokens (
  token_id      TEXT PRIMARY KEY,
  condition_id  TEXT NOT NULL,
  outcome       TEXT,
  last_seen_ts  TEXT,
  FOREIGN KEY(condition_id) REFERENCES markets_polymarket(condition_id)
);
CREATE INDEX IF NOT EXISTS idx_poly_tokens_condition ON poly_tokens(condition_id);

CREATE TABLE IF NOT EXISTS markets_kalshi (
  ticker         TEXT PRIMARY KEY,
  title          TEXT,
  subtitle       TEXT,
  status         TEXT,
  event_ticker   TEXT,
  series_ticker  TEXT,
  close_ts       INTEGER,
  yes_ask        REAL,
  no_ask         REAL,
  yes_bid        REAL,
  no_bid         REAL,
  last_seen_ts   TEXT
);
CREATE INDEX IF NOT EXISTS idx_kalshi_event ON markets_kalshi(event_ticker);
"""


class DB:
    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path or DEFAULT_DB_PATH)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path))
        self.conn.execute("PRAGMA foreign_keys = ON;")
        self.conn.executescript(SCHEMA)

    def close(self):
        self.conn.close()

    # --- meta (for TTLs etc.) ---
    def get_meta(self, k: str) -> Optional[str]:
        cur = self.conn.execute("SELECT v FROM meta WHERE k=?", (k,))
        row = cur.fetchone()
        return row[0] if row else None

    def set_meta(self, k: str, v: str):
        self.conn.execute(
            "INSERT INTO meta(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
            (k, v),
        )
        self.conn.commit()

    # --- upserts ---
    def upsert_polymarket(self, rows: Iterable[Dict[str, Any]]):
        now = datetime.utcnow().isoformat() + "Z"
        sql = """
        INSERT INTO markets_polymarket(condition_id, question, subtitle, closed, active, end_time_iso,
                                       section_key, section_title, tags_json, tokens_json, last_seen_ts)
        VALUES(:condition_id, :question, :subtitle, :closed, :active, :end_time_iso,
               :section_key, :section_title, :tags_json, :tokens_json, :last_seen_ts)
        ON CONFLICT(condition_id) DO UPDATE SET
          question=excluded.question,
          subtitle=excluded.subtitle,
          closed=excluded.closed,
          active=excluded.active,
          end_time_iso=excluded.end_time_iso,
          section_key=excluded.section_key,
          section_title=excluded.section_title,
          tags_json=excluded.tags_json,
          tokens_json=excluded.tokens_json,
          last_seen_ts=excluded.last_seen_ts
        """
        # ensure timestamps and json strings
        prepped = []
        for r in rows:
            r = dict(r)
            r["tags_json"] = json.dumps(r.get("tags", []), ensure_ascii=False)
            r["tokens_json"] = json.dumps(r.get("tokens", []), ensure_ascii=False)
            r["last_seen_ts"] = now
            prepped.append(r)
        self.conn.executemany(sql, prepped)
        self.conn.commit()

    def upsert_poly_tokens(self, tokens: Iterable[Dict[str, Any]]):
        now = datetime.utcnow().isoformat() + "Z"
        sql = """
        INSERT INTO poly_tokens(token_id, condition_id, outcome, last_seen_ts)
        VALUES(:token_id, :condition_id, :outcome, :last_seen_ts)
        ON CONFLICT(token_id) DO UPDATE SET
          condition_id=excluded.condition_id,
          outcome=excluded.outcome,
          last_seen_ts=excluded.last_seen_ts
        """
        prepped = []
        for t in tokens:
            prepped.append(
                {
                    "token_id": t["token_id"],
                    "condition_id": t["condition_id"],
                    "outcome": t.get("outcome"),
                    "last_seen_ts": now,
                }
            )
        self.conn.executemany(sql, prepped)
        self.conn.commit()

    def upsert_kalshi(self, rows: Iterable[Dict[str, Any]]):
        now = datetime.utcnow().isoformat() + "Z"
        sql = """
        INSERT INTO markets_kalshi(ticker, title, subtitle, status, event_ticker, series_ticker, close_ts,
                                   yes_ask, no_ask, yes_bid, no_bid, last_seen_ts)
        VALUES(:ticker, :title, :subtitle, :status, :event_ticker, :series_ticker, :close_ts,
               :yes_ask, :no_ask, :yes_bid, :no_bid, :last_seen_ts)
        ON CONFLICT(ticker) DO UPDATE SET
          title=excluded.title,
          subtitle=excluded.subtitle,
          status=excluded.status,
          event_ticker=excluded.event_ticker,
          series_ticker=excluded.series_ticker,
          close_ts=excluded.close_ts,
          yes_ask=excluded.yes_ask,
          no_ask=excluded.no_ask,
          yes_bid=excluded.yes_bid,
          no_bid=excluded.no_bid,
          last_seen_ts=excluded.last_seen_ts
        """
        prepped = []
        for r in rows:
            r = dict(r)
            r["last_seen_ts"] = now
            prepped.append(r)
        self.conn.executemany(sql, prepped)
        self.conn.commit()
