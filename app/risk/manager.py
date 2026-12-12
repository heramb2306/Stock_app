"""Position sizing, daily loss limits, concurrency caps, and live-order safety guard."""

from dataclasses import dataclass
from typing import List


@dataclass
class RiskConfig:
    capital: float = 100000.0
    max_risk_per_trade_pct: float = 1.0
    max_daily_loss_pct: float = 3.0
    max_concurrent_positions: int = 5
    live_order_execution_enabled: bool = False  # Always False initially


@dataclass
class PositionSizeResult:
    allowed: bool
    quantity: int
    risk_budget_inr: float
    actual_risk_inr: float
    position_value_inr: float
    reasons: List[str]


class RiskManager:
    """Enforces personal risk rules without placing real orders automatically."""

    def __init__(self, config: RiskConfig | None = None) -> None:
        self.config = config or RiskConfig()

    def calculate_position_size(
        self,
        entry_price: float,
        stop_loss: float,
        current_realized_loss_today: float = 0.0,
        open_positions_count: int = 0,
    ) -> PositionSizeResult:
        reasons: List[str] = []
        max_risk_inr = round(self.config.capital * (self.config.max_risk_per_trade_pct / 100.0), 2)
        max_daily_loss_inr = round(self.config.capital * (self.config.max_daily_loss_pct / 100.0), 2)

        if current_realized_loss_today >= max_daily_loss_inr:
            return PositionSizeResult(
                allowed=False,
                quantity=0,
                risk_budget_inr=max_risk_inr,
                actual_risk_inr=0.0,
                position_value_inr=0.0,
                reasons=[f"Daily loss limit reached ({current_realized_loss_today:.2f} >= {max_daily_loss_inr:.2f})."],
            )

        if open_positions_count >= self.config.max_concurrent_positions:
            return PositionSizeResult(
                allowed=False,
                quantity=0,
                risk_budget_inr=max_risk_inr,
                actual_risk_inr=0.0,
                position_value_inr=0.0,
                reasons=[f"Max concurrent positions reached ({open_positions_count}/{self.config.max_concurrent_positions})."],
            )

        per_share_risk = abs(entry_price - stop_loss)
        if entry_price <= 0 or per_share_risk <= 0:
            return PositionSizeResult(
                allowed=False,
                quantity=0,
                risk_budget_inr=max_risk_inr,
                actual_risk_inr=0.0,
                position_value_inr=0.0,
                reasons=["Invalid entry price or zero stop-loss distance."],
            )

        remaining_daily_budget = max(0.0, max_daily_loss_inr - current_realized_loss_today)
        effective_risk_budget = min(max_risk_inr, remaining_daily_budget)
        qty = int(effective_risk_budget // per_share_risk)

        if qty <= 0:
            return PositionSizeResult(
                allowed=False,
                quantity=0,
                risk_budget_inr=effective_risk_budget,
                actual_risk_inr=0.0,
                position_value_inr=0.0,
                reasons=["Calculated position size is 0 shares for configured risk budget."],
            )

        actual_risk = round(qty * per_share_risk, 2)
        pos_val = round(qty * entry_price, 2)
        reasons.append(f"Sized for {self.config.max_risk_per_trade_pct}% max risk ({effective_risk_budget:.2f} INR budget).")
        if not self.config.live_order_execution_enabled:
            reasons.append("Live order execution is disabled (analysis / paper-trading mode).")

        return PositionSizeResult(
            allowed=True,
            quantity=qty,
            risk_budget_inr=effective_risk_budget,
            actual_risk_inr=actual_risk,
            position_value_inr=pos_val,
            reasons=reasons,
        )
