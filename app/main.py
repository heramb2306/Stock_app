"""Real-data FastAPI application for SmartStock AI (no synthetic/assumed price fallbacks)."""

from collections import defaultdict, deque
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import time
from typing import Any, Deque, Dict, Optional, Tuple

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
import numpy as np
import pandas as pd
from pydantic import BaseModel

from app.api.recommender import NO_SETUP_MESSAGE, build_recommendation_card
from app.backtesting.engine import INDICATOR_SUITABILITY_GUIDE, run_ema_vwap_backtest
from app.brokers.angel_one import AngelOneAdapter
from app.brokers.factory import create_broker_adapter
from app.database.store import DatabaseManager
from app.indicators.technical import add_all_indicators
from app.integrations.chartink import (
    ChartinkWebhookPayload,
    parse_chartink_csv,
    parse_chartink_webhook,
    run_builtin_python_screener,
)
from app.market_data.instruments import InstrumentManager
from app.market_data.overview import classify_market_condition
from app.paper_trading.journal import PaperTradingJournal
from app.risk.manager import RiskConfig, RiskManager
from app.strategies.intraday import analyze_intraday
from app.strategies.scalping import analyze_scalping
from app.strategies.swing import analyze_swing

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

FRONTEND_DIR = ROOT_DIR / "app" / "frontend"
DATA_DIR = ROOT_DIR / "data"
LOGS_DIR = ROOT_DIR / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)
DATA_DIR.mkdir(parents=True, exist_ok=True)

logger = logging.getLogger("smartstock")
if not logger.handlers:
    logger.setLevel(logging.INFO)
    file_handler = RotatingFileHandler(
        LOGS_DIR / "smartstock.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    logger.addHandler(file_handler)

db = DatabaseManager(DATA_DIR / "smartstock.db")
instrument_mgr = InstrumentManager(cache_path=DATA_DIR / "scrip_master.json")
paper_journal = PaperTradingJournal(starting_capital=100000.0)

app_state: Dict[str, Any] = {
    "active_broker": os.getenv("ACTIVE_BROKER", "angel_one"),
    "live_order_execution_enabled": False,
}

_rate_buckets: Dict[str, Deque[float]] = defaultdict(deque)


def rate_limit_guard(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    q = _rate_buckets[client_ip]
    while q and (now - q[0]) > 60.0:
        q.popleft()
    if len(q) >= 120:
        raise HTTPException(status_code=429, detail="Too many requests; slow down and retry.")
    q.append(now)


def _resolve_symbol_token(symbol: str, exchange: str) -> Optional[str]:
    """Resolve active exchange token for equities and indices from Angel One scrip master."""
    sym_up = symbol.strip().upper()
    ex_up = exchange.strip().upper()

    # Common index aliases in Angel One's scrip master
    index_aliases = {
        "NIFTY": {"NIFTY", "NIFTY 50", "NIFTY50"},
        "NIFTY 50": {"NIFTY", "NIFTY 50", "NIFTY50"},
        "BANKNIFTY": {"BANKNIFTY", "NIFTY BANK"},
        "NIFTY BANK": {"BANKNIFTY", "NIFTY BANK"},
        "FINNIFTY": {"FINNIFTY", "NIFTY FIN SERVICE"},
        "SENSEX": {"SENSEX"},
    }
    alias_set = index_aliases.get(sym_up, {sym_up})

    if not getattr(instrument_mgr, "instruments", None):
        try:
            instrument_mgr.load_instruments()
        except Exception as exc:
            logger.warning("Could not load instrument master: %s", exc)
            return None

    for item in instrument_mgr.instruments:
        if getattr(item, "exchange", "").upper() != ex_up:
            continue
        if getattr(item, "status", "") != "ACTIVE":
            continue

        item_sym = str(getattr(item, "symbol", "") or "").strip().upper()
        item_tsym = str(getattr(item, "trading_symbol", "") or "").strip().upper()
        item_name = str(getattr(item, "name", "") or "").strip().upper()
        item_itype = str(getattr(item, "instrument_type", "") or "").strip().upper()
        base_tsym = item_tsym.split("-")[0]

        # 1. Exact cash equity (-EQ) match first for standard stock tickers
        if item_tsym == f"{sym_up}-EQ" or item_sym == f"{sym_up}-EQ":
            return item.token

        # 2. Index match (e.g., NIFTY / Nifty 50 / AMXIDX)
        if item_itype == "AMXIDX" or "IDX" in item_itype:
            if item_sym in alias_set or item_name in alias_set or item_tsym in alias_set:
                return item.token

        # 3. Direct symbol / name / trading_symbol match
        if sym_up in {item_sym, item_tsym, base_tsym, item_name}:
            return item.token

    # Fallback: prefer any candidate matching base symbol/name on the requested exchange
    fallback = [
        item
        for item in instrument_mgr.instruments
        if getattr(item, "exchange", "").upper() == ex_up
        and getattr(item, "status", "") == "ACTIVE"
        and (
            str(getattr(item, "symbol", "") or "").strip().upper() in alias_set
            or str(getattr(item, "trading_symbol", "") or "").strip().upper().split("-")[0] in alias_set
            or str(getattr(item, "name", "") or "").strip().upper() in alias_set
        )
    ]
    if fallback:
        eq_first = [c for c in fallback if str(getattr(c, "trading_symbol", "") or "").strip().upper().endswith("-EQ")]
        return (eq_first[0] if eq_first else fallback[0]).token

    return None

def _fetch_real_candles(
    symbol: str, exchange: str, timeframe: str
) -> Tuple[Optional[pd.DataFrame], str, Optional[str]]:
    """
    Fetch real historical candles from Angel One SmartAPI.
    Returns (df_or_none, source_label, error_or_none). Never fabricates candle data.
    """
    interval_map = {
        "1m": "ONE_MINUTE",
        "3m": "THREE_MINUTE",
        "5m": "FIVE_MINUTE",
        "15m": "FIFTEEN_MINUTE",
        "30m": "THIRTY_MINUTE",
        "1H": "ONE_HOUR",
        "1D": "ONE_DAY",
    }
    smart_interval = interval_map.get(timeframe, "FIFTEEN_MINUTE")

    if app_state["active_broker"] != "angel_one":
        return None, app_state["active_broker"], f"Real candle fetcher currently wired for Angel One, not {app_state['active_broker']}."

    api_key = os.getenv("ANGEL_API_KEY", "").strip()
    client_code = os.getenv("ANGEL_CLIENT_CODE", "").strip()
    pin = os.getenv("ANGEL_PIN", "").strip()
    totp_secret = os.getenv("ANGEL_TOTP_SECRET", "").strip()

    if not all([api_key, client_code, pin, totp_secret]):
        return None, "Angel One SmartAPI", "Broker credentials missing in server environment (.env)."

    token = _resolve_symbol_token(symbol, exchange)
    if not token:
        return None, "Angel One SmartAPI", f"Could not resolve active {exchange.upper()} token for {symbol.upper()} in scrip master."

    adapter = AngelOneAdapter(api_key, client_code, pin, totp_secret)
    try:
        adapter.connect()
        to_dt = datetime.now()
        lookback_days = 240 if timeframe == "1D" else 14
        from_dt = to_dt - timedelta(days=lookback_days)
        df = adapter.get_historical_candles(
            exchange=exchange.upper(),
            symbol_token=token,
            interval=smart_interval,
            from_date=from_dt.strftime("%Y-%m-%d 09:15"),
            to_date=to_dt.strftime("%Y-%m-%d 15:30"),
        )
        if df is None or df.empty:
            return None, "Angel One SmartAPI", f"No candle rows returned for {symbol.upper()} ({exchange.upper()})."
        return df, "Angel One SmartAPI", None
    except Exception as exc:
        logger.warning("Real SmartAPI fetch failed for %s (%s): %s", symbol, exchange, exc)
        return None, "Angel One SmartAPI", str(exc)
    finally:
        try:
            adapter.disconnect()
        except Exception:
            pass


app = FastAPI(title="SmartStock AI", version="1.0.0", dependencies=[Depends(rate_limit_guard)])
app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(FRONTEND_DIR / "templates"))


@app.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request=request, name="index.html")


@app.get("/api/dashboard")
async def get_dashboard() -> Dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat()
    market = classify_market_condition(
        nifty_change_pct=None,
        banknifty_change_pct=None,
        sensex_change_pct=None,
        india_vix=None,
        data_source="Angel One SmartAPI (Index feed not yet wired)",
        last_updated=now_iso,
    )

    df_15m, src_15m, err_15m = _fetch_real_candles("INFY", "NSE", "15m")
    df_1d, src_1d, err_1d = _fetch_real_candles("INFY", "NSE", "1D")

    cards = []
    if df_15m is not None and not df_15m.empty:
        intra_setup = analyze_intraday("INFY", "NSE", df_15m, "15m")
        cards.append(
            asdict(
                build_recommendation_card(
                    intra_setup,
                    data_source=src_15m,
                    data_timestamp=str(df_15m["timestamp"].iloc[-1]),
                    is_stale=False,
                    market_regime=market.regime,
                )
            )
        )

    if df_1d is not None and not df_1d.empty:
        swing_setup = analyze_swing("INFY", "NSE", df_1d, "1D")
        cards.append(
            asdict(
                build_recommendation_card(
                    swing_setup,
                    data_source=src_1d,
                    data_timestamp=str(df_1d["timestamp"].iloc[-1]),
                    is_stale=False,
                    market_regime=market.regime,
                )
            )
        )

    active_cards = [c for c in cards if c["has_recommendation"]]
    data_notices = [e for e in (err_15m, err_1d) if e]

    return {
        "market": asdict(market),
        "data_status": {
            "has_real_candles": len(cards) > 0,
            "message": "; ".join(data_notices) if data_notices else "Real broker candle data loaded.",
        },
        "recommendations": active_cards,
        "by_module": {
            "scalping": [],
            "intraday": [c for c in active_cards if c.get("module") == "INTRADAY"],
            "swing": [c for c in active_cards if c.get("module") == "SWING"],
            "longterm": [],
        },
        "alerts": db.list_chartink_alerts(limit=25),
        "watchlist": db.list_watchlist(),
        "paper_summary": paper_journal.summary(),
        "paper_trades": [asdict(t) for t in paper_journal.trades.values()],
        "settings": {
            "active_broker": app_state["active_broker"],
            "live_order_execution_enabled": False,
        },
    }


@app.get("/api/chart")
async def get_chart(symbol: str = "INFY", exchange: str = "NSE", timeframe: str = "15m") -> Dict[str, Any]:
    df, src, err = _fetch_real_candles(symbol, exchange, timeframe)
    if df is None or df.empty:
        return {
            "symbol": symbol.upper(),
            "exchange": exchange.upper(),
            "timeframe": timeframe,
            "source": src,
            "available": False,
            "error": err or NO_SETUP_MESSAGE,
            "candles": [],
        }

    enriched = add_all_indicators(df).replace({np.nan: None})
    enriched["timestamp"] = enriched["timestamp"].astype(str)
    return {
        "symbol": symbol.upper(),
        "exchange": exchange.upper(),
        "timeframe": timeframe,
        "source": src,
        "available": True,
        "latest_close": float(df["close"].iloc[-1]),
        "latest_timestamp": str(df["timestamp"].iloc[-1]),
        "candles": enriched.to_dict(orient="records"),
    }


@app.post("/api/webhooks/chartink")
async def chartink_webhook(
    payload: ChartinkWebhookPayload,
    x_webhook_token: Optional[str] = Header(default=None),
    token: Optional[str] = Query(default=None),
) -> Dict[str, Any]:
    expected_token = os.getenv("CHARTINK_WEBHOOK_TOKEN", "").strip()
    provided = (x_webhook_token or token or "").strip()
    if expected_token and provided != expected_token:
        raise HTTPException(status_code=401, detail="Invalid Chartink webhook token.")

    parsed = parse_chartink_webhook(payload)
    if not parsed:
        raise HTTPException(status_code=400, detail="No valid stock symbols found in webhook payload.")

    saved_count = db.add_chartink_alerts(parsed)
    logger.info("Stored %d Chartink webhook alerts", saved_count)
    return {"status": "ok", "stored": saved_count, "alerts": parsed}


class CsvImportRequest(BaseModel):
    csv_text: str
    alert_name: str = "Chartink CSV Import"


@app.post("/api/chartink/csv")
async def chartink_csv_import(req: CsvImportRequest) -> Dict[str, Any]:
    try:
        parsed = parse_chartink_csv(req.csv_text, alert_name=req.alert_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    saved_count = db.add_chartink_alerts(parsed)
    return {"status": "ok", "stored": saved_count, "alerts": parsed}


@app.post("/api/screener/builtin")
async def builtin_screener(exchange: str = "NSE") -> Dict[str, Any]:
    sample_syms = ["INFY", "SBIN", "RELIANCE", "TCS"]
    frames: Dict[str, pd.DataFrame] = {}
    errors: Dict[str, str] = {}
    for s in sample_syms:
        df, _, err = _fetch_real_candles(s, exchange, "1D")
        if df is not None and not df.empty:
            frames[s] = df
        elif err:
            errors[s] = err
    hits = run_builtin_python_screener(frames, exchange=exchange)
    if hits:
        db.add_chartink_alerts(hits)
    return {"status": "ok", "hits": hits, "errors": errors}


class WatchlistAddRequest(BaseModel):
    symbol: str
    exchange: str = "NSE"
    notes: str = ""


@app.post("/api/watchlist")
async def add_watchlist(req: WatchlistAddRequest) -> Dict[str, Any]:
    if not req.symbol.strip():
        raise HTTPException(status_code=400, detail="Symbol is required.")
    item = db.add_watchlist_symbol(req.symbol, req.exchange, req.notes)
    return {"status": "ok", "item": item, "watchlist": db.list_watchlist()}


class PositionSizeRequest(BaseModel):
    capital: float = 100000.0
    max_risk_pct: float = 1.0
    entry_price: float
    stop_loss: float


@app.post("/api/risk/position-size")
async def api_position_size(req: PositionSizeRequest) -> Dict[str, Any]:
    rm = RiskManager(RiskConfig(capital=req.capital, max_risk_per_trade_pct=req.max_risk_pct))
    res = rm.calculate_position_size(entry_price=req.entry_price, stop_loss=req.stop_loss)
    return asdict(res)


class PaperOpenRequest(BaseModel):
    symbol: str
    exchange: str = "NSE"
    side: str = "LONG"
    quantity: int
    entry_price: float
    stop_loss: Optional[float] = None
    target_1: Optional[float] = None
    notes: str = ""


@app.post("/api/paper-trades/open")
async def open_paper_trade(req: PaperOpenRequest) -> Dict[str, Any]:
    if req.quantity <= 0 or req.entry_price <= 0:
        raise HTTPException(status_code=400, detail="Quantity and entry_price must be positive.")
    trade = paper_journal.open_trade(
        symbol=req.symbol,
        exchange=req.exchange,
        side=req.side,
        quantity=req.quantity,
        entry_price=req.entry_price,
        stop_loss=req.stop_loss,
        target_1=req.target_1,
        notes=req.notes,
    )
    return {"status": "ok", "trade": asdict(trade), "summary": paper_journal.summary()}


class PaperCloseRequest(BaseModel):
    trade_id: str
    exit_price: float


@app.post("/api/paper-trades/close")
async def close_paper_trade(req: PaperCloseRequest) -> Dict[str, Any]:
    try:
        trade = paper_journal.close_trade(req.trade_id, req.exit_price)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"status": "ok", "trade": asdict(trade), "summary": paper_journal.summary()}


@app.get("/api/backtest")
async def api_backtest(symbol: str = "INFY", exchange: str = "NSE", style: str = "SWING") -> Dict[str, Any]:
    df, _, err = _fetch_real_candles(symbol, exchange, "1D" if style.upper() == "SWING" else "15m")
    if df is None or df.empty:
        return {
            "available": False,
            "error": err or NO_SETUP_MESSAGE,
            "summary": None,
            "indicator_guide": INDICATOR_SUITABILITY_GUIDE,
        }
    summary = run_ema_vwap_backtest(df, style=style.upper())
    return {
        "available": True,
        "summary": asdict(summary),
        "indicator_guide": INDICATOR_SUITABILITY_GUIDE,
    }


class BrokerSettingRequest(BaseModel):
    active_broker: str


@app.post("/api/settings/broker")
async def update_broker_setting(req: BrokerSettingRequest) -> Dict[str, Any]:
    chosen = req.active_broker.strip().lower()
    if chosen not in {"angel_one", "upstox", "zerodha"}:
        raise HTTPException(status_code=400, detail="Unsupported broker selection.")
    adapter = create_broker_adapter(chosen)
    app_state["active_broker"] = chosen
    return {
        "status": "ok",
        "active_broker": chosen,
        "adapter_class": type(adapter).__name__,
        "live_order_execution_enabled": False,
    }
