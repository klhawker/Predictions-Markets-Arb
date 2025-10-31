# src/ingest.py
import os
from datetime import datetime, timedelta
from typing import Optional, List, Dict
import logging
from dotenv import load_dotenv

from .db import DB
from .adapters.polymarket_sdk import PolymarketSDK
from .adapters.kalshi_sdk import KalshiSDK

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("ingest")


def iso_now() -> str:
    return datetime.utcnow().isoformat() + "Z"


def is_stale(db: DB, key: str, ttl_seconds: int) -> bool:
    v = db.get_meta(key)
    if not v:
        return True
    try:
        last = datetime.fromisoformat(v.replace("Z", ""))
    except Exception:
        return True
    return (datetime.utcnow() - last) > timedelta(seconds=ttl_seconds)


def ingest_polymarket(db: DB, sdk: PolymarketSDK, ttl_seconds: int = 180):
    if not is_stale(db, "poly_last_refresh", ttl_seconds):
        log.info("Polymarket cache is fresh; skip refresh.")
        return

    market_rows: List[Dict] = []
    token_rows: List[Dict] = []

    for page in sdk.iter_markets():
        for m in page:
            if not isinstance(m, dict):
                continue
            norm = sdk.normalize_market(m)
            if not norm.get("condition_id"):
                continue
            market_rows.append(norm)
            for t in norm.get("tokens", []):
                token_rows.append(
                    {
                        "token_id": t["token_id"],
                        "condition_id": norm["condition_id"],
                        "outcome": t.get("outcome"),
                    }
                )

    if market_rows:
        db.upsert_polymarket(market_rows)
    if token_rows:
        db.upsert_poly_tokens(token_rows)

    db.set_meta("poly_last_refresh", iso_now())
    log.info(
        f"Polymarket: upserted {len(market_rows)} markets and {len(token_rows)} tokens."
    )


def ingest_kalshi(
    db: DB, sdk: KalshiSDK, ttl_seconds: int = 30, status: Optional[str] = "open"
):
    if not is_stale(db, "kalshi_last_refresh", ttl_seconds):
        log.info("Kalshi cache is fresh; skip refresh.")
        return

    market_rows: List[Dict] = []
    for page in sdk.iter_markets(status=status, limit=1000):
        for m in page:
            if not isinstance(m, dict):
                continue
            norm = sdk.normalize_market(m)
            if not norm.get("ticker"):
                continue
            market_rows.append(norm)

    if market_rows:
        db.upsert_kalshi(market_rows)

    db.set_meta("kalshi_last_refresh", iso_now())
    log.info(f"Kalshi: upserted {len(market_rows)} markets.")


def main():
    # Read creds from env
    load_dotenv()  # load from .env file if present
    poly_key = os.getenv("POLY_PRIVATE_KEY", "")
    kalshi_key_id = os.getenv("KALSHI_KEY_ID", "")
    kalshi_priv_path = os.getenv("KALSHI_PRIVATE_KEY_PATH", "")

    if not poly_key:
        raise RuntimeError("Missing POLY_PRIVATE_KEY env var.")
    if not kalshi_key_id or not kalshi_priv_path:
        raise RuntimeError("Missing KALSHI_KEY_ID or KALSHI_PRIVATE_KEY_PATH env vars.")

    with open(kalshi_priv_path, "r") as fh:
        kalshi_priv_pem = fh.read()

    db = DB()
    try:
        poly = PolymarketSDK(private_key=poly_key, rps=5.0)
        kal = KalshiSDK(key_id=kalshi_key_id, private_key_pem=kalshi_priv_pem, rps=2.0)

        ingest_polymarket(db, poly, ttl_seconds=180)  # refresh every 3 min
        ingest_kalshi(db, kal, ttl_seconds=30)  # refresh every 30 s
    finally:
        db.close()


if __name__ == "__main__":
    main()
