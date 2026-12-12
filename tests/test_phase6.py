"""Phase 6 verification test for recommendation card, backtester, risk manager, and paper journal."""

import sys
from pathlib import Path
import numpy as np
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.strategies.swing import analyze_swing
from app.api.recommender import build_recommendation_card, NO_SETUP_MESSAGE
from app.backtesting.engine import run_ema_vwap_backtest, INDICATOR_SUITABILITY_GUIDE
from app.risk.manager import RiskManager, RiskConfig
from app.paper_trading.journal import PaperTradingJournal


def main() -> None:
    dates = pd.date_range("2026-07-01", periods=140, freq="1D")
    rng = np.random.default_rng(77)
    close = 800.0 + np.cumsum(rng.normal(0.9, 4.0, size=140))
    df = pd.DataFrame({
        "timestamp": dates,
        "open": close - 2.0,
        "high": close + 6.0,
        "low": close - 5.0,
        "close": close,
        "volume": rng.integers(200000, 600000, size=140),
    })

    # 1. Recommendation card & stale-data guard
    setup = analyze_swing("INFY", "NSE", df, timeframe="1D")
    stale_card = build_recommendation_card(setup, "Angel One SmartAPI", str(dates[-1]), is_stale=True)
    assert stale_card.has_recommendation is False and NO_SETUP_MESSAGE in stale_card.message

    live_card = build_recommendation_card(
        setup,
        data_source="Angel One SmartAPI",
        data_timestamp=str(dates[-1]),
        is_stale=False,
        market_regime="BULLISH",
        rel_volume=1.35,
        adx=26.0,
    )
    print("1. Card has_recommendation:", live_card.has_recommendation, "| score:", live_card.internal_score, "| disclaimer:", live_card.score_disclaimer)

    # 2. Backtester & indicator suitability guide
    bt = run_ema_vwap_backtest(df, style="SWING", fast_col="ema_20", slow_col="ema_50", hold_bars=5)
    print("2. Backtest trades:", bt.trades_tested, "| win_rate:", bt.win_rate_pct, "| net_pnl:", bt.net_pnl, "| regimes:", list(bt.regime_breakdown.keys()))
    assert "SWING" in INDICATOR_SUITABILITY_GUIDE

    # 3. Risk manager & paper trading journal
    rm = RiskManager(RiskConfig(capital=100000.0, max_risk_per_trade_pct=1.0))
    ps = rm.calculate_position_size(entry_price=900.0, stop_loss=885.0)
    print("3. Position size qty:", ps.quantity, "| risk INR:", ps.actual_risk_inr, "| live_orders_allowed:", rm.config.live_order_execution_enabled)
    assert ps.quantity == 66

    journal = PaperTradingJournal(starting_capital=100000.0)
    t = journal.open_trade("INFY", "NSE", "LONG", ps.quantity, 900.0, stop_loss=885.0, target_1=930.0)
    journal.close_trade(t.trade_id, 915.0)
    print("4. Paper journal summary:", journal.summary())

    print("Phase 6 verification passed!")


if __name__ == "__main__":
    main()
