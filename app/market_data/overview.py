"""Overall market dashboard & regime classification (Nifty 50, Nifty Bank, Sensex, India VIX, breadth, sectors)."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional


@dataclass
class IndexQuote:
    name: str
    symbol: str
    exchange: str
    last_price: Optional[float]
    change_pct: Optional[float]
    timestamp: Optional[str]


@dataclass
class MarketConditionSnapshot:
    regime: str  # "BULLISH", "BEARISH", "SIDEWAYS", "HIGH_VOLATILITY", "LOW_VOLATILITY", "UNAVAILABLE"
    summary: str
    indices: List[IndexQuote] = field(default_factory=list)
    advances: Optional[int] = None
    declines: Optional[int] = None
    strong_sectors: List[str] = field(default_factory=list)
    weak_sectors: List[str] = field(default_factory=list)
    last_updated: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    data_source: str = "Broker / Reference Snapshot"


def classify_market_condition(
    nifty_change_pct: Optional[float],
    banknifty_change_pct: Optional[float],
    sensex_change_pct: Optional[float],
    india_vix: Optional[float],
    advances: Optional[int] = None,
    declines: Optional[int] = None,
    sector_returns: Optional[Dict[str, float]] = None,
    data_source: str = "Angel One SmartAPI",
    last_updated: Optional[str] = None,
) -> MarketConditionSnapshot:
    """Classify overall Indian market regime from verified index, VIX, and breadth inputs."""
    ts = last_updated or datetime.now(timezone.utc).isoformat()
    indices = [
        IndexQuote("Nifty 50", "NIFTY", "NSE", None, nifty_change_pct, ts),
        IndexQuote("Nifty Bank", "BANKNIFTY", "NSE", None, banknifty_change_pct, ts),
        IndexQuote("Sensex", "SENSEX", "BSE", None, sensex_change_pct, ts),
        IndexQuote("India VIX", "INDIAVIX", "NSE", india_vix, None, ts),
    ]

    valid_changes = [x for x in (nifty_change_pct, banknifty_change_pct, sensex_change_pct) if x is not None]
    if not valid_changes:
        return MarketConditionSnapshot(
            regime="UNAVAILABLE",
            summary="Index market data unavailable or stale; recommendations will pause until live/recent data loads.",
            indices=indices,
            advances=advances,
            declines=declines,
            last_updated=ts,
            data_source=data_source,
        )

    avg_chg = sum(valid_changes) / len(valid_changes)
    breadth_ratio = None
    if advances is not None and declines is not None and (advances + declines) > 0:
        breadth_ratio = advances / (advances + declines)

    if india_vix is not None and india_vix >= 20.0:
        regime = "HIGH_VOLATILITY"
        summary = f"Elevated India VIX ({india_vix:.2f}) indicates heightened intraday swing and gap risk."
    elif avg_chg >= 0.45 and (breadth_ratio is None or breadth_ratio >= 0.55):
        regime = "BULLISH"
        summary = "Broad indices and market breadth lean positive; trend-following long setups favored."
    elif avg_chg <= -0.45 and (breadth_ratio is None or breadth_ratio <= 0.45):
        regime = "BEARISH"
        summary = "Broad indices and market breadth lean weak; defensive sizing and bearish setups favored."
    elif india_vix is not None and india_vix <= 12.0 and abs(avg_chg) < 0.35:
        regime = "LOW_VOLATILITY"
        summary = f"Low India VIX ({india_vix:.2f}) with tight index range; breakout confirmation is critical."
    else:
        regime = "SIDEWAYS"
        summary = "Indices are mixed or range-bound; prioritize clean support/resistance and strict risk/reward."

    strong_sectors: List[str] = []
    weak_sectors: List[str] = []
    if sector_returns:
        ordered = sorted(sector_returns.items(), key=lambda kv: kv[1], reverse=True)
        strong_sectors = [f"{k} ({v:+.2f}%)" for k, v in ordered if v > 0][:3]
        weak_sectors = [f"{k} ({v:+.2f}%)" for k, v in reversed(ordered) if v < 0][:3]

    return MarketConditionSnapshot(
        regime=regime,
        summary=summary,
        indices=indices,
        advances=advances,
        declines=declines,
        strong_sectors=strong_sectors,
        weak_sectors=weak_sectors,
        last_updated=ts,
        data_source=data_source,
    )
