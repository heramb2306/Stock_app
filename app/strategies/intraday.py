"""Intraday analysis module (5m / 15m / 30m candles: VWAP, EMA 20/50, RSI, MACD, ADX, ATR, ORB/Prev H-L)."""

from typing import Optional
import pandas as pd

from app.indicators.technical import add_all_indicators
from app.strategies.base import StrategySetup, calc_rr


def analyze_intraday(
    symbol: str,
    exchange: str,
    df: pd.DataFrame,
    timeframe: str = "15m",
) -> StrategySetup:
    """Evaluate intraday setups; never returns an active setup without a stop-loss and risk/reward."""
    base_warnings = [
        "Intraday positions must be managed before market close to avoid overnight gap risk.",
        "Technical setups are decision-support only and do not guarantee profits.",
    ]

    if df is None or len(df) < 35:
        return StrategySetup(
            module="INTRADAY",
            symbol=symbol,
            exchange=exchange,
            timeframe=timeframe,
            direction="NO_SETUP",
            has_setup=False,
            current_price=None,
            indicators_used=["VWAP", "EMA 20", "EMA 50", "RSI 14", "MACD", "ADX 14", "ATR 14", "Volume", "Prev H/L & ORB"],
            reasons=["Insufficient candle history for intraday analysis (need at least 35 bars)."],
            warnings=base_warnings,
        )

    enriched = add_all_indicators(df)
    curr = enriched.iloc[-1]

    close = float(curr["close"]) if pd.notna(curr["close"]) else None
    atr = float(curr["atr_14"]) if pd.notna(curr["atr_14"]) and float(curr["atr_14"]) > 0 else None
    vwap = float(curr["vwap"]) if pd.notna(curr["vwap"]) else None
    ema20 = float(curr["ema_20"]) if pd.notna(curr["ema_20"]) else None
    ema50 = float(curr["ema_50"]) if pd.notna(curr["ema_50"]) else None
    rsi = float(curr["rsi_14"]) if pd.notna(curr["rsi_14"]) else None
    macd_hist = float(curr["macd_hist"]) if pd.notna(curr["macd_hist"]) else None
    adx = float(curr["adx_14"]) if pd.notna(curr["adx_14"]) else None
    rel_vol = float(curr["rel_volume"]) if pd.notna(curr["rel_volume"]) else None

    # Opening range proxy (first 3 bars in series) and prior 20-bar high/low
    orb_high = float(enriched["high"].iloc[:3].max())
    orb_low = float(enriched["low"].iloc[:3].min())
    prev_high = float(curr["recent_high_20"]) if pd.notna(curr["recent_high_20"]) else orb_high
    prev_low = float(curr["recent_low_20"]) if pd.notna(curr["recent_low_20"]) else orb_low

    if close is None or atr is None or vwap is None or ema20 is None or ema50 is None:
        return StrategySetup(
            module="INTRADAY",
            symbol=symbol,
            exchange=exchange,
            timeframe=timeframe,
            direction="NO_SETUP",
            has_setup=False,
            current_price=close,
            indicators_used=["VWAP", "EMA 20", "EMA 50", "RSI 14", "MACD", "ADX 14", "ATR 14", "Volume", "Prev H/L & ORB"],
            reasons=["Incomplete indicator data on latest bar."],
            warnings=base_warnings,
        )

    bull_score = 0
    bear_score = 0
    bull_reasons = []
    bear_reasons = []

    if close > vwap:
        bull_score += 1
        bull_reasons.append(f"Price ({close:.2f}) above VWAP ({vwap:.2f})")
    elif close < vwap:
        bear_score += 1
        bear_reasons.append(f"Price ({close:.2f}) below VWAP ({vwap:.2f})")

    if ema20 > ema50:
        bull_score += 1
        bull_reasons.append(f"EMA 20 ({ema20:.2f}) > EMA 50 ({ema50:.2f})")
    elif ema20 < ema50:
        bear_score += 1
        bear_reasons.append(f"EMA 20 ({ema20:.2f}) < EMA 50 ({ema50:.2f})")

    if macd_hist is not None:
        if macd_hist > 0:
            bull_score += 1
            bull_reasons.append(f"MACD histogram positive ({macd_hist:.2f})")
        elif macd_hist < 0:
            bear_score += 1
            bear_reasons.append(f"MACD histogram negative ({macd_hist:.2f})")

    if rsi is not None:
        if 50 <= rsi <= 72:
            bull_score += 1
            bull_reasons.append(f"RSI(14) bullish momentum ({rsi:.1f})")
        elif 28 <= rsi <= 50:
            bear_score += 1
            bear_reasons.append(f"RSI(14) bearish momentum ({rsi:.1f})")

    if close > orb_high:
        bull_score += 1
        bull_reasons.append(f"Above opening range high ({orb_high:.2f})")
    elif close < orb_low:
        bear_score += 1
        bear_reasons.append(f"Below opening range low ({orb_low:.2f})")

    if rel_vol is not None and rel_vol >= 1.2:
        if bull_score > bear_score:
            bull_score += 1
            bull_reasons.append(f"Volume expansion ({rel_vol:.2f}x avg)")
        elif bear_score > bull_score:
            bear_score += 1
            bear_reasons.append(f"Volume expansion ({rel_vol:.2f}x avg)")

    if adx is not None and adx >= 20:
        if bull_score > bear_score:
            bull_reasons.append(f"ADX(14) trend strength at {adx:.1f}")
        elif bear_score > bull_score:
            bear_reasons.append(f"ADX(14) trend strength at {adx:.1f}")

    if bull_score >= 3 and bull_score > bear_score:
        direction = "BULLISH"
        entry_low = round(min(close, ema20), 2)
        entry_high = round(max(close, ema20), 2)
        entry_mid = round((entry_low + entry_high) / 2.0, 2)
        stop_loss = round(min(entry_mid - 1.25 * atr, vwap - 0.5 * atr), 2)
        if stop_loss >= entry_mid:
            stop_loss = round(entry_mid - 1.25 * atr, 2)
        risk = max(0.05, entry_mid - stop_loss)
        t1 = round(max(entry_mid + 1.5 * risk, prev_high), 2)
        t2 = round(entry_mid + 2.5 * risk, 2)
        reasons = bull_reasons
        invalidations = [
            f"Sustained move below VWAP ({vwap:.2f}) or stop-loss ({stop_loss:.2f})",
            f"Breakdown below opening range low ({orb_low:.2f})",
        ]
    elif bear_score >= 3 and bear_score > bull_score:
        direction = "BEARISH"
        entry_low = round(min(close, ema20), 2)
        entry_high = round(max(close, ema20), 2)
        entry_mid = round((entry_low + entry_high) / 2.0, 2)
        stop_loss = round(max(entry_mid + 1.25 * atr, vwap + 0.5 * atr), 2)
        if stop_loss <= entry_mid:
            stop_loss = round(entry_mid + 1.25 * atr, 2)
        risk = max(0.05, stop_loss - entry_mid)
        t1 = round(min(entry_mid - 1.5 * risk, prev_low), 2)
        t2 = round(entry_mid - 2.5 * risk, 2)
        reasons = bear_reasons
        invalidations = [
            f"Sustained move above VWAP ({vwap:.2f}) or stop-loss ({stop_loss:.2f})",
            f"Breakout above opening range high ({orb_high:.2f})",
        ]
    else:
        return StrategySetup(
            module="INTRADAY",
            symbol=symbol,
            exchange=exchange,
            timeframe=timeframe,
            direction="NO_SETUP",
            has_setup=False,
            current_price=round(close, 2),
            indicators_used=["VWAP", "EMA 20", "EMA 50", "RSI 14", "MACD", "ADX 14", "ATR 14", "Volume", "Prev H/L & ORB"],
            reasons=["Mixed or neutral intraday signals; no high-alignment directional setup."],
            warnings=base_warnings,
        )

    risk_per_share = round(abs(entry_mid - stop_loss), 2)
    reward_t1 = round(abs(t1 - entry_mid), 2)
    rr1: Optional[float] = calc_rr(entry_mid, stop_loss, t1, direction)
    rr2: Optional[float] = calc_rr(entry_mid, stop_loss, t2, direction)

    if rr1 is None or rr1 < 1.0:
        return StrategySetup(
            module="INTRADAY",
            symbol=symbol,
            exchange=exchange,
            timeframe=timeframe,
            direction="NO_SETUP",
            has_setup=False,
            current_price=round(close, 2),
            indicators_used=["VWAP", "EMA 20", "EMA 50", "RSI 14", "MACD", "ADX 14", "ATR 14", "Volume", "Prev H/L & ORB"],
            reasons=["Filtered out because risk/reward to Target 1 is below 1.0."],
            warnings=base_warnings,
        )

    return StrategySetup(
        module="INTRADAY",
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
        expected_holding="Same trading session (intraday)",
        indicators_used=["VWAP", "EMA 20", "EMA 50", "RSI 14", "MACD", "ADX 14", "ATR 14", "Volume", "Prev H/L & ORB"],
        reasons=reasons,
        invalidations=invalidations,
        warnings=base_warnings,
        extra={"orb_high": round(orb_high, 2), "orb_low": round(orb_low, 2)},
    )
