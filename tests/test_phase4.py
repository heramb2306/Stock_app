"""Phase 4 verification test for instrument master, indicators, and stock scanner."""

import sys
from pathlib import Path
import numpy as np
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.market_data.instruments import InstrumentManager
from app.scanner.engine import ScanFilterConfig, StockScanner


def main() -> None:
    # 1. Test dual-listing deduplication with sample NSE & BSE rows
    sample_rows = [
        {"exch_seg": "NSE", "token": "2885", "symbol": "RELIANCE-EQ", "tradingsymbol": "RELIANCE-EQ", "name": "RELIANCE INDUSTRIES", "isin": "INE002A01018", "lotsize": 1},
        {"exch_seg": "BSE", "token": "500325", "symbol": "RELIANCE", "tradingsymbol": "RELIANCE", "name": "RELIANCE INDUSTRIES", "isin": "INE002A01018", "lotsize": 1},
        {"exch_seg": "NSE", "token": "9999", "symbol": "SUSPTEST-BE", "tradingsymbol": "SUSPTEST-BE", "name": "RESTRICTED CO", "isin": "INE999A01011", "lotsize": 1},
        {"exch_seg": "NSE", "token": "8888", "symbol": "NIFTYBEES-EQ", "tradingsymbol": "NIFTYBEES-EQ", "name": "NIPPON INDIA ETF NIFTY 50 BEES", "isin": "INE467B01029", "lotsize": 1},
    ]

    mgr = InstrumentManager(cache_path=ROOT_DIR / "data" / "test_scrip_master.json")
    all_inst = mgr.load_instruments(raw_rows=sample_rows)
    deduped = mgr.deduplicate_for_scan(preferred_exchange="NSE", include_etfs=True)

    print(f"1. Loaded {len(all_inst)} raw instruments -> {len(deduped)} deduplicated eligible items.")
    reliance = [x for x in deduped if x.symbol == "RELIANCE"][0]
    assert reliance.is_dual_listed is True and reliance.other_exchange == "BSE"

    # 2. Test indicators & scanner on 60 bars of synthetic OHLCV data
    dates = pd.date_range("2026-12-01 09:15", periods=60, freq="15min")
    base = 1200.0 + np.cumsum(np.random.default_rng(42).normal(0.4, 2.0, size=60))
    df = pd.DataFrame({
        "timestamp": dates,
        "open": base - 0.5,
        "high": base + 2.5,
        "low": base - 2.5,
        "close": base,
        "volume": np.full(60, 150000, dtype=int),
    })

    scanner = StockScanner(config=ScanFilterConfig(min_candles=30, min_volume=10000, min_traded_value=500000, min_avg_daily_volume=20000))
    res = scanner.evaluate_instrument(reliance, df)
    print(f"2. Scan result for {res.symbol} ({res.exchange}): eligible={res.eligible}, flags={res.flags}")
    print("   Latest indicator keys:", sorted(res.metrics.keys()))
    assert res.eligible is True and "vwap" in res.metrics and "rsi_14" in res.metrics

    print("Phase 4 verification passed!")


if __name__ == "__main__":
    main()
