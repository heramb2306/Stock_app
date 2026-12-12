"""Historical strategy backtester with walk-forward split, costs, regimes, and indicator guidance."""

from dataclasses import dataclass
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd

from app.indicators.technical import add_all_indicators

INDICATOR_SUITABILITY_GUIDE: Dict[str, Dict[str, Any]] = {
    "SCALPING": {
        "best_indicators": ["VWAP", "EMA 9 & EMA 21", "RSI 14", "Relative Volume", "Supertrend", "ATR 14"],
        "why_useful": "Fast EMAs, VWAP, and relative volume respond quickly to short-term order flow; ATR sizes tight stops.",
        "where_it_fails": "Choppy sideways ticks, wide bid-ask spreads, low volume, or network/execution latency.",
    },
    "INTRADAY": {
        "best_indicators": ["VWAP", "EMA 20 & EMA 50", "RSI 14", "MACD", "ADX 14", "ATR 14", "ORB / Prev H-L"],
        "why_useful": "Combines intraday session reference levels (VWAP, ORB, prior high/low) with trend/momentum confirmation.",
        "where_it_fails": "Range-bound low-ADX days or sudden news spikes that whipsaw moving averages.",
    },
    "SWING": {
        "best_indicators": ["EMA 20, 50 & 200", "RSI 14", "MACD", "ADX 14", "Supertrend", "Support/Resistance"],
        "why_useful": "Daily trend stack and structural swing levels filter out intraday noise over multi-day to multi-week holds.",
        "where_it_fails": "Extended consolidation phases or sharp overnight/weekend gap events.",
    },
    "LONG_TERM": {
        "best_indicators": ["Weekly/Monthly EMAs", "Revenue/Profit/EPS Growth", "ROE & ROCE", "Debt/Equity", "Cash Flow", "P/E & P/B"],
        "why_useful": "Business fundamentals and cash generation anchor multi-year theses; long-term MAs contextualize cycle position.",
        "where_it_fails": "Relying solely on price momentum without checking earnings quality, balance sheet health, or valuation.",
    },
}


@dataclass
class BacktestSummary:
    strategy_name: str
    style: str
    split_mode: str
    trades_tested: int
    win_rate_pct: float
    profit_factor: Optional[float]
    avg_profit_per_trade: float
    avg_loss_per_trade: float
    max_drawdown_pct: float
    avg_risk_reward: Optional[float]
    gross_pnl: float
    estimated_costs: float
    net_pnl: float
    regime_breakdown: Dict[str, Dict[str, Any]]
    notes: List[str]


def _classify_regime_series(df: pd.DataFrame) -> pd.Series:
    ret_20 = df["close"].pct_change(20)
    vol_20 = df["close"].pct_change().rolling(20).std()
    vol_med = vol_20.median()
    regimes = []
    for r, v in zip(ret_20, vol_20):
        if pd.isna(r):
            regimes.append("UNKNOWN")
        elif pd.notna(vol_med) and pd.notna(v) and v > vol_med * 1.5:
            regimes.append("HIGH_VOLATILITY")
        elif r > 0.03:
            regimes.append("BULLISH")
        elif r < -0.03:
            regimes.append("BEARISH")
        else:
            regimes.append("SIDEWAYS")
    return pd.Series(regimes, index=df.index)


def run_ema_vwap_backtest(
    df: pd.DataFrame,
    style: str = "INTRADAY",
    fast_col: str = "ema_20",
    slow_col: str = "ema_50",
    hold_bars: int = 5,
    stop_atr_mult: float = 1.2,
    target_atr_mult: float = 2.0,
    cost_bps_roundtrip: float = 10.0,
    train_fraction: float = 0.7,
) -> BacktestSummary:
    """
    Out-of-sample / walk-forward style evaluation using strictly prior-bar signals (no look-ahead).
    Evaluates on the out-of-sample slice (last 1 - train_fraction of data) to avoid in-sample overfitting.
    """
    notes = [
        "Signals are evaluated on closed prior bars only to avoid look-ahead bias.",
        "Backtest runs on the provided historical sample; survivorship bias exists if testing only currently listed/liquid stocks.",
        "Past backtest performance does not guarantee future results.",
    ]

    if df is None or len(df) < 60:
        return BacktestSummary(
            strategy_name=f"{fast_col.upper()}/{slow_col.upper()} Trend Backtest",
            style=style,
            split_mode="out_of_sample",
            trades_tested=0,
            win_rate_pct=0.0,
            profit_factor=None,
            avg_profit_per_trade=0.0,
            avg_loss_per_trade=0.0,
            max_drawdown_pct=0.0,
            avg_risk_reward=None,
            gross_pnl=0.0,
            estimated_costs=0.0,
            net_pnl=0.0,
            regime_breakdown={},
            notes=notes + ["Insufficient historical bars (< 60) for reliable backtest."],
        )

    enriched = add_all_indicators(df)
    enriched["regime"] = _classify_regime_series(enriched)

    split_idx = max(35, min(len(enriched) - hold_bars - 2, int(len(enriched) * train_fraction)))
    oos_df = enriched.iloc[split_idx:].reset_index(drop=True)

    trades: List[Dict[str, Any]] = []
    # Step non-overlapping windows of hold_bars on out-of-sample data
    i = 1
    while i + hold_bars < len(oos_df):
        prev_row = oos_df.iloc[i - 1]
        entry_row = oos_df.iloc[i]
        exit_row = oos_df.iloc[i + hold_bars]

        f_val = prev_row.get(fast_col)
        s_val = prev_row.get(slow_col)
        atr_val = prev_row.get("atr_14")
        entry_px = float(entry_row["open"]) if pd.notna(entry_row["open"]) else None

        if entry_px is None or entry_px <= 0 or pd.isna(f_val) or pd.isna(s_val) or pd.isna(atr_val) or float(atr_val) <= 0:
            i += 1
            continue

        signal: Optional[str] = None
        if float(f_val) > float(s_val):
            signal = "LONG"
        elif float(f_val) < float(s_val):
            signal = "SHORT"

        if signal is None:
            i += 1
            continue

        atr_f = float(atr_val)
        stop_dist = max(0.05, stop_atr_mult * atr_f)
        target_dist = max(0.05, target_atr_mult * atr_f)
        rr = round(target_dist / stop_dist, 2)

        window = oos_df.iloc[i : i + hold_bars + 1]
        gross_pts = 0.0
        if signal == "LONG":
            stop_px = entry_px - stop_dist
            target_px = entry_px + target_dist
            hit_stop = (window["low"] <= stop_px).any()
            hit_tgt = (window["high"] >= target_px).any()
            if hit_stop:
                gross_pts = stop_px - entry_px
            elif hit_tgt:
                gross_pts = target_px - entry_px
            else:
                gross_pts = float(exit_row["close"]) - entry_px
        else:
            stop_px = entry_px + stop_dist
            target_px = entry_px - target_dist
            hit_stop = (window["high"] >= stop_px).any()
            hit_tgt = (window["low"] <= target_px).any()
            if hit_stop:
                gross_pts = entry_px - stop_px
            elif hit_tgt:
                gross_pts = entry_px - target_px
            else:
                gross_pts = entry_px - float(exit_row["close"])

        cost_pts = entry_px * (cost_bps_roundtrip / 10000.0)
        net_pts = gross_pts - cost_pts

        trades.append({
            "gross_pnl": gross_pts,
            "cost": cost_pts,
            "net_pnl": net_pts,
            "rr": rr,
            "regime": str(prev_row.get("regime", "UNKNOWN")),
        })
        i += hold_bars

    if not trades:
        return BacktestSummary(
            strategy_name=f"{fast_col.upper()}/{slow_col.upper()} Trend Backtest",
            style=style,
            split_mode=f"out_of_sample ({int((1 - train_fraction) * 100)}% test slice)",
            trades_tested=0,
            win_rate_pct=0.0,
            profit_factor=None,
            avg_profit_per_trade=0.0,
            avg_loss_per_trade=0.0,
            max_drawdown_pct=0.0,
            avg_risk_reward=None,
            gross_pnl=0.0,
            estimated_costs=0.0,
            net_pnl=0.0,
            regime_breakdown={},
            notes=notes,
        )

    tdf = pd.DataFrame(trades)
    wins = tdf[tdf["net_pnl"] > 0]["net_pnl"]
    losses = tdf[tdf["net_pnl"] < 0]["net_pnl"]

    win_rate = round((len(wins) / len(tdf)) * 100.0, 2)
    avg_win = round(float(wins.mean()), 2) if len(wins) > 0 else 0.0
    avg_loss = round(float(losses.mean()), 2) if len(losses) > 0 else 0.0

    gross_profit_sum = float(wins.sum()) if len(wins) > 0 else 0.0
    gross_loss_abs = abs(float(losses.sum())) if len(losses) > 0 else 0.0
    pf = round(gross_profit_sum / gross_loss_abs, 2) if gross_loss_abs > 0 else None

    cum_net = tdf["net_pnl"].cumsum()
    peak = cum_net.cummax()
    dd = peak - cum_net
    max_dd_abs = float(dd.max()) if len(dd) > 0 else 0.0
    ref_price = float(oos_df["close"].iloc[0]) if float(oos_df["close"].iloc[0]) > 0 else 1.0
    max_dd_pct = round((max_dd_abs / ref_price) * 100.0, 2)

    regime_breakdown: Dict[str, Dict[str, Any]] = {}
    for reg, grp in tdf.groupby("regime"):
        reg_wins = (grp["net_pnl"] > 0).sum()
        regime_breakdown[str(reg)] = {
            "trades": int(len(grp)),
            "win_rate_pct": round((reg_wins / len(grp)) * 100.0, 2),
            "net_pnl": round(float(grp["net_pnl"].sum()), 2),
        }

    return BacktestSummary(
        strategy_name=f"{fast_col.upper()}/{slow_col.upper()} Trend Backtest",
        style=style,
        split_mode=f"out_of_sample ({int(round((1 - train_fraction) * 100))}% test slice)",
        trades_tested=int(len(tdf)),
        win_rate_pct=win_rate,
        profit_factor=pf,
        avg_profit_per_trade=avg_win,
        avg_loss_per_trade=avg_loss,
        max_drawdown_pct=max_dd_pct,
        avg_risk_reward=round(float(tdf["rr"].mean()), 2),
        gross_pnl=round(float(tdf["gross_pnl"].sum()), 2),
        estimated_costs=round(float(tdf["cost"].sum()), 2),
        net_pnl=round(float(tdf["net_pnl"].sum()), 2),
        regime_breakdown=regime_breakdown,
        notes=notes,
    )
