"""Phase 9 end-to-end integration test across FastAPI routes, SQLite, Chartink, paper trading & backtest."""

import sys
from pathlib import Path
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.main import app


def main() -> None:
    client = TestClient(app)

    r_home = client.get("/")
    assert r_home.status_code == 200 and "SmartStock AI" in r_home.text
    print("1. Home HTML & PWA shell OK")

    r_dash = client.get("/api/dashboard")
    assert r_dash.status_code == 200 and "market" in r_dash.json()
    print("2. Dashboard API OK | regime:", r_dash.json()["market"]["regime"])

    r_chart = client.get("/api/chart?symbol=SBIN&exchange=NSE&timeframe=15m")
    assert r_chart.status_code == 200 and len(r_chart.json()["candles"]) > 20
    print("3. Chart API OK | candles:", len(r_chart.json()["candles"]))

    r_wh = client.post("/api/webhooks/chartink", json={"stocks": "TCS, WIPRO", "trigger_prices": "4100.0, 560.0", "scan_name": "Phase9 Test"})
    assert r_wh.status_code == 200 and r_wh.json()["stored"] == 2
    print("4. Chartink webhook endpoint OK | stored:", r_wh.json()["stored"])

    r_wl = client.post("/api/watchlist", json={"symbol": "LT", "exchange": "NSE", "notes": "Swing check"})
    assert r_wl.status_code == 200
    print("5. Watchlist persistence OK")

    r_pt = client.post("/api/paper-trades/open", json={"symbol": "LT", "exchange": "NSE", "side": "LONG", "quantity": 5, "entry_price": 3500.0, "stop_loss": 3450.0})
    assert r_pt.status_code == 200 and r_pt.json()["summary"]["open_trades"] == 1
    print("6. Paper trading open OK | summary:", r_pt.json()["summary"])

    r_bt = client.get("/api/backtest?symbol=INFY&style=SWING")
    assert r_bt.status_code == 200 and "summary" in r_bt.json()
    print("7. Backtest API OK | trades_tested:", r_bt.json()["summary"]["trades_tested"])

    r_set = client.post("/api/settings/broker", json={"active_broker": "angel_one"})
    assert r_set.status_code == 200 and r_set.json()["live_order_execution_enabled"] is False
    print("8. Broker settings & safety guard OK")

    print("Phase 9 integration verification passed!")


if __name__ == "__main__":
    main()
