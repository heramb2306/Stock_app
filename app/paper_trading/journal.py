"""Simulated paper-trading position tracker and daily trade journal."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional


@dataclass
class PaperTrade:
    trade_id: str
    symbol: str
    exchange: str
    side: str              # "LONG" or "SHORT"
    quantity: int
    entry_price: float
    stop_loss: Optional[float] = None
    target_1: Optional[float] = None
    notes: str = ""
    status: str = "OPEN"   # "OPEN" or "CLOSED"
    exit_price: Optional[float] = None
    realized_pnl: float = 0.0
    opened_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    closed_at: Optional[str] = None


class PaperTradingJournal:
    """In-memory / session paper-trading ledger (persisted via DB in later phases)."""

    def __init__(self, starting_capital: float = 100000.0) -> None:
        self.starting_capital = starting_capital
        self.trades: Dict[str, PaperTrade] = {}
        self._counter = 0

    def open_trade(
        self,
        symbol: str,
        exchange: str,
        side: str,
        quantity: int,
        entry_price: float,
        stop_loss: Optional[float] = None,
        target_1: Optional[float] = None,
        notes: str = "",
    ) -> PaperTrade:
        self._counter += 1
        tid = f"PAPER-{self._counter:04d}"
        trade = PaperTrade(
            trade_id=tid,
            symbol=symbol.upper(),
            exchange=exchange.upper(),
            side=side.upper(),
            quantity=quantity,
            entry_price=entry_price,
            stop_loss=stop_loss,
            target_1=target_1,
            notes=notes,
        )
        self.trades[tid] = trade
        return trade

    def close_trade(self, trade_id: str, exit_price: float) -> PaperTrade:
        if trade_id not in self.trades:
            raise KeyError(f"Paper trade '{trade_id}' not found.")
        t = self.trades[trade_id]
        if t.status == "CLOSED":
            return t
        if t.side == "LONG":
            pnl = (exit_price - t.entry_price) * t.quantity
        else:
            pnl = (t.entry_price - exit_price) * t.quantity
        t.exit_price = exit_price
        t.realized_pnl = round(pnl, 2)
        t.status = "CLOSED"
        t.closed_at = datetime.now(timezone.utc).isoformat()
        return t

    def open_positions(self) -> List[PaperTrade]:
        return [t for t in self.trades.values() if t.status == "OPEN"]

    def summary(self) -> Dict[str, float | int]:
        realized = round(sum(t.realized_pnl for t in self.trades.values() if t.status == "CLOSED"), 2)
        return {
            "starting_capital": self.starting_capital,
            "realized_pnl": realized,
            "current_equity": round(self.starting_capital + realized, 2),
            "open_trades": len(self.open_positions()),
            "total_trades": len(self.trades),
        }
