"""Common data structures and math helpers for strategy analysis modules."""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class StrategySetup:
    module: str                        # "SCALPING", "INTRADAY", "SWING", "LONG_TERM"
    symbol: str
    exchange: str
    timeframe: str
    direction: str                     # "BULLISH", "BEARISH", "ACCUMULATION_WATCH", "NO_SETUP"
    has_setup: bool
    current_price: Optional[float]
    entry_low: Optional[float] = None
    entry_high: Optional[float] = None
    stop_loss: Optional[float] = None
    target_1: Optional[float] = None
    target_2: Optional[float] = None
    risk_per_share: Optional[float] = None
    reward_t1_per_share: Optional[float] = None
    risk_reward_t1: Optional[float] = None
    risk_reward_t2: Optional[float] = None
    expected_holding: Optional[str] = None
    indicators_used: List[str] = field(default_factory=list)
    reasons: List[str] = field(default_factory=list)
    invalidations: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    extra: Dict[str, Any] = field(default_factory=dict)


def calc_rr(entry: float, stop: float, target: Optional[float], direction: str) -> Optional[float]:
    if target is None:
        return None
    if direction == "BULLISH":
        risk = entry - stop
        reward = target - entry
    elif direction == "BEARISH":
        risk = stop - entry
        reward = entry - target
    else:
        return None
    if risk <= 0 or reward <= 0:
        return None
    return round(reward / risk, 2)
