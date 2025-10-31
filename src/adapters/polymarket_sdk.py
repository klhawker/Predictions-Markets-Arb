# src/adapters/polymarket_sdk.py
import time
from typing import Dict, List, Optional, Iterator
from datetime import datetime

from py_clob_client.client import ClobClient
from py_clob_client.constants import POLYGON

POLY_API = "https://clob.polymarket.com"


class RateLimiter:
    def __init__(self, rps: float = 5.0):
        self.min_interval = 1.0 / max(0.01, rps)
        self.last = 0.0

    def wait(self):
        now = time.time()
        dt = now - self.last
        if dt < self.min_interval:
            time.sleep(self.min_interval - dt)
        self.last = time.time()


def _poly_section_key_and_title(m: Dict):
    key = (
        m.get("groupItemSlug")
        or m.get("group_item_slug")
        or m.get("groupItemId")
        or m.get("group_item_id")
        or m.get("event_id")
        or m.get("eventId")
        or m.get("collection_id")
    )
    title = (
        m.get("groupItemTitle")
        or m.get("group_item_title")
        or m.get("collection_title")
        or m.get("group_name")
        or m.get("groupTitle")
        or ""
    )
    if not title:
        q = (m.get("question") or m.get("title") or "").strip()
        for sep in [" - ", " — ", ":", "|"]:
            if sep in q:
                title = q.split(sep, 1)[0].strip()
                break
    return key or title or None, title or ""


class PolymarketSDK:
    def __init__(self, private_key: str, host: str = POLY_API, rps: float = 5.0):
        """
        private_key: your Polymarket private key string
        """
        self.client = ClobClient(host=host, key=private_key, chain_id=POLYGON)
        self.limiter = RateLimiter(rps)

    def iter_markets(self, max_pages: Optional[int] = None) -> Iterator[List[Dict]]:
        cursor, pages = "", 0
        while True:
            self.limiter.wait()
            resp = self.client.get_markets(next_cursor=cursor) or {}
            markets = resp.get("data", []) or []
            yield markets
            cursor = resp.get("next_cursor") or ""
            pages += 1
            if not cursor or cursor == "LTE=":
                break
            if max_pages and pages >= max_pages:
                break

    def normalize_market(self, m: Dict) -> Dict:
        tokens = m.get("tokens") or []
        norm_tokens = []
        for t in tokens:
            if not isinstance(t, dict):
                continue
            tid = t.get("token_id") or t.get("id")
            if not tid:
                continue
            norm_tokens.append(
                {
                    "token_id": tid,
                    "outcome": (t.get("outcome") or "").lower() or None,
                }
            )

        section_key, section_title = _poly_section_key_and_title(m)
        end_iso = m.get("end_date") or m.get("endDate") or m.get("end_time")
        if isinstance(end_iso, (int, float)):
            try:
                end_iso = datetime.utcfromtimestamp(end_iso).isoformat() + "Z"
            except Exception:
                end_iso = None

        return {
            "condition_id": m.get("condition_id"),
            "question": m.get("question") or m.get("title") or "",
            "subtitle": m.get("subtitle") or "",
            "closed": 1 if m.get("closed") else 0,
            "active": 1 if m.get("active", True) and not m.get("closed") else 0,
            "end_time_iso": end_iso,
            "section_key": section_key,
            "section_title": section_title,
            "tags": m.get("tags") or [],
            "tokens": norm_tokens,
        }
