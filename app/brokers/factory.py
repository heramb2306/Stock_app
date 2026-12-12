"""Broker adapter factory selecting Angel One (primary) or optional Upstox / Zerodha adapters."""

import os
from app.brokers.angel_one import AngelOneAdapter
from app.brokers.base import BaseBrokerAdapter
from app.brokers.upstox_adapter import UpstoxAdapter
from app.brokers.zerodha_adapter import ZerodhaAdapter


def create_broker_adapter(broker_key: str | None = None) -> BaseBrokerAdapter:
    selected = (broker_key or os.getenv("ACTIVE_BROKER", "angel_one")).strip().lower()
    if selected == "upstox":
        return UpstoxAdapter(
            api_key=os.getenv("UPSTOX_API_KEY", ""),
            access_token=os.getenv("UPSTOX_ACCESS_TOKEN", ""),
        )
    if selected == "zerodha":
        return ZerodhaAdapter(
            api_key=os.getenv("ZERODHA_API_KEY", ""),
            access_token=os.getenv("ZERODHA_ACCESS_TOKEN", ""),
        )
    return AngelOneAdapter(
        api_key=os.getenv("ANGEL_API_KEY", ""),
        client_code=os.getenv("ANGEL_CLIENT_CODE", ""),
        pin=os.getenv("ANGEL_PIN", ""),
        totp_secret=os.getenv("ANGEL_TOTP_SECRET", ""),
    )
