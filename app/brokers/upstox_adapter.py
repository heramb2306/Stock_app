"""Optional Upstox broker adapter stub implementing BaseBrokerAdapter."""

from typing import Any, Callable, List
import pandas as pd

from app.brokers.base import BaseBrokerAdapter


class UpstoxAdapter(BaseBrokerAdapter):
    """Optional Upstox API adapter (read/market-data interface; order placement disabled)."""

    broker_name = "upstox"

    def __init__(self, api_key: str = "", access_token: str = "") -> None:
        self.api_key = api_key.strip()
        self.access_token = access_token.strip()
        self.connected = False

    def connect(self) -> bool:
        if not self.access_token:
            raise ValueError("UPSTOX_ACCESS_TOKEN is not configured in server environment.")
        self.connected = True
        return True

    def disconnect(self) -> None:
        self.connected = False

    def get_historical_candles(
        self,
        exchange: str,
        symbol_token: str,
        interval: str,
        from_date: str,
        to_date: str,
    ) -> pd.DataFrame:
        raise NotImplementedError("Configure Upstox v2 historical candle client when using Upstox as primary feed.")

    def start_live_feed(
        self,
        tokens: List[dict[str, Any]],
        on_tick: Callable[[dict[str, Any]], None],
        mode: int = 1,
    ) -> None:
        raise NotImplementedError("Configure Upstox Market Data Feeder WebSocket when using Upstox live ticks.")

    def stop_live_feed(self) -> None:
        self.connected = False
