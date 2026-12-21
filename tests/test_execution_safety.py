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


def test_client_order_id_rejects_mismatched_payload():
    ex = PaperExecutor(cash=10_000.0, fee_bps=0)
    ex.place_order("BTC/USDT", "buy", 0.01, 50_000.0, client_order_id="abc")
    for kwargs in (
        {"symbol": "ETH/USDT", "side": "buy", "qty": 0.01, "price": 50_000.0},
        {"symbol": "BTC/USDT", "side": "sell", "qty": 0.01, "price": 50_000.0},
        {"symbol": "BTC/USDT", "side": "buy", "qty": 0.02, "price": 50_000.0},
        {"symbol": "BTC/USDT", "side": "buy", "qty": 0.01, "price": 51_000.0},
    ):
        with pytest.raises(ValueError, match="client_order_id"):
            ex.place_order(**kwargs, client_order_id="abc")
    assert ex.positions["BTC/USDT"] == pytest.approx(0.01)
    assert len(ex.orders) == 1


def test_short_cover_and_reversal_enforce_cash_and_notional():
    # Cover cost exceeds cash after adverse move.
    ex = PaperExecutor(
        cash=100.0,
        fee_bps=0,
        risk=RiskManager(RiskConfig(max_position_notional_pct=1_000.0)),
    )
    ex.place_order("BTC/USDT", "sell", 1.0, 100.0)  # cash=200, pos=-1
    with pytest.raises(PermissionError, match="insufficient cash"):
        ex.place_order("BTC/USDT", "buy", 1.0, 250.0)
    assert ex.cash == pytest.approx(200.0)
    assert ex.positions["BTC/USDT"] == pytest.approx(-1.0)

    # Reversal -1 -> +1 without growing abs size still enforces max_notional.
    ex2 = PaperExecutor(
        cash=100.0,
        fee_bps=0,
        risk=RiskManager(
            RiskConfig(
                daily_loss_limit_pct=100.0,
                max_drawdown_pct=100.0,
                max_position_notional_pct=100.0,
            )
        ),
    )
    ex2.place_order("BTC/USDT", "sell", 1.0, 100.0)  # cash=200, pos=-1
    with pytest.raises(PermissionError, match="max position notional"):
        # At price 120: equity=80, max_notional=80, resulting long notional=120.
        ex2.place_order("BTC/USDT", "buy", 2.0, 120.0)
    assert ex2.positions["BTC/USDT"] == pytest.approx(-1.0)


def test_reversal_records_realized_pnl():
    ex = PaperExecutor(cash=10_000.0, fee_bps=0)
    ex.place_order("BTC/USDT", "buy", 1.0, 100.0)
    ex.place_order("BTC/USDT", "sell", 2.0, 120.0)  # closes +1 (+20), opens -1 @ 120
    assert ex.realized_pnl == pytest.approx(20.0)
    assert ex.avg_price["BTC/USDT"] == pytest.approx(120.0)
    ex.place_order("BTC/USDT", "buy", 1.0, 110.0)  # closes -1 (+10)
    assert ex.positions["BTC/USDT"] == 0.0
    assert ex.realized_pnl == pytest.approx(30.0)
    assert ex.cash == pytest.approx(10_030.0)


def test_max_drawdown_reset_allows_new_order():
    risk = RiskManager(RiskConfig(daily_loss_limit_pct=50.0, max_drawdown_pct=10.0))
    ex = PaperExecutor(cash=10_000.0, fee_bps=0, risk=risk)
    ex.place_order("BTC/USDT", "buy", 0.1, 50_000.0)
    ex.place_order("BTC/USDT", "sell", 0.1, 35_000.0)  # equity=8500 -> max_drawdown
    assert risk.halted_reason == "max_drawdown"
    with pytest.raises(PermissionError, match="max_drawdown"):
        ex.place_order("BTC/USDT", "buy", 0.01, 35_000.0)
    risk.reset_max_drawdown_halt()
    order = ex.place_order("BTC/USDT", "buy", 0.01, 35_000.0)
    assert order.qty == 0.01
    assert ex.positions["BTC/USDT"] == pytest.approx(0.01)


def test_risk_update_rejects_non_finite_equity():
    rm = RiskManager()
    with pytest.raises(ValueError):
        rm.update_equity(float("nan"), date(2024, 1, 1))
