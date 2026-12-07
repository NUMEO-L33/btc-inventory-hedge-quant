"""Two agents in the same mode must not share a label, a metrics file or a database.

configs/shadow-regime.yaml runs the V1 regime rule as a second paper account next to the fixed
20% shadow account. These tests pin what keeps the two records apart, and that the second account
uses the research V1 rule exactly as specified (an altered parameter would be a different strategy).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from btc_inventory_quant.config.loader import load_config
from btc_inventory_quant.config.schema import MonitoringConfig, RunMode
from btc_inventory_quant.runtime.app import metrics_path
from btc_inventory_quant.strategy.benchmarks import build_strategy

CONFIGS = Path(__file__).resolve().parents[2] / "configs"
AGENTS = ("shadow", "testnet", "shadow-regime")


def test_label_defaults_to_the_mode() -> None:
    for name in ("shadow", "testnet"):
        cfg = load_config(CONFIGS / f"{name}.yaml")
        assert cfg.monitoring.agent_name is None
        assert cfg.agent_label == cfg.mode.value == name
        assert metrics_path(cfg) == Path("state") / f"metrics_{name}.json"


def test_regime_shadow_is_a_separate_paper_agent() -> None:
    cfg = load_config(CONFIGS / "shadow-regime.yaml")
    shadow = load_config(CONFIGS / "shadow.yaml")
    assert cfg.mode is RunMode.SHADOW
    assert cfg.agent_label == "shadow-regime"
    assert metrics_path(cfg) == Path("state") / "metrics_shadow-regime.json"
    assert cfg.exchange.name.value == "paper"
    # same starting point and clock as the fixed-hedge account, so the two can be compared
    assert cfg.exchange.paper_initial_btc == shadow.exchange.paper_initial_btc
    assert cfg.execution.decision_time_utc == shadow.execution.decision_time_utc
    assert cfg.backtest.cost == shadow.backtest.cost


def test_agents_never_share_a_database_label_or_metrics_file() -> None:
    cfgs = [load_config(CONFIGS / f"{name}.yaml") for name in AGENTS]
    for field in (
        [c.storage.database_url for c in cfgs],
        [c.agent_label for c in cfgs],
        [metrics_path(c) for c in cfgs],
    ):
        assert len(set(field)) == len(field)


def test_regime_shadow_runs_the_research_v1_rule_unchanged() -> None:
    cfg = load_config(CONFIGS / "shadow-regime.yaml")
    research = load_config(CONFIGS / "backtest.yaml")
    assert cfg.strategy.name == research.strategy.name
    assert cfg.strategy.name.value == "regime_hedge_v1"
    assert cfg.strategy.regime_hedge == research.strategy.regime_hedge
    assert not cfg.strategy.funding_guard.enabled
    for limit in (
        "max_hedge_ratio",
        "min_hedge_ratio",
        "max_daily_hedge_change",
        "min_rebalance_diff",
        "max_effective_leverage",
        "max_short_notional_to_equity",
    ):
        assert getattr(cfg.risk, limit) == getattr(research.risk, limit), limit


def test_runtime_fetches_enough_candles_for_the_regime_rule() -> None:
    cfg = load_config(CONFIGS / "shadow-regime.yaml")
    strategy = build_strategy(cfg.strategy)
    assert strategy.name == "regime_hedge_v1"
    # the trader asks for max(strategy, backtest) warm-up + 60 daily candles (limit 1500)
    fetched = min(max(strategy.warmup_bars, cfg.backtest.warmup_bars) + 60, 1500)
    assert fetched >= strategy.warmup_bars + 1


@pytest.mark.parametrize("bad", ["Shadow", "shadow regime", "../state", "-shadow", "x" * 41, ""])
def test_agent_name_must_be_a_safe_file_name(bad: str) -> None:
    with pytest.raises(ValidationError):
        MonitoringConfig(agent_name=bad)
