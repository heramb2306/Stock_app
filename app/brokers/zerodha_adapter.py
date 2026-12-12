"""Optional Zerodha Kite Connect adapter stub implementing BaseBrokerAdapter."""

from typing import Any, Callable, List
import pandas as pd

from app.brokers.base import BaseBrokerAdapter


class ZerodhaAdapter(BaseBrokerAdapter):
    """Optional Zerodha Kite Connect adapter (read/market-data interface; order placement disabled)."""

    broker_name = "zerodha"

    def __init__(self, api_key: str = "", access_token: str = "") -> None:
        self.api_key = api_key.strip()
        self.access_token = access_token.strip()
        self.connected = False

    def connect(self) -> bool:
        if not self.api_key or not self.access_token:
            raise ValueError("ZERODHA_API_KEY and ZERODHA_ACCESS_TOKEN must be set in server environment.")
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
        raise NotImplementedError("Configure Kite Connect historical API (paid add-on) when using Zerodha.")

    def start_live_feed(
        self,
        tokens: List[dict[str, Any]],
        on_tick: Callable[[dict[str, Any]], None],
        mode: int = 1,
    ) -> None:
        raise NotImplementedError("Configure KiteTicker WebSocket when using Zerodha live feed.")

    def stop_live_feed(self) -> None:
        self.connected = False
