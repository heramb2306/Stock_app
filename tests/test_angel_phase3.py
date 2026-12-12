"""Phase 3 verification script for Angel One SmartAPI authentication, candles, and live feed."""

import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.brokers.angel_one import AngelOneAdapter


def main() -> None:
    load_dotenv(ROOT_DIR / ".env")

    adapter = AngelOneAdapter(
        api_key=os.getenv("ANGEL_API_KEY", ""),
        client_code=os.getenv("ANGEL_CLIENT_CODE", ""),
        pin=os.getenv("ANGEL_PIN", ""),
        totp_secret=os.getenv("ANGEL_TOTP_SECRET", ""),
    )

    print("1. Authenticating with Angel One SmartAPI...")
    adapter.connect()
    print("   Auth succeeded! Session active.")

    to_dt = datetime.now()
    from_dt = to_dt - timedelta(days=5)
    from_str = from_dt.strftime("%Y-%m-%d 09:15")
    to_str = to_dt.strftime("%Y-%m-%d 15:30")

    print("2. Fetching historical 15-minute candles (NSE token 3045)...")
    df = adapter.get_historical_candles(
        exchange="NSE",
        symbol_token="3045",
        interval="FIFTEEN_MINUTE",
        from_date=from_str,
        to_date=to_str,
    )
    print(f"   Received {len(df)} rows.")
    if not df.empty:
        print(df.tail(5))

    run_ws = os.getenv("TEST_LIVE_WS", "false").lower() in {"1", "true", "yes"}
    if run_ws:
        ticks_received = []

        def _handle_tick(tick: dict) -> None:
            ticks_received.append(tick)
            if len(ticks_received) <= 3:
                print("   Tick:", tick)

        print("3. Starting 5-second WebSocketV2 test...")
        adapter.start_live_feed(
            tokens=[{"exchangeType": 1, "tokens": ["3045"]}],
            on_tick=_handle_tick,
            mode=1,
        )
        time.sleep(5)
        adapter.stop_live_feed()
        print(f"   Captured {len(ticks_received)} WebSocket messages.")
    else:
        print("3. Skipping live WebSocket test (set TEST_LIVE_WS=true in .env during market hours to test live ticks).")

    adapter.disconnect()
    print("Phase 3 test completed cleanly.")


if __name__ == "__main__":
    main()
