"""Read a paper/demo agent's database and measure how the hedged account moved against holding.

Used by ``scripts/live_review.py``. Everything is measured at the agent's own daily decision
points (one per day, normally 00:05 UTC), the same clock the strategy trades on, so intraday
extremes are not captured. "Holding" means keeping the BTC count the account had at the start of
the window, unhedged.
"""

from __future__ import annotations

import sqlite3
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import pandas as pd


@dataclass(frozen=True)
class WindowStats:
    start: str
    end: str
    btc_price_start: float
    btc_price_end: float
    btc_return: float
    portfolio_return: float
    exposure: float  # portfolio return / BTC return: 0.8 is what a 20% hedge is built to give
    btc_count_start: float
    btc_count_end: float
    btc_count_change: float
    portfolio_usd_end: float
    vs_holding_usd: float  # portfolio minus the start BTC count held unhedged, at the end price

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _connect(db_path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)


def load_points(db_path: Path) -> pd.DataFrame:
    """Opening point plus one row per day: the snapshot written by that day's decision."""
    con = _connect(db_path)
    try:
        decision_ts = {r[0] for r in con.execute("select ts from decisions")}
        rows = con.execute(
            "select ts, mark_price, equity_btc, equity_usd, contracts, effective_ratio "
            "from position_snapshots where mark_price is not null and equity_usd is not null "
            "order by ts"
        ).fetchall()
    finally:
        con.close()
    if not rows:
        raise ValueError(f"{db_path}: no snapshots with prices")
    picked: dict[str, tuple[Any, ...]] = {}
    opening = rows[0]
    picked[opening[0][:10]] = opening
    for row in rows[1:]:
        day = row[0][:10]
        if (
            row[0] in decision_ts and day not in picked
        ):  # first decision of the day; retries skipped
            picked[day] = row
    frame = pd.DataFrame(
        [
            {
                "date": pd.Timestamp(r[0][:10]),
                "ts": r[0],
                "price": float(r[1]),
                "equity_btc": float(r[2]),
                "equity_usd": float(r[3]),
                "contracts": int(float(r[4])),
                "effective_ratio": None if r[5] is None else float(r[5]),
            }
            for r in picked.values()
        ]
    )
    return frame.sort_values("date").set_index("date")


def window_stats(points: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp) -> WindowStats:
    def at(day: pd.Timestamp, column: str) -> float:
        value: Any = points.at[day, column]
        return float(value)

    p0, p1 = at(start, "price"), at(end, "price")
    usd0, usd1 = at(start, "equity_usd"), at(end, "equity_usd")
    btc0, btc1 = at(start, "equity_btc"), at(end, "equity_btc")
    btc_return = p1 / p0 - 1
    portfolio_return = usd1 / usd0 - 1
    return WindowStats(
        start=start.date().isoformat(),
        end=end.date().isoformat(),
        btc_price_start=p0,
        btc_price_end=p1,
        btc_return=btc_return,
        portfolio_return=portfolio_return,
        exposure=portfolio_return / btc_return if btc_return else float("nan"),
        btc_count_start=btc0,
        btc_count_end=btc1,
        btc_count_change=btc1 / btc0 - 1,
        portfolio_usd_end=usd1,
        vs_holding_usd=usd1 - btc0 * p1,
    )


def max_drawdown(series: pd.Series) -> tuple[float, str]:
    """Deepest fall from a running peak, and the date it was reached."""
    dd = (series / series.cummax() - 1).to_numpy(dtype=float)
    pos = int(dd.argmin())
    return float(dd[pos]), pd.Timestamp(series.index[pos]).date().isoformat()


def steepest_fall(points: pd.DataFrame, days: int = 3) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Window of ``days`` decision points with the largest BTC price drop."""
    prices = points["price"].to_numpy(dtype=float)
    pos = int((prices[days:] / prices[:-days] - 1).argmin())
    return pd.Timestamp(points.index[pos]), pd.Timestamp(points.index[pos + days])


def ledger_totals(
    db_path: Path, start: str | None = None, end: str | None = None
) -> dict[str, float]:
    """Sum of ledger entries by type (BTC), optionally between two timestamps (inclusive)."""
    con = _connect(db_path)
    try:
        sql = "select entry_type, amount_btc from ledger_entries"
        args: list[str] = []
        if start is not None and end is not None:
            sql += " where ts >= ? and ts <= ?"
            args = [start, end]
        totals: dict[str, float] = {}
        for entry_type, amount in con.execute(sql, args):
            totals[entry_type] = totals.get(entry_type, 0.0) + float(amount)
    finally:
        con.close()
    return totals


def trades(db_path: Path) -> list[dict[str, Any]]:
    """Fills recorded by the agent's ledger (realised P&L rows), oldest first."""
    con = _connect(db_path)
    try:
        rows = con.execute(
            "select ts, amount_btc, price, contracts, note from ledger_entries "
            "where entry_type = 'REALIZED_PNL' order by ts"
        ).fetchall()
    finally:
        con.close()
    return [
        {
            "ts": r[0],
            "realized_btc": float(r[1]),
            "price": float(r[2]),
            "contracts": int(float(r[3])),
            "note": r[4],
        }
        for r in rows
    ]
