# Live review — the October–December 2026 drawdown (paper trading)

Reproduce: `python scripts/live_review.py` — it reads the agents' own databases in `state/` (not part of the repository) and
writes [reports/live_review_2026-12/](../reports/live_review_2026-12/) (`summary.json`, `live_review.png`).

> **Conclusion first**: from its decision-time peak on 2026-10-05 ($86,394) to its trough on 2026-12-06 ($43,241), BTC fell
> **49.95%**. The fixed 20% paper account fell **40.74%** — 0.82× BTC, close to the 0.8× it is built to deliver — and its BTC count
> rose **18.4%**. The rebalancing rule fired for the first time on 12-06 and turned 0.0548 BTC of the short's gain into realised
> BTC. Over the whole run (09-11 → 12-11) the account is −30.70% in USD against −39.28% for BTC, holds 1.141 BTC, and is
> **$6,626 ahead** of holding the starting 1 BTC.
> **This is one event. It confirms the mechanics of the hedge, not an edge**, and the account still lost 41% of its USD value from
> peak to trough: a 20% hedge removes about a fifth of a fall.

## 1. Setup

* **Account**: the shadow agent's paper account (`configs/shadow.yaml`), opened 2026-09-11 with 1 BTC at $77,212.2 and a fixed
  20% short in BTCUSD_PERP (154 contracts of $100), on live prices and live funding. It sends no real orders.
* **Clock**: one point per day — the snapshot written by that day's decision, normally at 00:05 UTC — plus the opening point.
  Intraday highs and lows are not captured.
* **Holding**: the BTC count at the start of a window, kept unhedged. **Exposure**: account return ÷ BTC return.

## 2. Results

| Window | Dates | BTC | Account (USD) | Exposure | BTC count | vs holding |
|---|---|---|---|---|---|---|
| Start → peak | 09-11 → 10-05 | +11.89% | +9.57% | 0.81× | −2.07% | −$1,789 |
| **Peak → trough** | **10-05 → 12-06** | **−49.95%** | **−40.74%** | **0.82×** | **+18.40%** | **+$7,793** |
| Steepest 3 days | 12-03 → 12-06 | −26.71% | −20.15% | 0.75× | +8.94% | +$4,114 |
| Trough → latest | 12-06 → 12-11 | +8.43% | +6.73% | 0.80× | −1.57% | −$852 |
| Whole run | 09-11 → 12-11 | −39.28% | −30.70% | 0.78× | +14.13% | +$6,626 |

* **Maximum drawdown** (daily): account −40.74%, holding −49.95%, both on 12-06.
* **Ledger since the start**: funding +0.00293 BTC (1.17% a year of the starting BTC, annualised over 91 days), commissions
  −0.00016 BTC, realised P&L +0.05485 BTC (the 12-06 rebalance).

![Hedged account vs holding, BTC count and effective hedge ratio](../reports/live_review_2026-12/live_review.png)

## 3. What the hedge did

1. **Exposure drifted below 0.8× as the fall deepened.** The short is a fixed USD notional (154 × $100 = $15,400) while the
   account's USD value falls, so the effective hedge ratio rose from about 20% to 30.7% on 12-06. In the steepest three days the
   account moved 0.75× BTC; in the rally before the peak it moved 0.81×.
2. **The rebalancing rule fired once.** The rule trades only when the effective ratio is 10pp or more away from the 20% target
   (`risk.min_rebalance_diff`). On 12-05 the ratio was 29.8% (inside the band); on 12-06 it was 30.7%, so the agent bought back
   54 contracts at $43,262.7, leaving 100 contracts: a ratio of 19.9% right after the trade (18.9% the next day). Realised
   +0.05485 BTC; fee 0.0000624 BTC.
3. **Realised BTC stays after a rebound.** At the 12-11 position, if BTC returned to the opening price of $77,212.2, the account
   would hold about 1.058 BTC rather than 1.0: the remaining 100 contracts would roughly break even against their $77,173.5 entry.
4. **The rebalance landed on the trough by rule, not by forecast.** After the rebound to $46,884.7 (12-11) the account is about
   $450 better off than if the 54 contracts had stayed open. Had the fall continued, the same trade would have cost about as much.

## 4. Against the research

* **Exposure**: 0.8× by construction (README §1). Observed 0.75–0.82× in falling windows and 0.80–0.81× in rising ones.
* **BTC count**: in the V3 start-date study ([strategy_v3](strategy_v3_static_ratio.md) §10.2), the 6 two-year windows that
  contained a crash ended with a median of 1.129 BTC at 20%. This run reached 1.160 BTC at the trough and holds 1.141 on 12-11,
  after three months rather than two years.
* **Funding**: the research estimate at 20% is about 1.1% a year; the live figure is 1.17% annualised over 91 days. During the
  rebound it turned slightly negative (12-07 → 12-11: −0.00005 BTC).
* **What this does not show**: whether the protection is worth its cost on average. The research sample had one or two crashes
  (V3 §10.5) and the live record now has one; the expected value still cannot be tested. Changing the ratio, or switching to a
  regime rule, on the strength of this one event would repeat the single-event error corrected in V3 §10.1.

## 5. Operations during the decline

* **Decisions**: 67 of the 68 days from 10-05 to 12-11. The 10-24 decision did not run: the agents logged connection errors from
  10-23 to 10-25, and the next decision ran at 10-25 07:19 UTC. Seven others ran late — 10-25, 11-09, 11-10, 11-23, 11-25, 11-27
  and 12-08, from 10 minutes to 7 hours — at the same times on the testnet agent, which points to the machine (asleep or offline)
  rather than either agent. None of these days would have traded: the hedge stayed inside its band until 12-06, whose decision
  ran on time.
* **SAFE_HOLD**: none. **Reconciliations** since the peak: 79, all matching. Kill switch NORMAL throughout.

## 6. Testnet (Binance demo account)

* 0.01 BTC with 1 contract short from 09-20. One contract is the smallest position, so the effective hedge moved between 11.7% and
  21.0% and was never rebalanced; exposure was 0.78–0.88× across the windows.
* Peak → trough: BTC −49.95%, account −44.14%, BTC count +11.6%. Whole run (09-20 → 12-11): BTC −41.62%, account −36.48%,
  BTC count +8.8%.
* Funding on the demo account summed to −0.000011 BTC; demo and production funding rates differ (README §10).

## 7. Limits

* Paper and demo accounts: production fees, liquidity and fills are unverified.
* Daily decision-time resolution; prices are the exchange mark price at each decision.
* One drawdown. It is evidence that the hedge does what its arithmetic says, not that the strategy has an edge.
