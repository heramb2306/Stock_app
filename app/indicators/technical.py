"""Technical indicators computation (VWAP, EMA, SMA, RSI, MACD, ADX, ATR, Bollinger, Supertrend, S/R)."""

from typing import Dict, Optional
import numpy as np
import pandas as pd
from ta.momentum import RSIIndicator
from ta.trend import ADXIndicator, EMAIndicator, MACD, SMAIndicator
from ta.volatility import AverageTrueRange, BollingerBands


def compute_vwap(df: pd.DataFrame) -> pd.Series:
    """Compute cumulative/intraday VWAP using typical price (H+L+C)/3 and volume."""
    typical_price = (df["high"] + df["low"] + df["close"]) / 3.0
    vol = df["volume"].astype(float)
    cum_vol = vol.cumsum()
    cum_pv = (typical_price * vol).cumsum()
    vwap = np.where(cum_vol > 0, cum_pv / cum_vol, df["close"])
    return pd.Series(vwap, index=df.index, name="vwap")


def compute_supertrend(df: pd.DataFrame, period: int = 10, multiplier: float = 3.0) -> pd.DataFrame:
    """Compute Supertrend line and direction (+1 bullish, -1 bearish)."""
    atr = AverageTrueRange(high=df["high"], low=df["low"], close=df["close"], window=period).average_true_range()
    hl2 = (df["high"] + df["low"]) / 2.0
    upper_basic = hl2 + multiplier * atr
    lower_basic = hl2 - multiplier * atr

    n = len(df)
    final_upper = np.full(n, np.nan)
    final_lower = np.full(n, np.nan)
    supertrend = np.full(n, np.nan)
    direction = np.full(n, 1, dtype=int)

    close_vals = df["close"].to_numpy(dtype=float)
    ub_vals = upper_basic.to_numpy(dtype=float)
    lb_vals = lower_basic.to_numpy(dtype=float)

    for i in range(n):
        if np.isnan(ub_vals[i]) or np.isnan(lb_vals[i]):
            continue
        if i == 0 or np.isnan(final_upper[i - 1]):
            final_upper[i] = ub_vals[i]
            final_lower[i] = lb_vals[i]
            direction[i] = 1 if close_vals[i] >= final_upper[i] else -1
            supertrend[i] = final_lower[i] if direction[i] == 1 else final_upper[i]
            continue

        final_upper[i] = (
            ub_vals[i]
            if (ub_vals[i] < final_upper[i - 1] or close_vals[i - 1] > final_upper[i - 1])
            else final_upper[i - 1]
        )
        final_lower[i] = (
            lb_vals[i]
            if (lb_vals[i] > final_lower[i - 1] or close_vals[i - 1] < final_lower[i - 1])
            else final_lower[i - 1]
        )

        prev_dir = direction[i - 1]
        if prev_dir == 1:
            direction[i] = -1 if close_vals[i] < final_lower[i] else 1
        else:
            direction[i] = 1 if close_vals[i] > final_upper[i] else -1

        supertrend[i] = final_lower[i] if direction[i] == 1 else final_upper[i]

    return pd.DataFrame(
        {"supertrend": supertrend, "supertrend_dir": direction},
        index=df.index,
    )


def add_all_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Attach standard technical indicators to an OHLCV DataFrame without inventing missing values."""
    required_cols = {"open", "high", "low", "close", "volume"}
    missing = required_cols - set(df.columns)
    if missing:
        raise ValueError(f"DataFrame missing required OHLCV columns: {sorted(missing)}")

    out = df.copy()
    if out.empty:
        return out

    close = out["close"].astype(float)
    high = out["high"].astype(float)
    low = out["low"].astype(float)
    volume = out["volume"].astype(float)

    out["vwap"] = compute_vwap(out)

    for period in (9, 20, 21, 50, 200):
        if len(out) >= period:
            out[f"ema_{period}"] = EMAIndicator(close=close, window=period).ema_indicator()
        else:
            out[f"ema_{period}"] = np.nan

    for period in (20, 50):
        if len(out) >= period:
            out[f"sma_{period}"] = SMAIndicator(close=close, window=period).sma_indicator()
        else:
            out[f"sma_{period}"] = np.nan

    if len(out) >= 15:
        out["rsi_14"] = RSIIndicator(close=close, window=14).rsi()
    else:
        out["rsi_14"] = np.nan

    if len(out) >= 26:
        macd = MACD(close=close)
        out["macd"] = macd.macd()
        out["macd_signal"] = macd.macd_signal()
        out["macd_hist"] = macd.macd_diff()
    else:
        out["macd"] = np.nan
        out["macd_signal"] = np.nan
        out["macd_hist"] = np.nan

    if len(out) >= 28:
        adx = ADXIndicator(high=high, low=low, close=close, window=14)
        out["adx_14"] = adx.adx()
    else:
        out["adx_14"] = np.nan

    if len(out) >= 15:
        out["atr_14"] = AverageTrueRange(high=high, low=low, close=close, window=14).average_true_range()
    else:
        out["atr_14"] = np.nan

    if len(out) >= 20:
        bb = BollingerBands(close=close, window=20, window_dev=2.0)
        out["bb_upper"] = bb.bollinger_hband()
        out["bb_mid"] = bb.bollinger_mavg()
        out["bb_lower"] = bb.bollinger_lband()
    else:
        out["bb_upper"] = np.nan
        out["bb_mid"] = np.nan
        out["bb_lower"] = np.nan

    st = compute_supertrend(out, period=10, multiplier=3.0)
    out["supertrend"] = st["supertrend"]
    out["supertrend_dir"] = st["supertrend_dir"]

    out["vol_sma_20"] = volume.rolling(window=20, min_periods=1).mean()
    out["rel_volume"] = np.where(out["vol_sma_20"] > 0, volume / out["vol_sma_20"], np.nan)

    lookback = min(20, max(1, len(out) - 1))
    out["recent_high_20"] = high.shift(1).rolling(window=lookback, min_periods=1).max()
    out["recent_low_20"] = low.shift(1).rolling(window=lookback, min_periods=1).min()

    return out


def summarize_latest_indicators(df_with_indicators: pd.DataFrame) -> Dict[str, float | int | str | None]:
    """Extract latest non-fabricated indicator values cleanly."""
    if df_with_indicators.empty:
        return {}
    row = df_with_indicators.iloc[-1]

    def _val(col: str) -> Optional[float]:
        if col not in row or pd.isna(row[col]):
            return None
        return round(float(row[col]), 4)

    return {
        "timestamp": str(row.get("timestamp", "")),
        "close": _val("close"),
        "vwap": _val("vwap"),
        "ema_9": _val("ema_9"),
        "ema_20": _val("ema_20"),
        "ema_21": _val("ema_21"),
        "ema_50": _val("ema_50"),
        "ema_200": _val("ema_200"),
        "sma_20": _val("sma_20"),
        "sma_50": _val("sma_50"),
        "rsi_14": _val("rsi_14"),
        "macd": _val("macd"),
        "macd_signal": _val("macd_signal"),
        "macd_hist": _val("macd_hist"),
        "adx_14": _val("adx_14"),
        "atr_14": _val("atr_14"),
        "bb_upper": _val("bb_upper"),
        "bb_mid": _val("bb_mid"),
        "bb_lower": _val("bb_lower"),
        "supertrend": _val("supertrend"),
        "supertrend_dir": int(row["supertrend_dir"]) if "supertrend_dir" in row and pd.notna(row["supertrend_dir"]) else None,
        "rel_volume": _val("rel_volume"),
        "recent_high_20": _val("recent_high_20"),
        "recent_low_20": _val("recent_low_20"),
    }
