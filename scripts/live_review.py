"""Live review of the paper (shadow) and demo (testnet) accounts: how the hedge moved against holding.

    python scripts/live_review.py                                  # state/shadow.sqlite3 + state/testnet.sqlite3
    python scripts/live_review.py --out reports/live_review_2026-12

Reads the agents' own databases (read-only; they are not in the repository), measures at the daily
decision points, and writes ``summary.json`` and ``live_review.png`` to ``--out``. Windows are
found from the data: the peak and the trough of the BTC price, the steepest three-day fall, and the
whole run. Prints a Markdown table of the windows.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import pandas as pd

from btc_inventory_quant.backtest.reports import INK_2, SERIES, _figure, _save, _style_axes
from btc_inventory_quant.monitoring.live_review import (
    WindowStats,
    ledger_totals,
    load_points,
    max_drawdown,
    steepest_fall,
    trades,
    window_stats,
)


def _windows(points: pd.DataFrame) -> dict[str, WindowStats]:
    start, latest = points.index[0], points.index[-1]
    peak = points["price"].idxmax()
    trough = points.loc[peak:, "price"].idxmin()
    fall_start, fall_end = steepest_fall(points, 3)
    return {
        "start_to_peak": window_stats(points, start, peak),
        "peak_to_trough": window_stats(points, peak, trough),
        "steepest_3_days": window_stats(points, fall_start, fall_end),
        "trough_to_latest": window_stats(points, trough, latest),
        "start_to_latest": window_stats(points, start, latest),
    }


def _account(db: Path) -> dict[str, Any]:
    points = load_points(db)
    holding = points["equity_btc"].iloc[0] * points["price"]
    mdd_portfolio = max_drawdown(points["equity_usd"])
    mdd_holding = max_drawdown(holding)
    windows = _windows(points)
    peak_ts = points.loc[pd.Timestamp(windows["peak_to_trough"].start), "ts"]
    latest_ts = points["ts"].iloc[-1]
    ratio = points["effective_ratio"].dropna()
    return {
        "database": str(db),
        "decision_points": len(points),
        "first": points.index[0].date().isoformat(),
        "latest": points.index[-1].date().isoformat(),
        "windows": {k: v.to_dict() for k, v in windows.items()},
        "max_drawdown": {
            "portfolio": mdd_portfolio[0],
            "portfolio_at": mdd_portfolio[1],
            "holding": mdd_holding[0],
            "holding_at": mdd_holding[1],
        },
        "effective_ratio": {
            "min": float(ratio.min()),
            "max": float(ratio.max()),
            "latest": float(ratio.iloc[-1]),
        },
        "ledger_btc_total": ledger_totals(db),
        "ledger_btc_peak_to_latest": ledger_totals(db, peak_ts, latest_ts),
        "rebalances": trades(db),
        "_points": points,
    }


def _chart(acc: dict[str, Any], out: Path) -> Path:
    points: pd.DataFrame = acc["_points"]
    holding = points["equity_btc"].iloc[0] * points["price"]
    fig, axes = _figure(
        "Fixed 20% hedge, paper account (1 BTC start), daily decision points", nrows=3, height=3.0
    )
    ax1, ax2, ax3 = axes
    ax1.plot(
        points.index,
        points["equity_usd"],
        color=SERIES[0],
        linewidth=2,
        label="Hedged account (USD)",
    )
    ax1.plot(
        points.index,
        holding,
        color=INK_2,
        linewidth=1.2,
        linestyle="--",
        label="Holding the starting BTC (USD)",
    )
    _style_axes(ax1, "USD")
    ax1.legend(frameon=False, fontsize=8, loc="lower left")
    ax2.plot(points.index, points["equity_btc"], color=SERIES[2], linewidth=2, label="BTC count")
    ax2.axhline(points["equity_btc"].iloc[0], color=INK_2, linewidth=0.8, linestyle=":")
    _style_axes(ax2, "BTC")
    ax2.legend(frameon=False, fontsize=8, loc="upper left")
    ratio = points.loc[points["contracts"] != 0, "effective_ratio"].astype(float)  # once hedged
    ax3.plot(ratio.index, ratio, color=SERIES[1], linewidth=2, label="Effective hedge ratio")
    ax3.axhline(0.2, color=INK_2, linewidth=0.8, linestyle=":")
    ax3.axhspan(0.1, 0.3, color=SERIES[1], alpha=0.06, label="Rebalance band (target ±10pp)")
    for t in acc["rebalances"]:
        day = pd.Timestamp(t["ts"][:10])
        for ax in axes:
            ax.axvline(day, color=SERIES[7], linewidth=0.8, alpha=0.7)
        ax3.annotate(
            f"rebalance: bought back {t['contracts']} contracts @ {t['price']:,.0f}",
            (day, ratio.max()),
            xytext=(-6, 0),
            textcoords="offset points",
            fontsize=8,
            color=SERIES[7],
            ha="right",
            va="top",
        )
    _style_axes(ax3, "ratio", pct=True)
    ax3.legend(frameon=False, fontsize=8, loc="upper left")
    path = out / "live_review.png"
    _save(fig, path)
    return path


def _row(label: str, w: dict[str, Any]) -> str:
    return (
        f"| {label} | {w['start']} → {w['end']} | {w['btc_return']:+.2%} | {w['portfolio_return']:+.2%} | "
        f"{w['exposure']:.2f}× | {w['btc_count_change']:+.2%} | ${w['vs_holding_usd']:+,.0f} |"
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", type=Path, default=Path("state/shadow.sqlite3"))
    ap.add_argument("--testnet-db", type=Path, default=Path("state/testnet.sqlite3"))
    ap.add_argument("--out", type=Path, default=Path("reports/live_review_2026-12"))
    args = ap.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    shadow = _account(args.db)
    chart = _chart(shadow, args.out)
    summary: dict[str, Any] = {"shadow": {k: v for k, v in shadow.items() if not k.startswith("_")}}
    if args.testnet_db.exists():
        testnet = _account(args.testnet_db)
        summary["testnet"] = {k: v for k, v in testnet.items() if not k.startswith("_")}
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2, default=str) + "\n")

    labels = {
        "start_to_peak": "Start → peak",
        "peak_to_trough": "Peak → trough",
        "steepest_3_days": "Steepest 3 days",
        "trough_to_latest": "Trough → latest",
        "start_to_latest": "Whole run",
    }
    for name, acc in summary.items():
        print(
            f"\n{name}: {acc['first']} → {acc['latest']} ({acc['decision_points']} decision points)"
        )
        print("| Window | Dates | BTC | Account (USD) | Exposure | BTC count | vs holding |")
        print("|---|---|---|---|---|---|---|")
        for key, label in labels.items():
            print(_row(label, acc["windows"][key]))
        mdd = acc["max_drawdown"]
        print(
            f"max drawdown: account {mdd['portfolio']:.2%} ({mdd['portfolio_at']}), holding {mdd['holding']:.2%} ({mdd['holding_at']})"
        )
    print(f"\nwrote {args.out / 'summary.json'} and {chart}")


if __name__ == "__main__":
    main()
