"""Scalping analysis module (1m / 3m candles: VWAP, EMA 9/21, RSI, RelVol, Supertrend, ATR)."""

from typing import Optional
import pandas as pd

from app.indicators.technical import add_all_indicators
from app.strategies.base import StrategySetup, calc_rr


def analyze_scalping(
    symbol: str,
    exchange: str,
    df: pd.DataFrame,
    timeframe: str = "3m",
) -> StrategySetup:
    """Evaluate short-horizon scalping setups with explicit latency and slippage warnings."""
    base_warnings = [
        "Scalping carries high execution latency and slippage risk, especially on fast ticks or mobile data.",
        "Not a guaranteed-profit signal; confirm spread and order-book depth before paper/live action.",
    ]

    if df is None or len(df) < 25:
        return StrategySetup(
            module="SCALPING",
            symbol=symbol,
            exchange=exchange,
            timeframe=timeframe,
            direction="NO_SETUP",
            has_setup=False,
            current_price=None,
            indicators_used=["VWAP", "EMA 9", "EMA 21", "RSI 14", "Volume/RelVol", "Supertrend", "ATR 14"],
            reasons=["Insufficient candle history for scalping indicators (need at least 25 bars)."],
            warnings=base_warnings,
        )

    enriched = add_all_indicators(df)
    curr = enriched.iloc[-1]
    prev = enriched.iloc[-2]

    close = float(curr["close"]) if pd.notna(curr["close"]) else None
    atr = float(curr["atr_14"]) if pd.notna(curr["atr_14"]) and float(curr["atr_14"]) > 0 else None
    vwap = float(curr["vwap"]) if pd.notna(curr["vwap"]) else None
    ema9 = float(curr["ema_9"]) if pd.notna(curr["ema_9"]) else None
    ema21 = float(curr["ema_21"]) if pd.notna(curr["ema_21"]) else None
    prev_ema9 = float(prev["ema_9"]) if pd.notna(prev["ema_9"]) else None
    prev_ema21 = float(prev["ema_21"]) if pd.notna(prev["ema_21"]) else None
    rsi = float(curr["rsi_14"]) if pd.notna(curr["rsi_14"]) else None
    rel_vol = float(curr["rel_volume"]) if pd.notna(curr["rel_volume"]) else None
    st_dir = int(curr["supertrend_dir"]) if pd.notna(curr["supertrend_dir"]) else 0

    if close is None or atr is None or vwap is None or ema9 is None or ema21 is None:
        return StrategySetup(
            module="SCALPING",
            symbol=symbol,
            exchange=exchange,
            timeframe=timeframe,
            direction="NO_SETUP",
            has_setup=False,
            current_price=close,
            indicators_used=["VWAP", "EMA 9", "EMA 21", "RSI 14", "Volume/RelVol", "Supertrend", "ATR 14"],
            reasons=["Required indicator values missing or incomplete on latest bar."],
            warnings=base_warnings,
        )

    reasons = []
    invalidations = []
    direction = "NO_SETUP"

    bull_ema_cross = (prev_ema9 is not None and prev_ema21 is not None and prev_ema9 <= prev_ema21 and ema9 > ema21)
    bull_trend = close > vwap and ema9 > ema21 and st_dir == 1 and (rsi is None or 48 <= rsi <= 75)
    bull_vol_ok = rel_vol is None or rel_vol >= 1.1

    bear_ema_cross = (prev_ema9 is not None and prev_ema21 is not None and prev_ema9 >= prev_ema21 and ema9 < ema21)
    bear_trend = close < vwap and ema9 < ema21 and st_dir == -1 and (rsi is None or 25 <= rsi <= 52)
    bear_vol_ok = rel_vol is None or rel_vol >= 1.1

    if (bull_trend or bull_ema_cross) and bull_vol_ok:
        direction = "BULLISH"
        entry_low = round(min(close, ema9), 2)
        entry_high = round(max(close, ema9), 2)
        entry_mid = round((entry_low + entry_high) / 2.0, 2)
        stop_loss = round(min(entry_mid - 1.0 * atr, vwap - 0.5 * atr), 2)
        if stop_loss >= entry_mid:
            stop_loss = round(entry_mid - 1.0 * atr, 2)
        risk = max(0.05, entry_mid - stop_loss)
        t1 = round(entry_mid + 1.5 * risk, 2)
        t2 = round(entry_mid + 2.5 * risk, 2)

        if bull_ema_cross:
            reasons.append("EMA 9 crossed above EMA 21 on short scalping timeframe")
        if close > vwap:
            reasons.append(f"Price ({close:.2f}) trading above VWAP ({vwap:.2f})")
        if ema9 > ema21:
            reasons.append(f"Fast trend aligned: EMA 9 ({ema9:.2f}) > EMA 21 ({ema21:.2f})")
        if st_dir == 1:
            reasons.append("Supertrend in bullish direction (+1)")
        if rel_vol is not None:
            reasons.append(f"Relative volume at {rel_vol:.2f}x")
        if rsi is not None:
            reasons.append(f"RSI(14) at {rsi:.1f}")

        invalidations.extend([
            f"1m/3m candle closes below VWAP ({vwap:.2f}) or stop-loss ({stop_loss:.2f})",
            "Supertrend flips bearish (-1) or volume dries up sharply",
        ])

    elif (bear_trend or bear_ema_cross) and bear_vol_ok:
        direction = "BEARISH"
        entry_low = round(min(close, ema9), 2)
        entry_high = round(max(close, ema9), 2)
        entry_mid = round((entry_low + entry_high) / 2.0, 2)
        stop_loss = round(max(entry_mid + 1.0 * atr, vwap + 0.5 * atr), 2)
        if stop_loss <= entry_mid:
            stop_loss = round(entry_mid + 1.0 * atr, 2)
        risk = max(0.05, stop_loss - entry_mid)
        t1 = round(entry_mid - 1.5 * risk, 2)
        t2 = round(entry_mid - 2.5 * risk, 2)

        if bear_ema_cross:
            reasons.append("EMA 9 crossed below EMA 21 on short scalping timeframe")
        if close < vwap:
            reasons.append(f"Price ({close:.2f}) trading below VWAP ({vwap:.2f})")
        if ema9 < ema21:
            reasons.append(f"Fast trend aligned: EMA 9 ({ema9:.2f}) < EMA 21 ({ema21:.2f})")
        if st_dir == -1:
            reasons.append("Supertrend in bearish direction (-1)")
        if rel_vol is not None:
            reasons.append(f"Relative volume at {rel_vol:.2f}x")
        if rsi is not None:
            reasons.append(f"RSI(14) at {rsi:.1f}")

        invalidations.extend([
            f"1m/3m candle closes above VWAP ({vwap:.2f}) or stop-loss ({stop_loss:.2f})",
            "Supertrend flips bullish (+1) or sharp short-covering spike occurs",
        ])
    else:
        return StrategySetup(
            module="SCALPING",
            symbol=symbol,
            exchange=exchange,
            timeframe=timeframe,
            direction="NO_SETUP",
            has_setup=False,
            current_price=round(close, 2),
            indicators_used=["VWAP", "EMA 9", "EMA 21", "RSI 14", "Volume/RelVol", "Supertrend", "ATR 14"],
            reasons=["No aligned scalping momentum, VWAP, or volume setup on latest candle."],
            warnings=base_warnings,
        )

    entry_mid = round((entry_low + entry_high) / 2.0, 2)
    risk_per_share = round(abs(entry_mid - stop_loss), 2)
    reward_t1 = round(abs(t1 - entry_mid), 2)
    rr1: Optional[float] = calc_rr(entry_mid, stop_loss, t1, direction)
    rr2: Optional[float] = calc_rr(entry_mid, stop_loss, t2, direction)

    return StrategySetup(
        module="SCALPING",
        symbol=symbol,
        exchange=exchange,
        timeframe=timeframe,
        direction=direction,
        has_setup=True,
        current_price=round(close, 2),
        entry_low=entry_low,
        entry_high=entry_high,
        stop_loss=stop_loss,
        target_1=t1,
        target_2=t2,
        risk_per_share=risk_per_share,
        reward_t1_per_share=reward_t1,
        risk_reward_t1=rr1,
        risk_reward_t2=rr2,
        expected_holding="Minutes (intraday scalping)",
        indicators_used=["VWAP", "EMA 9", "EMA 21", "RSI 14", "Volume/RelVol", "Supertrend", "ATR 14"],
        reasons=reasons,
        invalidations=invalidations,
        warnings=base_warnings,
    )
