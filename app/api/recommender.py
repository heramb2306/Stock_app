"""Transparent 0-100 internal recommendation engine with strict data-freshness and setup rules."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.strategies.base import StrategySetup

NO_SETUP_MESSAGE = "No suitable setup currently available."


@dataclass
class RecommendationCard:
    has_recommendation: bool
    message: str
    symbol: Optional[str] = None
    exchange: Optional[str] = None
    data_source: Optional[str] = None
    data_timestamp: Optional[str] = None
    is_stale: bool = False
    timeframe: Optional[str] = None
    module: Optional[str] = None
    direction: Optional[str] = None
    internal_score: Optional[int] = None
    score_disclaimer: str = "Internal model score (0-100) for research ranking; NOT a probability of profit."
    confidence_level: Optional[str] = None
    confidence_explanation: Optional[str] = None
    entry_zone: Optional[str] = None
    stop_loss: Optional[float] = None
    target_1: Optional[float] = None
    target_2: Optional[float] = None
    risk_reward: Optional[str] = None
    why_selected: List[str] = field(default_factory=list)
    supporting_indicators: List[str] = field(default_factory=list)
    invalidations: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    score_breakdown: Dict[str, float] = field(default_factory=dict)


def build_recommendation_card(
    setup: StrategySetup,
    data_source: str,
    data_timestamp: Optional[str],
    is_stale: bool = False,
    market_regime: str = "SIDEWAYS",
    rel_volume: Optional[float] = None,
    adx: Optional[float] = None,
    liquidity_ok: bool = True,
    fundamental_score_0_15: Optional[float] = None,
) -> RecommendationCard:
    """
    Convert a StrategySetup into a 12-point RecommendationCard.
    Refuses to emit a recommendation if data is stale/missing or setup is absent.
    """
    ts_str = data_timestamp or datetime.now(timezone.utc).isoformat()

    if is_stale or not data_timestamp:
        return RecommendationCard(
            has_recommendation=False,
            message=f"{NO_SETUP_MESSAGE} (Market data is stale, incomplete, or missing timestamp.)",
            symbol=setup.symbol,
            exchange=setup.exchange,
            data_source=data_source,
            data_timestamp=data_timestamp,
            is_stale=True,
            timeframe=setup.timeframe,
            module=setup.module,
            warnings=["No recommendation generated when market data is stale or incomplete."],
        )

    if not setup.has_setup or setup.current_price is None:
        return RecommendationCard(
            has_recommendation=False,
            message=NO_SETUP_MESSAGE,
            symbol=setup.symbol,
            exchange=setup.exchange,
            data_source=data_source,
            data_timestamp=ts_str,
            is_stale=False,
            timeframe=setup.timeframe,
            module=setup.module,
            why_selected=setup.reasons,
            supporting_indicators=setup.indicators_used,
            warnings=setup.warnings,
        )

    # 0-100 internal score breakdown (research ranking only)
    trend_pts = 15.0 if (adx is not None and adx >= 20) else 8.0
    mom_pts = min(15.0, 7.0 + len(setup.reasons) * 1.5)
    vol_pts = 15.0 if (rel_volume is not None and rel_volume >= 1.2) else (10.0 if rel_volume is not None else 6.0)
    volatility_pts = 10.0 if setup.risk_per_share is not None else 5.0
    liquidity_pts = 15.0 if liquidity_ok else 0.0

    regime_upper = market_regime.upper()
    if (setup.direction == "BULLISH" and "BULL" in regime_upper) or (
        setup.direction == "BEARISH" and "BEAR" in regime_upper
    ):
        mkt_pts = 10.0
    elif "HIGH_VOL" in regime_upper:
        mkt_pts = 4.0
    else:
        mkt_pts = 7.0

    rr1 = setup.risk_reward_t1 or 0.0
    if setup.module == "LONG_TERM":
        rr_pts = 10.0
        fund_pts = fundamental_score_0_15 if fundamental_score_0_15 is not None else 8.0
    else:
        rr_pts = 15.0 if rr1 >= 2.0 else (11.0 if rr1 >= 1.5 else (7.0 if rr1 >= 1.0 else 0.0))
        fund_pts = fundamental_score_0_15 if fundamental_score_0_15 is not None else 0.0

    raw_total = trend_pts + mom_pts + vol_pts + volatility_pts + liquidity_pts + mkt_pts + rr_pts + fund_pts
    score = int(max(0, min(100, round(raw_total))))

    if score >= 75:
        conf_level = "HIGH_MODEL_ALIGNMENT"
        conf_exp = "Multiple technical/structural criteria and risk-reward rules align cleanly; still subject to market risk."
    elif score >= 55:
        conf_level = "MODERATE_MODEL_ALIGNMENT"
        conf_exp = "Core setup criteria are met, though volume, trend strength, or market regime is mixed."
    else:
        conf_level = "LOW_MODEL_ALIGNMENT"
        conf_exp = "Minimal setup threshold met; treat with extra caution and strict risk sizing."

    entry_zone = (
        f"{setup.entry_low:.2f} - {setup.entry_high:.2f}"
        if (setup.entry_low is not None and setup.entry_high is not None)
        else f"{setup.current_price:.2f}"
    )
    rr_str = (
        f"T1: 1:{setup.risk_reward_t1}" + (f" | T2: 1:{setup.risk_reward_t2}" if setup.risk_reward_t2 else "")
        if setup.risk_reward_t1 is not None
        else "N/A (Long-term research)"
    )

    return RecommendationCard(
        has_recommendation=True,
        message="Setup identified for research review.",
        symbol=setup.symbol,
        exchange=setup.exchange,
        data_source=data_source,
        data_timestamp=ts_str,
        is_stale=False,
        timeframe=setup.timeframe,
        module=setup.module,
        direction=setup.direction,
        internal_score=score,
        confidence_level=conf_level,
        confidence_explanation=conf_exp,
        entry_zone=entry_zone,
        stop_loss=setup.stop_loss,
        target_1=setup.target_1,
        target_2=setup.target_2,
        risk_reward=rr_str,
        why_selected=setup.reasons,
        supporting_indicators=setup.indicators_used,
        invalidations=setup.invalidations,
        warnings=setup.warnings,
        score_breakdown={
            "trend": trend_pts,
            "momentum": mom_pts,
            "volume": vol_pts,
            "volatility": volatility_pts,
            "liquidity": liquidity_pts,
            "market_condition": mkt_pts,
            "risk_reward": rr_pts,
            "fundamental": fund_pts,
        },
    )
