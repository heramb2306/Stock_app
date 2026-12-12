"""Swing trading analysis module (Daily candles: EMA 20/50/200, RSI, MACD, ADX, Supertrend, Volume, S/R)."""

from typing import Optional
import pandas as pd

from app.indicators.technical import add_all_indicators
from app.strategies.base import StrategySetup, calc_rr


def analyze_swing(
    symbol: str,
    exchange: str,
    df: pd.DataFrame,
    timeframe: str = "1D",
) -> StrategySetup:
    """Evaluate multi-day to multi-week swing setups on daily candles."""
    base_warnings = [
        "Swing trades carry overnight and weekend gap/event risk.",
        "Historical chart structure does not guarantee future price movement.",
    ]

    if df is None or len(df) < 55:
        return StrategySetup(
            module="SWING",
            symbol=symbol,
            exchange=exchange,
            timeframe=timeframe,
            direction="NO_SETUP",
            has_setup=False,
            current_price=None,
            indicators_used=["EMA 20", "EMA 50", "EMA 200", "RSI 14", "MACD", "ADX 14", "Supertrend", "Volume", "Support/Resistance"],
            reasons=["Insufficient daily bars for swing analysis (need at least 55 daily candles)."],
            warnings=base_warnings,
        )

    enriched = add_all_indicators(df)
    curr = enriched.iloc[-1]

    close = float(curr["close"]) if pd.notna(curr["close"]) else None
    atr = float(curr["atr_14"]) if pd.notna(curr["atr_14"]) and float(curr["atr_14"]) > 0 else None
    ema20 = float(curr["ema_20"]) if pd.notna(curr["ema_20"]) else None
    ema50 = float(curr["ema_50"]) if pd.notna(curr["ema_50"]) else None
    ema200 = float(curr["ema_200"]) if pd.notna(curr["ema_200"]) else None
    rsi = float(curr["rsi_14"]) if pd.notna(curr["rsi_14"]) else None
    macd_hist = float(curr["macd_hist"]) if pd.notna(curr["macd_hist"]) else None
    adx = float(curr["adx_14"]) if pd.notna(curr["adx_14"]) else None
    st_dir = int(curr["supertrend_dir"]) if pd.notna(curr["supertrend_dir"]) else 0
    res_20 = float(curr["recent_high_20"]) if pd.notna(curr["recent_high_20"]) else None
    sup_20 = float(curr["recent_low_20"]) if pd.notna(curr["recent_low_20"]) else None

    if close is None or atr is None or ema20 is None or ema50 is None:
        return StrategySetup(
            module="SWING",
            symbol=symbol,
            exchange=exchange,
            timeframe=timeframe,
            direction="NO_SETUP",
            has_setup=False,
            current_price=close,
            indicators_used=["EMA 20", "EMA 50", "EMA 200", "RSI 14", "MACD", "ADX 14", "Supertrend", "Volume", "Support/Resistance"],
            reasons=["Incomplete daily indicator values on latest bar."],
            warnings=base_warnings,
        )

    bull_pts = 0
    bear_pts = 0
    bull_reasons = []
    bear_reasons = []

    if close > ema20 and ema20 > ema50:
        bull_pts += 2
        bull_reasons.append(f"Bullish moving-average stack: Close ({close:.2f}) > EMA 20 ({ema20:.2f}) > EMA 50 ({ema50:.2f})")
    elif close < ema20 and ema20 < ema50:
        bear_pts += 2
        bear_reasons.append(f"Bearish moving-average stack: Close ({close:.2f}) < EMA 20 ({ema20:.2f}) < EMA 50 ({ema50:.2f})")

    if ema200 is not None:
        if close > ema200:
            bull_pts += 1
            bull_reasons.append(f"Price above 200-day EMA ({ema200:.2f})")
        else:
            bear_pts += 1
            bear_reasons.append(f"Price below 200-day EMA ({ema200:.2f})")

    if st_dir == 1:
        bull_pts += 1
        bull_reasons.append("Daily Supertrend bullish (+1)")
    elif st_dir == -1:
        bear_pts += 1
        bear_reasons.append("Daily Supertrend bearish (-1)")

    if macd_hist is not None:
        if macd_hist > 0:
            bull_pts += 1
            bull_reasons.append("Daily MACD histogram positive")
        elif macd_hist < 0:
            bear_pts += 1
            bear_reasons.append("Daily MACD histogram negative")

    if rsi is not None:
        if 48 <= rsi <= 72:
            bull_pts += 1
            bull_reasons.append(f"Daily RSI(14) healthy at {rsi:.1f}")
        elif 28 <= rsi <= 52:
            bear_pts += 1
            bear_reasons.append(f"Daily RSI(14) weak at {rsi:.1f}")

    if adx is not None and adx >= 20:
        if bull_pts > bear_pts:
            bull_reasons.append(f"Trend strength confirmed by ADX(14) = {adx:.1f}")
        elif bear_pts > bull_pts:
            bear_reasons.append(f"Trend strength confirmed by ADX(14) = {adx:.1f}")

    if bull_pts >= 3 and bull_pts > bear_pts:
        direction = "BULLISH"
        entry_low = round(min(close, ema20), 2)
        entry_high = round(max(close, ema20), 2)
        entry_mid = round((entry_low + entry_high) / 2.0, 2)
        stop_loss = round(entry_mid - 1.5 * atr, 2)
        if sup_20 is not None and sup_20 < entry_mid and (entry_mid - sup_20) <= 2.5 * atr:
            stop_loss = round(min(stop_loss, sup_20 - 0.25 * atr), 2)
        risk = max(0.10, entry_mid - stop_loss)
        t1 = round(entry_mid + 2.0 * risk, 2)
        t2 = round(max(entry_mid + 3.0 * risk, res_20 or (entry_mid + 3.0 * risk)), 2)
        reasons = bull_reasons
        invalidations = [
            f"Daily close below stop-loss ({stop_loss:.2f}) or EMA 50 ({ema50:.2f})",
            "Loss of bullish market structure (lower high + lower low)",
        ]
    elif bear_pts >= 3 and bear_pts > bull_pts:
        direction = "BEARISH"
        entry_low = round(min(close, ema20), 2)
        entry_high = round(max(close, ema20), 2)
        entry_mid = round((entry_low + entry_high) / 2.0, 2)
        stop_loss = round(entry_mid + 1.5 * atr, 2)
        if res_20 is not None and res_20 > entry_mid and (res_20 - entry_mid) <= 2.5 * atr:
            stop_loss = round(max(stop_loss, res_20 + 0.25 * atr), 2)
        risk = max(0.10, stop_loss - entry_mid)
        t1 = round(entry_mid - 2.0 * risk, 2)
        t2 = round(min(entry_mid - 3.0 * risk, sup_20 or (entry_mid - 3.0 * risk)), 2)
        reasons = bear_reasons
        invalidations = [
            f"Daily close above stop-loss ({stop_loss:.2f}) or EMA 50 ({ema50:.2f})",
            "Reclaim of key swing resistance and bullish trend flip",
        ]
    else:
        return StrategySetup(
            module="SWING",
            symbol=symbol,
            exchange=exchange,
            timeframe=timeframe,
            direction="NO_SETUP",
            has_setup=False,
            current_price=round(close, 2),
            indicators_used=["EMA 20", "EMA 50", "EMA 200", "RSI 14", "MACD", "ADX 14", "Supertrend", "Volume", "Support/Resistance"],
            reasons=["No clear multi-day swing trend or pullback alignment on daily candles."],
            warnings=base_warnings,
        )

    risk_per_share = round(abs(entry_mid - stop_loss), 2)
    reward_t1 = round(abs(t1 - entry_mid), 2)
    rr1: Optional[float] = calc_rr(entry_mid, stop_loss, t1, direction)
    rr2: Optional[float] = calc_rr(entry_mid, stop_loss, t2, direction)

    return StrategySetup(
        module="SWING",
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
        expected_holding="5 to 20 trading days (swing)",
        indicators_used=["EMA 20", "EMA 50", "EMA 200", "RSI 14", "MACD", "ADX 14", "Supertrend", "Volume", "Support/Resistance"],
        reasons=reasons,
        invalidations=invalidations,
        warnings=base_warnings,
        extra={"support_20": round(sup_20, 2) if sup_20 else None, "resistance_20": round(res_20, 2) if res_20 else None},
    )
