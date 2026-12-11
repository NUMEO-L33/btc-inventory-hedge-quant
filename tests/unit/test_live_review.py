"""The live review measures at decision points and against holding the window's starting BTC."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd
import pytest

from btc_inventory_quant.monitoring.live_review import (
    ledger_totals,
    load_points,
    max_drawdown,
    steepest_fall,
    trades,
    window_stats,
)


def _db(tmp_path: Path) -> Path:
    path = tmp_path / "agent.sqlite3"
    con = sqlite3.connect(path)
    con.executescript(
        """
        create table decisions (ts text);
        create table position_snapshots (ts text, mark_price text, equity_btc text, equity_usd text,
                                         contracts text, effective_ratio text);
        create table ledger_entries (ts text, entry_type text, amount_btc text, price text,
                                     contracts text, note text);
        """
    )
    snaps = [
        # opening (no hedge yet), then one decision a day; day 3 has a retry later the same day
        ("2026-01-01 06:00:00", "100", "1", None, "0", None),
        ("2026-01-01 06:00:01", "100", "1", "100", "0", "0"),
        ("2026-01-02 00:05:00", "90", "1.02", "91.8", "-20", "0.218"),
        ("2026-01-03 00:05:00", "60", "1.1", "66", "-20", "0.303"),
        ("2026-01-03 03:00:00", "61", "1.1", "67.1", "-20", "0.298"),
        ("2026-01-04 00:05:00", "75", "1.06", "79.5", "-13", "0.164"),
        ("2026-01-04 09:00:00", "76", "1.06", "80.6", "-13", "0.161"),  # not a decision
    ]
    con.executemany("insert into position_snapshots values (?,?,?,?,?,?)", snaps)
    con.executemany(
        "insert into decisions values (?)",
        [
            ("2026-01-02 00:05:00",),
            ("2026-01-03 00:05:00",),
            ("2026-01-03 03:00:00",),
            ("2026-01-04 00:05:00",),
        ],
    )
    con.executemany(
        "insert into ledger_entries values (?,?,?,?,?,?)",
        [
            ("2026-01-01 06:00:00", "OPENING_BALANCE", "1", None, None, None),
            ("2026-01-02 08:00:00", "FUNDING_FEE", "0.001", "90", "20", None),
            ("2026-01-03 08:00:00", "FUNDING_FEE", "-0.0004", "60", "20", None),
            ("2026-01-04 00:05:01", "REALIZED_PNL", "0.01", "75", "7", "BUY close 7"),
            ("2026-01-04 00:05:01", "COMMISSION", "-0.0001", "75", "7", None),
        ],
    )
    con.commit()
    con.close()
    return path


def test_points_are_the_opening_and_the_first_decision_of_each_day(tmp_path: Path) -> None:
    points = load_points(_db(tmp_path))
    assert list(points.index.strftime("%Y-%m-%d")) == [
        "2026-01-01",
        "2026-01-02",
        "2026-01-03",
        "2026-01-04",
    ]
    assert points.loc["2026-01-01", "equity_usd"] == 100  # the first row with a USD value
    assert points.loc["2026-01-03", "price"] == 60  # the 00:05 decision, not the 03:00 retry
    assert points.loc["2026-01-04", "price"] == 75  # the 09:00 snapshot is not a decision point


def test_window_compares_against_holding_the_starting_btc(tmp_path: Path) -> None:
    points = load_points(_db(tmp_path))
    w = window_stats(points, pd.Timestamp("2026-01-02"), pd.Timestamp("2026-01-03"))
    assert w.btc_return == pytest.approx(60 / 90 - 1)
    assert w.portfolio_return == pytest.approx(66 / 91.8 - 1)
    assert w.exposure == pytest.approx((66 / 91.8 - 1) / (60 / 90 - 1))
    assert w.btc_count_change == pytest.approx(1.1 / 1.02 - 1)
    assert w.vs_holding_usd == pytest.approx(66 - 1.02 * 60)  # holding 1.02 BTC unhedged


def test_drawdown_and_steepest_fall(tmp_path: Path) -> None:
    points = load_points(_db(tmp_path))
    dd, at = max_drawdown(points["price"])
    assert dd == pytest.approx(-0.4) and at == "2026-01-03"
    start, end = steepest_fall(points, 1)
    assert (start.date().isoformat(), end.date().isoformat()) == ("2026-01-02", "2026-01-03")


def test_ledger_totals_and_trades(tmp_path: Path) -> None:
    db = _db(tmp_path)
    total = ledger_totals(db)
    assert total["FUNDING_FEE"] == pytest.approx(0.0006)
    window = ledger_totals(db, "2026-01-03 00:00:00", "2026-01-04 23:59:59")
    assert window["FUNDING_FEE"] == pytest.approx(-0.0004)
    assert "OPENING_BALANCE" not in window
    (t,) = trades(db)
    assert t["contracts"] == 7 and t["realized_btc"] == pytest.approx(0.01) and t["price"] == 75
