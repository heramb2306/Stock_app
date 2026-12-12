"""NSE and BSE instrument master management, dual-listing detection, and status checks."""

import json
import logging
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

logger = logging.getLogger(__name__)

SCRIP_MASTER_URLS = [
    "https://margincalculator.angelone.in/OpenAPI_File/files/OpenAPIScripMaster.json",
    "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json",
]

RESTRICTED_KEYWORDS = (
    "SUSPENDED",
    "DELISTED",
    "BE",
    "BZ",
    "T2T",
    "ASM",
    "GSM",
    "RESTRICTED",
)


@dataclass
class InstrumentRecord:
    symbol: str
    trading_symbol: str
    token: str
    exchange: str          # "NSE" or "BSE"
    segment: str           # e.g. "NSE", "BSE"
    instrument_type: str   # "EQUITY", "ETF", "INDEX", etc.
    name: str
    isin: str = ""
    lot_size: int = 1
    tick_size: float = 0.05
    is_dual_listed: bool = False
    other_exchange: Optional[str] = None
    status: str = "ACTIVE"   # "ACTIVE", "RESTRICTED", "SUSPENDED", "ILLIQUID_FLAG"
    status_reason: Optional[str] = None


class InstrumentManager:
    """Manages NSE and BSE instruments with caching, fallback, and dual-listing metadata."""

    def __init__(self, cache_path: Path, max_retries: int = 3, timeout_sec: int = 45) -> None:
        self.cache_path = cache_path
        self.max_retries = max_retries
        self.timeout_sec = timeout_sec
        self.instruments: List[InstrumentRecord] = []
        self.last_updated_utc: Optional[str] = None

    def _classify_instrument_type(self, row: Dict[str, Any]) -> str:
        symbol = str(row.get("symbol", "") or "").upper()
        name = str(row.get("name", "") or "").upper()
        inst = str(row.get("instrumenttype", "") or "").upper()
        exch_seg = str(row.get("exch_seg", "") or "").upper()

        if "INDEX" in inst or "NIFTY" in symbol or "SENSEX" in symbol:
            return "INDEX"
        if "ETF" in symbol or "ETF" in name or "BEES" in symbol or "IETF" in symbol or "GOLD" in symbol and "ETF" in name:
            return "ETF"
        if exch_seg in {"NSE", "BSE"}:
            return "EQUITY"
        return inst or "OTHER"

    def _evaluate_status(self, row: Dict[str, Any]) -> tuple[str, Optional[str]]:
        symbol = str(row.get("symbol", "") or "").upper()
        trading_symbol = str(row.get("tradingsymbol", "") or "").upper()
        combined = f"{symbol} {trading_symbol}"

        if "SUSP" in combined or "DELIST" in combined:
            return "SUSPENDED", "Flagged as suspended or delisted in instrument metadata"

        for kw in RESTRICTED_KEYWORDS:
            if kw in trading_symbol.split("-")[-1:] or f"-{kw}" in trading_symbol:
                return "RESTRICTED", f"Matched restricted/series tag: {kw}"

        return "ACTIVE", None

    def download_raw_master(self) -> List[Dict[str, Any]]:
        """Download Angel One OpenAPIScripMaster.json with retries and local cache fallback."""
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        last_err: Optional[Exception] = None

        for url in SCRIP_MASTER_URLS:
            for attempt in range(1, self.max_retries + 1):
                try:
                    logger.info("Fetching instrument master from %s (attempt %d)", url, attempt)
                    resp = requests.get(
                        url,
                        timeout=(15, self.timeout_sec),
                        headers={"User-Agent": "SmartStockAI-PersonalResearch/1.0"},
                    )
                    resp.raise_for_status()
                    payload = resp.json()
                    if isinstance(payload, list) and len(payload) > 0:
                        self.cache_path.write_text(json.dumps(payload), encoding="utf-8")
                        self.last_updated_utc = datetime.now(timezone.utc).isoformat()
                        return payload
                    raise ValueError("Instrument master payload was empty or not a list.")
                except Exception as exc:
                    last_err = exc
                    logger.warning("Master download attempt %d failed for %s: %s", attempt, url, exc)

        if self.cache_path.exists():
            logger.warning("Falling back to cached instrument master at %s", self.cache_path)
            cached = json.loads(self.cache_path.read_text(encoding="utf-8"))
            if isinstance(cached, list) and cached:
                mtime = datetime.fromtimestamp(self.cache_path.stat().st_mtime, tz=timezone.utc)
                self.last_updated_utc = mtime.isoformat()
                return cached

        raise RuntimeError(f"Unable to fetch instrument master and no cache exists: {last_err}")

    def load_instruments(self, raw_rows: Optional[List[Dict[str, Any]]] = None) -> List[InstrumentRecord]:
        """Parse NSE and BSE cash/ETF/index instruments and mark dual-listed securities."""
        rows = raw_rows if raw_rows is not None else self.download_raw_master()
        parsed: List[InstrumentRecord] = []
        by_key_exchanges: Dict[str, set[str]] = {}

        for row in rows:
            exch_seg = str(row.get("exch_seg", "") or "").upper().strip()
            if exch_seg not in {"NSE", "BSE"}:
                continue

            token = str(row.get("token", "") or "").strip()
            raw_symbol = str(row.get("symbol", "") or "").strip()
            trading_symbol = str(row.get("tradingsymbol", "") or raw_symbol).strip()
            if not token or not trading_symbol:
                continue

            # Clean base symbol (e.g., "RELIANCE-EQ" -> "RELIANCE")
            base_symbol = raw_symbol if raw_symbol else trading_symbol.split("-")[0]
            base_symbol = base_symbol.split("-")[0].strip().upper()

            inst_type = self._classify_instrument_type(row)
            status, reason = self._evaluate_status(row)

            try:
                lot_size = int(float(row.get("lotsize", 1) or 1))
            except (TypeError, ValueError):
                lot_size = 1

            try:
                tick_size = float(row.get("tick_size", 0.05) or 0.05)
            except (TypeError, ValueError):
                tick_size = 0.05

            rec = InstrumentRecord(
                symbol=base_symbol,
                trading_symbol=trading_symbol,
                token=token,
                exchange=exch_seg,
                segment=exch_seg,
                instrument_type=inst_type,
                name=str(row.get("name", "") or base_symbol).strip(),
                isin=str(row.get("isin", "") or "").strip(),
                lot_size=max(1, lot_size),
                tick_size=tick_size if tick_size > 0 else 0.05,
                status=status,
                status_reason=reason,
            )
            parsed.append(rec)

            # Group by ISIN if present, otherwise by base symbol
            group_key = rec.isin if rec.isin else f"SYM:{rec.symbol}"
            by_key_exchanges.setdefault(group_key, set()).add(rec.exchange)

        for rec in parsed:
            group_key = rec.isin if rec.isin else f"SYM:{rec.symbol}"
            exchanges_for_item = by_key_exchanges.get(group_key, set())
            if len(exchanges_for_item) > 1:
                rec.is_dual_listed = True
                others = sorted(ex for ex in exchanges_for_item if ex != rec.exchange)
                rec.other_exchange = ",".join(others)

        self.instruments = parsed
        if not self.last_updated_utc:
            self.last_updated_utc = datetime.now(timezone.utc).isoformat()
        return self.instruments

    def get_by_exchange(self, exchange: str) -> List[InstrumentRecord]:
        ex = exchange.upper().strip()
        return [item for item in self.instruments if item.exchange == ex]

    def deduplicate_for_scan(
        self,
        preferred_exchange: str = "NSE",
        include_etfs: bool = True,
        include_restricted: bool = False,
    ) -> List[InstrumentRecord]:
        """
        Return one primary record per company/ISIN so dual-listed stocks do not produce
        duplicate recommendations, while preserving exchange metadata on each record.
        """
        pref = preferred_exchange.upper().strip()
        allowed_types = {"EQUITY"}
        if include_etfs:
            allowed_types.add("ETF")

        eligible = [
            item
            for item in self.instruments
            if item.instrument_type in allowed_types
            and (include_restricted or item.status == "ACTIVE")
        ]

        grouped: Dict[str, List[InstrumentRecord]] = {}
        for item in eligible:
            key = item.isin if item.isin else f"SYM:{item.symbol}"
            grouped.setdefault(key, []).append(item)

        selected: List[InstrumentRecord] = []
        for _, items in grouped.items():
            preferred = [i for i in items if i.exchange == pref]
            chosen = preferred[0] if preferred else items[0]
            selected.append(chosen)

        return selected

    def to_dicts(self) -> List[Dict[str, Any]]:
        return [asdict(item) for item in self.instruments]
