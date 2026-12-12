"""Abstract base class for broker integrations."""

from abc import ABC, abstractmethod
from typing import Any, Callable, List
import pandas as pd


class BaseBrokerAdapter(ABC):
    """Standard interface implemented by Angel One and optional future brokers."""

    broker_name: str = "base"

    @abstractmethod
    def connect(self) -> bool:
        """Authenticate and establish an active session."""

    @abstractmethod
    def disconnect(self) -> None:
        """Close active sessions or WebSocket streams cleanly."""

    @abstractmethod
    def get_historical_candles(
        self,
        exchange: str,
        symbol_token: str,
        interval: str,
        from_date: str,
        to_date: str,
    ) -> pd.DataFrame:
        """Fetch historical OHLCV candles as a clean Pandas DataFrame."""

    @abstractmethod
    def start_live_feed(
        self,
        tokens: List[dict[str, Any]],
        on_tick: Callable[[dict[str, Any]], None],
        mode: int = 1,
    ) -> None:
        """Subscribe to live market ticks via WebSocket."""

    @abstractmethod
    def stop_live_feed(self) -> None:
        """Stop live WebSocket stream."""
