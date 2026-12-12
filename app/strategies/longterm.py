"""Long-term investment analysis module (Weekly/Monthly trend + verified fundamentals)."""

from typing import Any, Dict, List, Optional
import pandas as pd

from app.indicators.technical import add_all_indicators
from app.strategies.base import StrategySetup


FUNDAMENTAL_KEYS = [
    "sector",
    "revenue_growth_pct",
    "profit_growth_pct",
    "eps_growth_pct",
    "roe_pct",
    "roce_pct",
    "debt_to_equity",
    "operating_cash_flow",
    "free_cash_flow",
    "promoter_holding_pct",
    "promoter_pledge_pct",
    "pe_ratio",
    "pb_ratio",
    "sector_avg_pe",
    "earnings_consistent",
]


def analyze_long_term(
    symbol: str,
    exchange: str,
    df: pd.DataFrame,
    fundamentals: Optional[Dict[str, Any]] = None,
    timeframe: str = "1W",
) -> StrategySetup:
    """
    Evaluate long-term investing research context.
    Never recommends a stock solely because price is rising, and explicitly flags missing fundamentals.
    """
    f = fundamentals or {}
    verified_fields: Dict[str, Any] = {}
    missing_fields: List[str] = []

    for key in FUNDAMENTAL_KEYS:
        val = f.get(key)
        if val is not None and val != "":
            verified_fields[key] = val
        else:
            missing_fields.append(key)

    warnings = [
        "Long-term investing involves business, macro, regulatory, and valuation risk; past performance does not guarantee future returns.",
        "Price momentum alone is never treated as sufficient justification for long-term investment.",
    ]
    if missing_fields:
        warnings.append(
            f"Some fundamental fields are unavailable/unverified ({', '.join(missing_fields[:6])}"
            + ("..." if len(missing_fields) > 6 else "")
            + "); do not treat missing metrics as positive."
        )

    close_price: Optional[float] = None
    ema50_val: Optional[float] = None
    ema200_val: Optional[float] = None
    trend_notes: List[str] = []

    if df is not None and not df.empty:
        enriched = add_all_indicators(df)
        curr = enriched.iloc[-1]
        if pd.notna(curr["close"]):
            close_price = float(curr["close"])
        if "ema_50" in curr and pd.notna(curr["ema_50"]):
            ema50_val = float(curr["ema_50"])
        if "ema_200" in curr and pd.notna(curr["ema_200"]):
            ema200_val = float(curr["ema_200"])

        if close_price is not None and ema50_val is not None:
            if close_price > ema50_val:
                trend_notes.append(f"Price ({close_price:.2f}) above {timeframe} EMA 50 ({ema50_val:.2f})")
            else:
                trend_notes.append(f"Price ({close_price:.2f}) below {timeframe} EMA 50 ({ema50_val:.2f})")
        if close_price is not None and ema200_val is not None:
            if close_price > ema200_val:
                trend_notes.append(f"Price above {timeframe} EMA 200 ({ema200_val:.2f})")
            else:
                trend_notes.append(f"Price below {timeframe} EMA 200 ({ema200_val:.2f})")

    strengths: List[str] = []
    risks: List[str] = []

    roe = verified_fields.get("roe_pct")
    roce = verified_fields.get("roce_pct")
    de = verified_fields.get("debt_to_equity")
    rev_g = verified_fields.get("revenue_growth_pct")
    prof_g = verified_fields.get("profit_growth_pct")
    pledge = verified_fields.get("promoter_pledge_pct")
    pe = verified_fields.get("pe_ratio")
    sec_pe = verified_fields.get("sector_avg_pe")

    if roe is not None:
        (strengths if float(roe) >= 15 else risks).append(f"ROE: {roe}%")
    if roce is not None:
        (strengths if float(roce) >= 15 else risks).append(f"ROCE: {roce}%")
    if de is not None:
        (strengths if float(de) <= 1.0 else risks).append(f"Debt-to-Equity: {de}")
    if rev_g is not None:
        (strengths if float(rev_g) >= 10 else risks).append(f"Revenue Growth: {rev_g}%")
    if prof_g is not None:
        (strengths if float(prof_g) >= 10 else risks).append(f"Profit Growth: {prof_g}%")
    if pledge is not None and float(pledge) > 0:
        risks.append(f"Promoter pledging present: {pledge}%")
    if pe is not None and sec_pe is not None and float(pe) > float(sec_pe) * 1.5:
        risks.append(f"P/E ({pe}) is high relative to sector average P/E ({sec_pe})")

    # Require at least 3 verified fundamental metrics to form a structured long-term research thesis
    if len(verified_fields) < 3:
        return StrategySetup(
            module="LONG_TERM",
            symbol=symbol,
            exchange=exchange,
            timeframe=timeframe,
            direction="NO_SETUP",
            has_setup=False,
            current_price=round(close_price, 2) if close_price is not None else None,
            expected_holding="1 to 5+ years (research horizon)",
            indicators_used=[f"{timeframe} Price/EMA", "Fundamentals (ROE/ROCE/D/E/CashFlow/Valuation)"],
            reasons=[
                "Insufficient verified fundamental data to evaluate long-term business quality; "
                "price trend alone does not generate a long-term recommendation."
            ],
            invalidations=["Fundamental deterioration, rising debt/pledging, or earnings breakdown"],
            warnings=warnings,
            extra={
                "sector": verified_fields.get("sector", "Unavailable"),
                "verified_fundamentals": verified_fields,
                "missing_fundamentals": missing_fields,
                "fundamental_strengths": strengths,
                "fundamental_risks": risks,
                "trend_notes": trend_notes,
            },
        )

    acc_low = round(min(close_price, ema50_val), 2) if (close_price and ema50_val) else (round(close_price * 0.94, 2) if close_price else None)
    acc_high = round(max(close_price, ema50_val), 2) if (close_price and ema50_val) else (round(close_price, 2) if close_price else None)

    return StrategySetup(
        module="LONG_TERM",
        symbol=symbol,
        exchange=exchange,
        timeframe=timeframe,
        direction="ACCUMULATION_WATCH",
        has_setup=True,
        current_price=round(close_price, 2) if close_price is not None else None,
        entry_low=acc_low,
        entry_high=acc_high,
        expected_holding="1 to 5+ years (staggered accumulation research)",
        indicators_used=[f"{timeframe} Price/EMA", "Fundamentals (ROE/ROCE/D/E/CashFlow/Valuation)"],
        reasons=(strengths or ["Verified fundamental metrics available for review"]) + trend_notes,
        invalidations=[
            "Sustained deterioration in ROE/ROCE, cash flows, or earnings consistency",
            "Material increase in leverage or promoter pledge risk",
        ],
        warnings=warnings,
        extra={
            "sector": verified_fields.get("sector", "Unavailable"),
            "verified_fundamentals": verified_fields,
            "missing_fundamentals": missing_fields,
            "fundamental_strengths": strengths,
            "fundamental_risks": risks,
            "trend_notes": trend_notes,
        },
    )
