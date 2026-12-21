import pandas as pd
import pytest
from tradebot.backtest import (
    EXECUTION_MODEL,
    LookaheadError,
    assert_no_lookahead,
    plot_equity,
    run_backtest,
)
from tradebot.strategies import EmaCrossStrategy
from tradebot.strategies.base import Strategy


class AlwaysLong(Strategy):
    name = "always_long"

    def generate_signals(self, df):
        return pd.Series(1.0, index=df.index)


class PeekFuture(Strategy):
    name = "peek_future"

    def generate_signals(self, df):
        future_up = df["close"].shift(-1) > df["close"]
        return future_up.astype(float).fillna(0.0)


def _bars(closes: list[float]) -> pd.DataFrame:
    ts = pd.date_range("2024-01-01", periods=len(closes), freq="1h", tz="UTC")
    close = pd.Series(closes, dtype=float)
    return pd.DataFrame({
        "timestamp": ts,
        "open": close,
        "high": close,
        "low": close,
        "close": close,
        "volume": 1.0,
    })


def test_metrics_keys_and_ranges(ohlcv):
    res = run_backtest(ohlcv, EmaCrossStrategy())
    m = res.metrics
    for k in ["cagr_pct", "max_drawdown_pct", "sharpe", "win_rate_pct", "profit_factor"]:
        assert k in m
    assert m["max_drawdown_pct"] <= 0
    assert 0 <= m["win_rate_pct"] <= 100
    assert m["num_trades"] > 0
    assert res.assumptions["execution_model"] == EXECUTION_MODEL
    assert res.assumptions["lookahead_checked"] is True


def test_close_fill_buy_and_hold(ohlcv):
    res = run_backtest(ohlcv, AlwaysLong(), fee_bps=0, slippage_bps=0)
    # Signal on bar 0 is shifted: first bar is flat, then buy-and-hold from bar 0 close.
    expected = ohlcv["close"].iloc[-1] / ohlcv["close"].iloc[0]
    assert res.positions.iloc[0] == 0.0
    assert res.equity.iloc[-1] / 10_000 == pytest.approx(expected, rel=1e-9)


def test_costs_reduce_returns(ohlcv):
    free = run_backtest(ohlcv, EmaCrossStrategy(), fee_bps=0, slippage_bps=0)
    paid = run_backtest(ohlcv, EmaCrossStrategy(), fee_bps=10, slippage_bps=5)
    assert paid.equity.iloc[-1] < free.equity.iloc[-1]


def test_fee_and_slippage_match_hand_calculation():
    df = _bars([100.0, 110.0, 121.0])
    res = run_backtest(df, AlwaysLong(), initial_equity=10_000.0, fee_bps=10.0, slippage_bps=0.0)
    # pos = [0, 1, 1]; entry turnover 1 * 10 bps on the second bar; then +10% twice.
    expected = 10_000.0 * (1.10 - 0.001) * 1.10
    assert res.equity.iloc[-1] == pytest.approx(expected, rel=1e-12)
    assert res.returns.iloc[1] == pytest.approx(0.099, rel=1e-12)


def test_flip_charges_round_trip_turnover():
    class Flip(Strategy):
        name = "flip"

        def generate_signals(self, df):
            sig = pd.Series(0.0, index=df.index)
            if len(df) >= 1:
                sig.iloc[0] = 1.0
            if len(df) >= 2:
                sig.iloc[1:] = -1.0
            return sig

    df = _bars([100.0, 100.0, 100.0])
    res = run_backtest(df, Flip(), fee_bps=10.0, slippage_bps=0.0, check_lookahead=True)
    # bar1: enter long, cost 10 bps; bar2: flip +1 -> -1, turnover 2, cost 20 bps.
    assert res.returns.iloc[1] == pytest.approx(-0.001, rel=1e-12)
    assert res.returns.iloc[2] == pytest.approx(-0.002, rel=1e-12)


def test_ema_cross_is_causal(ohlcv):
    assert_no_lookahead(EmaCrossStrategy(), ohlcv)


def test_peek_future_is_rejected(ohlcv):
    with pytest.raises(LookaheadError):
        run_backtest(ohlcv, PeekFuture())


def test_backtest_is_deterministic(ohlcv):
    a = run_backtest(ohlcv, EmaCrossStrategy())
    b = run_backtest(ohlcv, EmaCrossStrategy())
    pd.testing.assert_series_equal(a.equity, b.equity)
    assert a.metrics == b.metrics


def test_empty_and_invalid_inputs():
    with pytest.raises(ValueError):
        run_backtest(pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume"]),
                     AlwaysLong())
    df = _bars([100.0, 101.0])
    with pytest.raises(ValueError):
        run_backtest(df, AlwaysLong(), fee_bps=-1)
    with pytest.raises(ValueError):
        run_backtest(df, AlwaysLong(), initial_equity=0)


def test_invalid_params():
    with pytest.raises(ValueError):
        EmaCrossStrategy(50, 20)


def test_plot(tmp_path, ohlcv):
    p = plot_equity(run_backtest(ohlcv, EmaCrossStrategy()), tmp_path / "eq.png")
    assert p.exists() and p.stat().st_size > 1000
