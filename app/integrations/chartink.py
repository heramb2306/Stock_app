"""Chartink webhook validation, CSV parser, manual entry, and built-in Python screener fallback."""

import csv
from datetime import datetime, timezone
import io
import re
from typing import Any, Dict, List, Optional

import pandas as pd
from pydantic import BaseModel, Field, field_validator

from app.indicators.technical import add_all_indicators

SYMBOL_PATTERN = re.compile(r"^[A-Z0-9&\-]{1,24}$")


class ChartinkWebhookPayload(BaseModel):
    """Validates official Chartink webhook JSON format (comma-separated stocks & trigger_prices)."""

    stocks: str = Field(..., min_length=1, max_length=4000)
    trigger_prices: Optional[str] = Field(default=None, max_length=4000)
    triggered_at: Optional[str] = Field(default=None, max_length=128)
    scan_name: Optional[str] = Field(default="Chartink Webhook", max_length=128)
    alert_name: Optional[str] = Field(default=None, max_length=128)
    scan_url: Optional[str] = Field(default=None, max_length=512)

    @field_validator("stocks")
    @classmethod
    def validate_stocks_non_empty(cls, v: str) -> str:
        cleaned = [s.strip().upper() for s in v.split(",") if s.strip()]
        if not cleaned:
            raise ValueError("No stock symbols found in 'stocks' field.")
        return ",".join(cleaned)


def parse_chartink_webhook(payload: ChartinkWebhookPayload) -> List[Dict[str, Any]]:
    """Convert a validated Chartink webhook payload into normalized alert dicts."""
    raw_symbols = [s.strip().upper() for s in payload.stocks.split(",") if s.strip()]
    raw_prices: List[Optional[float]] = []

    if payload.trigger_prices:
        for p in payload.trigger_prices.split(","):
            p_clean = p.strip()
            try:
                raw_prices.append(float(p_clean) if p_clean else None)
            except ValueError:
                raw_prices.append(None)

    alert_title = (payload.alert_name or payload.scan_name or "Chartink Webhook").strip()
    ts = (payload.triggered_at or datetime.now(timezone.utc).isoformat()).strip()

    results: List[Dict[str, Any]] = []
    for idx, sym in enumerate(raw_symbols):
        # Strip optional .NS / .BO suffix if exported from Chartink
        ex = "BSE" if sym.endswith(".BO") else "NSE"
        base_sym = sym.replace(".NS", "").replace(".BO", "")
        if not SYMBOL_PATTERN.match(base_sym):
            continue
        price = raw_prices[idx] if idx < len(raw_prices) else None
        results.append({
            "symbol": base_sym,
            "exchange": ex,
            "trigger_price": price,
            "alert_name": alert_title,
            "source_type": "WEBHOOK",
            "triggered_at": ts,
        })
    return results


def parse_chartink_csv(csv_text: str, alert_name: str = "Chartink CSV Import") -> List[Dict[str, Any]]:
    """Parse an uploaded CSV exported from Chartink (no web scraping)."""
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    if not reader.fieldnames:
        return []

    norm_map = {h.strip().lower(): h for h in reader.fieldnames if h}
    sym_col = next((norm_map[k] for k in ("symbol", "nse code", "stock", "ticker") if k in norm_map), None)
    px_col = next((norm_map[k] for k in ("close", "ltp", "price", "trigger price") if k in norm_map), None)

    if sym_col is None:
        raise ValueError("CSV must include a Symbol / NSE Code / Stock column.")

    now_iso = datetime.now(timezone.utc).isoformat()
    records: List[Dict[str, Any]] = []

    for row in reader:
        raw_sym = str(row.get(sym_col, "") or "").strip().upper()
        if not raw_sym:
            continue
        ex = "BSE" if raw_sym.endswith(".BO") else "NSE"
        base_sym = raw_sym.replace(".NS", "").replace(".BO", "")
        if not SYMBOL_PATTERN.match(base_sym):
            continue

        price_val: Optional[float] = None
        if px_col and row.get(px_col):
            try:
                price_val = float(str(row[px_col]).replace(",", "").strip())
            except ValueError:
                price_val = None

        records.append({
            "symbol": base_sym,
            "exchange": ex,
            "trigger_price": price_val,
            "alert_name": alert_name.strip() or "Chartink CSV Import",
            "source_type": "CSV",
            "triggered_at": now_iso,
        })
    return records


def run_builtin_python_screener(
    symbol_frames: Dict[str, pd.DataFrame],
    exchange: str = "NSE",
    min_rel_volume: float = 1.2,
    rsi_min: float = 50.0,
    rsi_max: float = 75.0,
) -> List[Dict[str, Any]]:
    """Built-in Python technical screener fallback for free Chartink users."""
    hits: List[Dict[str, Any]] = []
    now_iso = datetime.now(timezone.utc).isoformat()

    for sym, df in symbol_frames.items():
        if df is None or len(df) < 30:
            continue
        enriched = add_all_indicators(df)
        last = enriched.iloc[-1]

        close = float(last["close"]) if pd.notna(last["close"]) else None
        ema20 = float(last["ema_20"]) if pd.notna(last["ema_20"]) else None
        ema50 = float(last["ema_50"]) if pd.notna(last["ema_50"]) else None
        rsi = float(last["rsi_14"]) if pd.notna(last["rsi_14"]) else None
        rel_vol = float(last["rel_volume"]) if pd.notna(last["rel_volume"]) else None
        st_dir = int(last["supertrend_dir"]) if pd.notna(last["supertrend_dir"]) else 0

        if None in (close, ema20, ema50, rsi):
            continue

        if (
            close > ema20
            and ema20 > ema50
            and rsi_min <= rsi <= rsi_max
            and st_dir == 1
            and (rel_vol is None or rel_vol >= min_rel_volume)
        ):
            hits.append({
                "symbol": sym.upper(),
                "exchange": exchange.upper(),
                "trigger_price": round(close, 2),
                "alert_name": "Built-in Python Momentum + Trend Scan",
                "source_type": "PYTHON_SCREENER",
                "triggered_at": now_iso,
                "rsi_14": round(rsi, 1),
                "rel_volume": round(rel_vol, 2) if rel_vol is not None else None,
            })
    return hits
