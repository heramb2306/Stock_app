"""Configurable NSE/BSE stock scanner with liquidity, volatility, and data-quality filters."""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
import pandas as pd

from app.indicators.technical import add_all_indicators, summarize_latest_indicators
from app.market_data.instruments import InstrumentRecord


@dataclass
class ScanFilterConfig:
    min_candles: int = 30
    min_price: float = 10.0
    max_price: Optional[float] = None
    min_volume: int = 10000
    min_traded_value: float = 1_000_000.0  # INR (close * volume on latest bar)
    min_avg_daily_volume: float = 50000.0
    min_rel_volume: float = 0.0
    min_adx: float = 0.0
    max_atr_pct: Optional[float] = None
    include_etfs: bool = True


@dataclass
class ScanCandidate:
    symbol: str
    trading_symbol: str
    token: str
    exchange: str
    instrument_type: str
    is_dual_listed: bool
    other_exchange: Optional[str]
    status: str
    eligible: bool
    flags: List[str] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)


class StockScanner:
    """Scans instruments and OHLCV data without inventing missing numbers."""

    def __init__(self, config: Optional[ScanFilterConfig] = None) -> None:
        self.config = config or ScanFilterConfig()

    def evaluate_instrument(
        self,
        instrument: InstrumentRecord,
        ohlcv_df: pd.DataFrame,
        extra_metadata: Optional[Dict[str, Any]] = None,
    ) -> ScanCandidate:
        meta = extra_metadata or {}
        flags: List[str] = []

        if instrument.status != "ACTIVE":
            flags.append(f"Instrument status is {instrument.status}: {instrument.status_reason or 'restricted'}")

        if not self.config.include_etfs and instrument.instrument_type == "ETF":
            flags.append("ETFs excluded by scanner configuration")

        if ohlcv_df is None or ohlcv_df.empty or len(ohlcv_df) < self.config.min_candles:
            count = 0 if ohlcv_df is None else len(ohlcv_df)
            flags.append(f"Insufficient historical candles ({count}/{self.config.min_candles} required)")
            return ScanCandidate(
                symbol=instrument.symbol,
                trading_symbol=instrument.trading_symbol,
                token=instrument.token,
                exchange=instrument.exchange,
                instrument_type=instrument.instrument_type,
                is_dual_listed=instrument.is_dual_listed,
                other_exchange=instrument.other_exchange,
                status=instrument.status,
                eligible=False,
                flags=flags,
                metrics={},
            )

        enriched = add_all_indicators(ohlcv_df)
        summary = summarize_latest_indicators(enriched)
        latest = enriched.iloc[-1]

        close_price = float(latest["close"]) if pd.notna(latest["close"]) else None
        volume = int(latest["volume"]) if pd.notna(latest["volume"]) else 0

        if close_price is None or close_price <= 0:
            flags.append("Missing or invalid latest close price")
            return ScanCandidate(
                symbol=instrument.symbol,
                trading_symbol=instrument.trading_symbol,
                token=instrument.token,
                exchange=instrument.exchange,
                instrument_type=instrument.instrument_type,
                is_dual_listed=instrument.is_dual_listed,
                other_exchange=instrument.other_exchange,
                status=instrument.status,
                eligible=False,
                flags=flags,
                metrics=summary,
            )

        traded_value = close_price * float(volume)
        avg_vol = float(enriched["volume"].tail(20).mean()) if len(enriched) >= 1 else 0.0
        atr_val = float(latest["atr_14"]) if "atr_14" in latest and pd.notna(latest["atr_14"]) else None
        atr_pct = (atr_val / close_price * 100.0) if (atr_val is not None and close_price > 0) else None
        rel_vol = float(latest["rel_volume"]) if "rel_volume" in latest and pd.notna(latest["rel_volume"]) else None
        adx_val = float(latest["adx_14"]) if "adx_14" in latest and pd.notna(latest["adx_14"]) else None

        if close_price < self.config.min_price:
            flags.append(f"Price {close_price:.2f} below min_price {self.config.min_price:.2f}")
        if self.config.max_price is not None and close_price > self.config.max_price:
            flags.append(f"Price {close_price:.2f} above max_price {self.config.max_price:.2f}")
        if volume < self.config.min_volume:
            flags.append(f"Illiquid/low volume ({volume} < {self.config.min_volume})")
        if traded_value < self.config.min_traded_value:
            flags.append(f"Traded value {traded_value:.0f} below min {self.config.min_traded_value:.0f}")
        if avg_vol < self.config.min_avg_daily_volume:
            flags.append(f"Avg volume {avg_vol:.0f} below min {self.config.min_avg_daily_volume:.0f}")
        if self.config.min_rel_volume > 0 and (rel_vol is None or rel_vol < self.config.min_rel_volume):
            flags.append(f"Relative volume below {self.config.min_rel_volume}")
        if self.config.min_adx > 0 and (adx_val is None or adx_val < self.config.min_adx):
            flags.append(f"ADX trend strength below {self.config.min_adx}")
        if self.config.max_atr_pct is not None and atr_pct is not None and atr_pct > self.config.max_atr_pct:
            flags.append(f"ATR volatility {atr_pct:.2f}% above max {self.config.max_atr_pct:.2f}%")

        # Optional metadata checks when provided
        if meta.get("is_suspended"):
            flags.append("Marked suspended in exchange metadata")
        if meta.get("is_restricted"):
            flags.append("Marked restricted in exchange metadata")

        metrics = {
            **summary,
            "volume": volume,
            "traded_value": round(traded_value, 2),
            "avg_volume_20": round(avg_vol, 2),
            "atr_pct": round(atr_pct, 2) if atr_pct is not None else None,
            "market_cap": meta.get("market_cap"),  # Never fabricated; None when unavailable
            "bid_ask_spread": meta.get("bid_ask_spread"),  # Never fabricated; None when unavailable
        }

        return ScanCandidate(
            symbol=instrument.symbol,
            trading_symbol=instrument.trading_symbol,
            token=instrument.token,
            exchange=instrument.exchange,
            instrument_type=instrument.instrument_type,
            is_dual_listed=instrument.is_dual_listed,
            other_exchange=instrument.other_exchange,
            status=instrument.status,
            eligible=len(flags) == 0,
            flags=flags,
            metrics=metrics,
        )
