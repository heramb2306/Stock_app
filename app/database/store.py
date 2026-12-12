"""SQLAlchemy models and SQLite persistence for Chartink alerts, watchlist, and settings."""

from datetime import datetime, timezone
from pathlib import Path
import shutil
from typing import Any, Dict, List, Optional

from sqlalchemy import Column, DateTime, Float, Integer, String, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

Base = declarative_base()


class ChartinkAlertRow(Base):
    __tablename__ = "chartink_alerts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String(32), nullable=False, index=True)
    exchange = Column(String(12), nullable=False, default="NSE")
    trigger_price = Column(Float, nullable=True)
    alert_name = Column(String(128), nullable=False, default="Manual / CSV")
    source_type = Column(String(32), nullable=False, default="MANUAL")  # WEBHOOK, CSV, MANUAL, PYTHON_SCREENER
    triggered_at = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class WatchlistRow(Base):
    __tablename__ = "watchlist_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String(32), nullable=False, unique=True, index=True)
    exchange = Column(String(12), nullable=False, default="NSE")
    notes = Column(String(256), nullable=True)
    added_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class DatabaseManager:
    """Manages SQLite connection, table creation, CRUD helpers, and backups."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(
            f"sqlite:///{self.db_path.as_posix()}",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine, autoflush=False, autocommit=False)

    def add_chartink_alerts(self, items: List[Dict[str, Any]]) -> int:
        if not items:
            return 0
        with self.SessionLocal() as session:
            for item in items:
                row = ChartinkAlertRow(
                    symbol=str(item["symbol"]).strip().upper(),
                    exchange=str(item.get("exchange", "NSE")).strip().upper(),
                    trigger_price=float(item["trigger_price"]) if item.get("trigger_price") is not None else None,
                    alert_name=str(item.get("alert_name", "Chartink Alert")).strip()[:128],
                    source_type=str(item.get("source_type", "WEBHOOK")).strip().upper(),
                    triggered_at=str(item.get("triggered_at") or datetime.now(timezone.utc).isoformat()),
                )
                session.add(row)
            session.commit()
        return len(items)

    def list_chartink_alerts(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self.SessionLocal() as session:
            rows = (
                session.query(ChartinkAlertRow)
                .order_by(ChartinkAlertRow.id.desc())
                .limit(limit)
                .all()
            )
            return [
                {
                    "id": r.id,
                    "symbol": r.symbol,
                    "exchange": r.exchange,
                    "trigger_price": r.trigger_price,
                    "alert_name": r.alert_name,
                    "source_type": r.source_type,
                    "triggered_at": r.triggered_at,
                }
                for r in rows
            ]

    def add_watchlist_symbol(self, symbol: str, exchange: str = "NSE", notes: str = "") -> Dict[str, Any]:
        sym = symbol.strip().upper()
        ex = exchange.strip().upper() or "NSE"
        with self.SessionLocal() as session:
            existing = session.query(WatchlistRow).filter_by(symbol=sym).first()
            if existing:
                existing.exchange = ex
                if notes:
                    existing.notes = notes.strip()[:256]
                session.commit()
                return {"symbol": existing.symbol, "exchange": existing.exchange, "notes": existing.notes or ""}
            row = WatchlistRow(symbol=sym, exchange=ex, notes=notes.strip()[:256])
            session.add(row)
            session.commit()
            return {"symbol": row.symbol, "exchange": row.exchange, "notes": row.notes or ""}

    def list_watchlist(self) -> List[Dict[str, Any]]:
        with self.SessionLocal() as session:
            rows = session.query(WatchlistRow).order_by(WatchlistRow.id.desc()).all()
            return [{"id": r.id, "symbol": r.symbol, "exchange": r.exchange, "notes": r.notes or ""} for r in rows]

    def remove_watchlist_symbol(self, symbol: str) -> bool:
        sym = symbol.strip().upper()
        with self.SessionLocal() as session:
            row = session.query(WatchlistRow).filter_by(symbol=sym).first()
            if not row:
                return False
            session.delete(row)
            session.commit()
            return True

    def backup_database(self, backup_dir: Optional[Path] = None) -> Path:
        target_dir = backup_dir or (self.db_path.parent / "backups")
        target_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        dest = target_dir / f"smartstock_backup_{stamp}.db"
        shutil.copy2(self.db_path, dest)
        return dest
