"""Phase 5 verification test across Scalping, Intraday, Swing, and Long-Term modules."""

import sys
from pathlib import Path
import numpy as np
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.strategies.scalping import analyze_scalping
from app.strategies.intraday import analyze_intraday
from app.strategies.swing import analyze_swing
from app.strategies.longterm import analyze_long_term


def _make_uptrend_df(n: int = 80, freq: str = "15min", start: str = "2026-12-10 09:15") -> pd.DataFrame:
    dates = pd.date_range(start, periods=n, freq=freq)
    rng = np.random.default_rng(101)
    steps = rng.normal(0.8, 1.2, size=n)
    steps[0] = 0.0
    close = 500.0 + np.cumsum(steps)
    return pd.DataFrame({
        "timestamp": dates,
        "open": close - 0.6,
        "high": close + 2.2,
        "low": close - 1.8,
        "close": close,
        "volume": rng.integers(120000, 300000, size=n),
    })


def main() -> None:
    df_short = _make_uptrend_df(n=60, freq="3min", start="2026-12-11 09:15")
    df_intra = _make_uptrend_df(n=60, freq="15min", start="2026-12-10 09:15")
    df_daily = _make_uptrend_df(n=90, freq="1D", start="2026-08-01")

    sc = analyze_scalping("SBIN", "NSE", df_short, timeframe="3m")
    intra = analyze_intraday("SBIN", "NSE", df_intra, timeframe="15m")
    sw = analyze_swing("SBIN", "NSE", df_daily, timeframe="1D")

    # Long-term with missing fundamentals must NOT recommend on price alone
    lt_missing = analyze_long_term("SBIN", "NSE", df_daily, fundamentals={}, timeframe="1W")
    assert lt_missing.has_setup is False

    # Long-term with verified fundamentals
    lt_ok = analyze_long_term(
        "SBIN",
        "NSE",
        df_daily,
        fundamentals={
            "sector": "Banking",
            "roe_pct": 18.5,
            "roce_pct": 14.2,
            "debt_to_equity": 0.9,
            "pe_ratio": 11.4,
            "sector_avg_pe": 16.0,
        },
        timeframe="1W",
    )

    print("Scalping:", sc.direction, "has_setup=", sc.has_setup, "SL=", sc.stop_loss, "T1=", sc.target_1, "RR1=", sc.risk_reward_t1)
    print("Intraday:", intra.direction, "has_setup=", intra.has_setup, "SL=", intra.stop_loss, "T1=", intra.target_1, "RR1=", intra.risk_reward_t1)
    print("Swing   :", sw.direction, "has_setup=", sw.has_setup, "SL=", sw.stop_loss, "T1=", sw.target_1, "RR1=", sw.risk_reward_t1)
    print("LT (no data):", lt_missing.has_setup, "| LT (with data):", lt_ok.has_setup, "missing_count=", len(lt_ok.extra["missing_fundamentals"]))

    assert intra.has_setup is False or (intra.stop_loss is not None and intra.risk_reward_t1 is not None)
    assert lt_ok.has_setup is True
    print("Phase 5 verification passed!")


if __name__ == "__main__":
    main()
