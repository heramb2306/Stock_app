"""Phase 8 verification test for SQLite store, Chartink webhook validation, CSV import & fallback screener."""

import sys
from pathlib import Path
import numpy as np
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.database.store import DatabaseManager
from app.integrations.chartink import (
    ChartinkWebhookPayload,
    parse_chartink_csv,
    parse_chartink_webhook,
    run_builtin_python_screener,
)


def main() -> None:
    db_file = ROOT_DIR / "data" / "test_phase8.db"
    if db_file.exists():
        db_file.unlink()

    db = DatabaseManager(db_file)

    # 1. Test Chartink webhook payload validation & storage
    payload = ChartinkWebhookPayload(
        stocks="SBIN, INFY, RELIANCE",
        trigger_prices="845.50, 1890.00, 1295.25",
        triggered_at="2026-12-12 14:15:00",
        scan_name="Intraday Volume Breakout",
    )
    parsed_wh = parse_chartink_webhook(payload)
    inserted = db.add_chartink_alerts(parsed_wh)
    assert inserted == 3
    print("1. Webhook alerts stored:", inserted)

    # 2. Test CSV import fallback
    sample_csv = "Symbol,Close,Volume\nTCS,4120.5,350000\nHDFCBANK,1745.0,620000\n"
    parsed_csv = parse_chartink_csv(sample_csv, alert_name="Swing CSV Export")
    db.add_chartink_alerts(parsed_csv)
    all_alerts = db.list_chartink_alerts(limit=10)
    print("2. Total stored alerts (Webhook + CSV):", len(all_alerts))
    assert len(all_alerts) == 5

    # 3. Test Watchlist CRUD & DB backup
    db.add_watchlist_symbol("SBIN", "NSE", "Watch VWAP breakout")
    wl = db.list_watchlist()
    assert len(wl) == 1 and wl[0]["symbol"] == "SBIN"
    backup_path = db.backup_database()
    assert backup_path.exists()
    print("3. Watchlist item saved & DB backed up to:", backup_path.name)

    # 4. Test built-in Python screener fallback with realistic noisy uptrend + volume spike
    dates = pd.date_range("2026-10-01", periods=80, freq="1D")
    rng = np.random.default_rng(2026)
    close = 500.0 + np.cumsum(rng.normal(1.1, 3.2, size=80))
    vol = rng.integers(90000, 130000, size=80)
    vol[-1] = 260000
    df_up = pd.DataFrame({
        "timestamp": dates,
        "open": close - 1.2,
        "high": close + 3.5,
        "low": close - 3.0,
        "close": close,
        "volume": vol,
    })
    hits = run_builtin_python_screener({"TATAMOTORS": df_up}, exchange="NSE")
    print("4. Built-in Python screener hits:", len(hits), hits[0]["symbol"] if hits else None)
    assert len(hits) == 1

    print("Phase 8 verification passed!")


if __name__ == "__main__":
    main()
