# src/adapters/kalshi_sdk.py
import time
from typing import Dict, List, Optional, Iterator

from kalshi_client.client import KalshiClient
from cryptography.hazmat.primitives import serialization


class RateLimiter:
    def __init__(self, rps: float = 2.0):
        self.min_interval = 1.0 / max(0.01, rps)
        self.last = 0.0

    def wait(self):
        now = time.time()
        dt = now - self.last
        if dt < self.min_interval:
            time.sleep(self.min_interval - dt)
        self.last = time.time()


class KalshiSDK:
    def __init__(self, key_id: str, private_key_pem: str, rps: float = 2.0):
        """
        key_id: Kalshi API key id
        private_key_pem: PEM-encoded private key string (ed25519)
        """
        priv = serialization.load_pem_private_key(
            private_key_pem.encode(), password=None
        )
        self.client = KalshiClient(key_id=key_id, private_key=priv)
        self.limiter = RateLimiter(rps)

    def iter_markets(
        self,
        status: Optional[str] = "open",
        limit: int = 1000,
        max_pages: Optional[int] = None,
    ) -> Iterator[List[Dict]]:
        cursor, pages = "", 0
        while True:
            params = {"limit": limit}
            if status:
                params["status"] = status
            if cursor:
                params["cursor"] = cursor
            self.limiter.wait()
            resp = self.client.get_markets(**params) or {}
            markets = resp.get("markets", []) or resp.get("data", []) or []
            yield markets
            cursor = resp.get("cursor") or ""
            pages += 1
            if not cursor:
                break
            if max_pages and pages >= max_pages:
                break

    def normalize_market(self, m: Dict) -> Dict:
        return {
            "ticker": m.get("ticker"),
            "title": m.get("title") or "",
            "subtitle": m.get("subtitle") or "",
            "status": m.get("status"),
            "event_ticker": m.get("event_ticker"),
            "series_ticker": m.get("series_ticker"),
            "close_ts": m.get("close_ts"),
            "yes_ask": m.get("yes_ask"),
            "no_ask": m.get("no_ask"),
            "yes_bid": m.get("yes_bid"),
            "no_bid": m.get("no_bid"),
        }
