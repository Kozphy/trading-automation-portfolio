from datetime import date

import pytest
from tradebot.connectors.paper import PaperExecutor
from tradebot.risk import RiskConfig, RiskManager


def test_rejects_non_finite_and_empty_symbol():
    ex = PaperExecutor(fee_bps=0)
    with pytest.raises(ValueError):
        ex.place_order("BTC/USDT", "buy", float("nan"), 1.0)
    with pytest.raises(ValueError):
        ex.place_order("BTC/USDT", "buy", float("inf"), 1.0)
    with pytest.raises(ValueError):
        ex.place_order("  ", "buy", 1.0, 1.0)


def test_buy_requires_cash():
    # Raise the notional cap so the cash check is the binding constraint.
    ex = PaperExecutor(
        cash=100.0,
        fee_bps=0,
        risk=RiskManager(RiskConfig(max_position_notional_pct=1_000.0)),
    )
    with pytest.raises(PermissionError, match="insufficient cash"):
        ex.place_order("BTC/USDT", "buy", 0.03, 5_000.0)
    assert ex.cash == 100.0
    assert ex.positions == {}


def test_notional_cap_blocks_oversized_entry():
    ex = PaperExecutor(
        cash=10_000.0,
        fee_bps=0,
        risk=RiskManager(RiskConfig(max_position_notional_pct=10.0)),
    )
    with pytest.raises(PermissionError, match="max position notional"):
        ex.place_order("BTC/USDT", "buy", 1.0, 50_000.0)
    assert ex.positions.get("BTC/USDT", 0.0) == 0.0


def test_halt_allows_flatten_but_not_reverse():
    risk = RiskManager(RiskConfig(daily_loss_limit_pct=4.0, max_drawdown_pct=50.0))
    ex = PaperExecutor(cash=10_000.0, fee_bps=0, risk=risk)
    ex.place_order("BTC/USDT", "buy", 0.1, 50_000.0)
    with pytest.raises(PermissionError, match="daily_loss"):
        # Marking 20k produces a 30% equity drop and must halt new risk.
        ex.place_order("BTC/USDT", "sell", 5.0, 20_000.0)
    assert risk.halted_reason == "daily_loss"
    assert ex.positions["BTC/USDT"] == pytest.approx(0.1)
    flatten = ex.place_order("BTC/USDT", "sell", 0.1, 20_000.0)
    assert flatten.qty == 0.1
    assert ex.positions["BTC/USDT"] == 0.0


def test_kill_switch_blocks_new_risk():
    ex = PaperExecutor(cash=10_000.0, fee_bps=0)
    ex.engage_kill_switch("test")
    with pytest.raises(PermissionError, match="kill_switch"):
        ex.place_order("BTC/USDT", "buy", 0.01, 50_000.0)
    ex.release_kill_switch()
    order = ex.place_order("BTC/USDT", "buy", 0.01, 50_000.0)
    assert order.qty == 0.01


def test_client_order_id_is_idempotent():
    ex = PaperExecutor(cash=10_000.0, fee_bps=0)
    first = ex.place_order("BTC/USDT", "buy", 0.01, 50_000.0, client_order_id="abc")
    second = ex.place_order("BTC/USDT", "buy", 0.01, 50_000.0, client_order_id="abc")
    assert first.order_id == second.order_id
    assert ex.positions["BTC/USDT"] == pytest.approx(0.01)
    assert len(ex.orders) == 1


def test_risk_update_rejects_non_finite_equity():
    rm = RiskManager()
    with pytest.raises(ValueError):
        rm.update_equity(float("nan"), date(2024, 1, 1))
