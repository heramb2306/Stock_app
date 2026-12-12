"""Angel One SmartAPI adapter for authentication, historical candles, and WebSocketV2."""

import logging
import threading
import time
from typing import Any, Callable, List, Optional

import pandas as pd
import pyotp
from SmartApi import SmartConnect
from SmartApi.smartWebSocketV2 import SmartWebSocketV2

from app.brokers.base import BaseBrokerAdapter

logger = logging.getLogger(__name__)

VALID_INTERVALS = {
    "ONE_MINUTE",
    "THREE_MINUTE",
    "FIVE_MINUTE",
    "TEN_MINUTE",
    "FIFTEEN_MINUTE",
    "THIRTY_MINUTE",
    "ONE_HOUR",
    "ONE_DAY",
}


class AngelOneAdapter(BaseBrokerAdapter):
    """Primary adapter for Angel One SmartAPI (read/market-data focused)."""

    broker_name = "angel_one"

    def __init__(
        self,
        api_key: str,
        client_code: str,
        pin: str,
        totp_secret: str,
        max_retries: int = 3,
        request_delay_sec: float = 0.35,
    ) -> None:
        self.api_key = api_key.strip()
        self.client_code = client_code.strip()
        self.pin = pin.strip()
        self.totp_secret = totp_secret.strip().replace(" ", "")
        self.max_retries = max_retries
        self.request_delay_sec = request_delay_sec

        self.smart_api: Optional[SmartConnect] = None
        self.auth_token: Optional[str] = None
        self.feed_token: Optional[str] = None
        self.refresh_token: Optional[str] = None
        self.ws: Optional[SmartWebSocketV2] = None
        self._ws_thread: Optional[threading.Thread] = None
        self._last_request_ts: float = 0.0

    def _throttle(self) -> None:
        """Pace outgoing API calls to respect broker rate limits."""
        elapsed = time.monotonic() - self._last_request_ts
        if elapsed < self.request_delay_sec:
            time.sleep(self.request_delay_sec - elapsed)
        self._last_request_ts = time.monotonic()

    def _generate_totp(self) -> str:
        if not self.totp_secret:
            raise ValueError("ANGEL_TOTP_SECRET is missing in environment configuration.")
        return pyotp.TOTP(self.totp_secret).now()

    def connect(self) -> bool:
        """Authenticate using API key, client code, PIN, and TOTP."""
        if not all([self.api_key, self.client_code, self.pin, self.totp_secret]):
            raise ValueError(
                "Missing Angel One credentials. Check ANGEL_API_KEY, ANGEL_CLIENT_CODE, "
                "ANGEL_PIN, and ANGEL_TOTP_SECRET in .env."
            )

        self._throttle()
        totp_code = self._generate_totp()
        client = SmartConnect(api_key=self.api_key)
        session_resp = client.generateSession(self.client_code, self.pin, totp_code)

        if not session_resp or not session_resp.get("status"):
            msg = session_resp.get("message") if isinstance(session_resp, dict) else str(session_resp)
            raise RuntimeError(f"Angel One authentication failed: {msg}")

        data = session_resp.get("data") or {}
        jwt_token = data.get("jwtToken")
        if jwt_token and not str(jwt_token).startswith("Bearer "):
            jwt_token = f"Bearer {jwt_token}"

        self.smart_api = client
        self.auth_token = jwt_token
        self.feed_token = data.get("feedToken")
        self.refresh_token = data.get("refreshToken")
        logger.info("Authenticated with Angel One SmartAPI for client %s", self.client_code)
        return True

    def refresh_session(self) -> bool:
        """Refresh JWT token if possible, otherwise fall back to full TOTP login."""
        if self.smart_api and self.refresh_token:
            try:
                self._throttle()
                resp = self.smart_api.generateToken(self.refresh_token)
                if resp and resp.get("status"):
                    data = resp.get("data") or {}
                    jwt_token = data.get("jwtToken")
                    if jwt_token:
                        self.auth_token = (
                            jwt_token if str(jwt_token).startswith("Bearer ") else f"Bearer {jwt_token}"
                        )
                    if data.get("feedToken"):
                        self.feed_token = data.get("feedToken")
                    logger.info("Refreshed Angel One session token.")
                    return True
            except Exception as exc:
                logger.warning("Token refresh failed (%s); re-authenticating with TOTP.", exc)
        return self.connect()

    def get_historical_candles(
        self,
        exchange: str,
        symbol_token: str,
        interval: str,
        from_date: str,
        to_date: str,
    ) -> pd.DataFrame:
        """
        Fetch historical candles from SmartAPI.
        Date format expected by SmartAPI: 'YYYY-MM-DD HH:MM'
        """
        if interval not in VALID_INTERVALS:
            raise ValueError(f"Unsupported interval '{interval}'. Choose from {sorted(VALID_INTERVALS)}")

        if self.smart_api is None:
            self.connect()

        params = {
            "exchange": exchange.upper(),
            "symboltoken": str(symbol_token),
            "interval": interval,
            "fromdate": from_date,
            "todate": to_date,
        }

        last_err: Optional[Exception] = None
        for attempt in range(1, self.max_retries + 1):
            try:
                self._throttle()
                assert self.smart_api is not None
                resp = self.smart_api.getCandleData(params)

                if not resp or not resp.get("status"):
                    msg = resp.get("message") if isinstance(resp, dict) else str(resp)
                    err_code = resp.get("errorcode", "") if isinstance(resp, dict) else ""
                    if (
                        "AG8001" in str(err_code)
                        or "expired" in str(msg).lower()
                        or "invalid token" in str(msg).lower()
                    ):
                        self.refresh_session()
                        continue
                    raise RuntimeError(f"SmartAPI candle fetch error: {msg} ({err_code})")

                raw_rows = resp.get("data") or []
                columns = ["timestamp", "open", "high", "low", "close", "volume"]
                if not raw_rows:
                    return pd.DataFrame(columns=columns)

                df = pd.DataFrame(raw_rows, columns=columns)
                df["timestamp"] = pd.to_datetime(df["timestamp"])
                for col in ["open", "high", "low", "close"]:
                    df[col] = pd.to_numeric(df[col], errors="coerce")
                df["volume"] = pd.to_numeric(df["volume"], errors="coerce").fillna(0).astype("int64")
                df = df.dropna(subset=["timestamp", "open", "high", "low", "close"]).sort_values("timestamp")
                return df.reset_index(drop=True)

            except Exception as exc:
                last_err = exc
                logger.warning("Candle fetch attempt %d/%d failed: %s", attempt, self.max_retries, exc)
                time.sleep(0.8 * attempt)

        raise RuntimeError(f"Failed to fetch historical candles after {self.max_retries} attempts: {last_err}")

    def start_live_feed(
        self,
        tokens: List[dict[str, Any]],
        on_tick: Callable[[dict[str, Any]], None],
        mode: int = 1,
    ) -> None:
        """
        Start SmartWebSocketV2 in a background thread.
        `tokens` format: [{"exchangeType": 1, "tokens": ["3045"]}]
        """
        if not self.auth_token or not self.feed_token:
            self.connect()

        raw_jwt = self.auth_token.replace("Bearer ", "") if self.auth_token else ""
        correlation_id = "smartstock_live_feed"

        sws = SmartWebSocketV2(raw_jwt, self.api_key, self.client_code, self.feed_token)

        def _on_open(wsapp: Any) -> None:
            logger.info("SmartWebSocketV2 connected; subscribing to %d exchange groups.", len(tokens))
            sws.subscribe(correlation_id, mode, tokens)

        def _on_data(wsapp: Any, message: Any) -> None:
            try:
                if isinstance(message, dict):
                    on_tick(message)
            except Exception as exc:
                logger.error("Error processing WebSocket tick: %s", exc)

        def _on_error(wsapp: Any, error: Any) -> None:
            logger.error("SmartWebSocketV2 error: %s", error)

        def _on_close(wsapp: Any) -> None:
            logger.info("SmartWebSocketV2 connection closed.")

        sws.on_open = _on_open
        sws.on_data = _on_data
        sws.on_error = _on_error
        sws.on_close = _on_close

        self.ws = sws
        self._ws_thread = threading.Thread(target=sws.connect, name="SmartWSThread", daemon=True)
        self._ws_thread.start()

    def stop_live_feed(self) -> None:
        """Close SmartWebSocketV2 cleanly."""
        if self.ws is not None:
            try:
                self.ws.close_connection()
            except Exception as exc:
                logger.warning("Error closing SmartWebSocketV2: %s", exc)
            finally:
                self.ws = None

    def disconnect(self) -> None:
        """Stop WebSocket and terminate SmartAPI session."""
        self.stop_live_feed()
        if self.smart_api is not None and self.client_code:
            try:
                self._throttle()
                self.smart_api.terminateSession(self.client_code)
                logger.info("Terminated Angel One session for %s", self.client_code)
            except Exception as exc:
                logger.warning("Error terminating session: %s", exc)
            finally:
                self.smart_api = None
