"""Vectorized backtester with standard performance metrics.

Execution model
---------------
A signal computed on bar *t* (using data through the close of bar *t*) is shifted
forward by one bar. The resulting position earns the close-to-close return of bar
*t+1*. That is equivalent to filling at the close of the signal bar, then holding
through the next bar. Fees and slippage are charged on absolute position changes.

This is **not** a next-bar open fill. On the bundled synthetic series, ``open[t]``
equals ``close[t-1]``, so next-open and close-fill happen to coincide there.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from .logging_utils import get_logger, log_event
from .strategies.base import Strategy

logger = get_logger("tradebot.backtest")

EXECUTION_MODEL = "signal_at_close_t__fill_at_close_t__earn_close_to_close_t_plus_1"
REQUIRED_COLUMNS = ("timestamp", "open", "high", "low", "close", "volume")


class LookaheadError(ValueError):
    """Raised when a strategy's signal at bar t changes after future bars are revealed."""


@dataclass
class BacktestResult:
    equity: pd.Series
    returns: pd.Series
    positions: pd.Series
    trades: pd.DataFrame
    metrics: dict
    assumptions: dict = field(default_factory=dict)


def _periods_per_year(ts: pd.Series) -> float:
    delta = ts.diff().median()
    return pd.Timedelta(days=365) / delta if pd.notna(delta) and delta > pd.Timedelta(0) else 252


def compute_metrics(equity: pd.Series, returns: pd.Series, trades: pd.DataFrame,
                    periods_per_year: float) -> dict:
    if equity.empty or returns.empty:
        raise ValueError("cannot compute metrics on an empty equity/returns series")
    if equity.iloc[0] == 0:
        raise ValueError("initial equity must be non-zero")
    total_return = equity.iloc[-1] / equity.iloc[0] - 1
    years = len(returns) / periods_per_year
    cagr = (equity.iloc[-1] / equity.iloc[0]) ** (1 / years) - 1 if years > 0 else 0.0
    dd = equity / equity.cummax() - 1
    std = returns.std()
    sharpe = float(returns.mean() / std * np.sqrt(periods_per_year)) if std > 0 else 0.0
    pnl = trades["pnl_pct"] if len(trades) else pd.Series(dtype=float)
    wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
    gross_loss = -losses.sum()
    pf = float(wins.sum() / gross_loss) if gross_loss > 0 else float("inf") if len(wins) else 0.0
    return {
        "total_return_pct": float(total_return * 100),
        "cagr_pct": float(cagr * 100),
        "max_drawdown_pct": float(dd.min() * 100),
        "sharpe": sharpe,
        "num_trades": int(len(trades)),
        "win_rate_pct": float(len(wins) / len(pnl) * 100) if len(pnl) else 0.0,
        "profit_factor": pf,
    }


def _extract_trades(df: pd.DataFrame, pos: pd.Series, strat_ret: pd.Series) -> pd.DataFrame:
    rows, start, side = [], None, 0.0
    for i, p in enumerate(pos.to_numpy()):
        if p != side:
            if side != 0 and start is not None:
                r = float(np.prod(1 + strat_ret.iloc[start:i].to_numpy()) - 1)
                rows.append({"entry_time": df["timestamp"].iloc[start],
                             "exit_time": df["timestamp"].iloc[i], "side": side,
                             "pnl_pct": r * 100})
            start, side = (i, p) if p != 0 else (None, 0.0)
    if side != 0 and start is not None:
        r = float(np.prod(1 + strat_ret.iloc[start:].to_numpy()) - 1)
        rows.append({"entry_time": df["timestamp"].iloc[start],
                     "exit_time": df["timestamp"].iloc[-1], "side": side, "pnl_pct": r * 100})
    return pd.DataFrame(rows, columns=["entry_time", "exit_time", "side", "pnl_pct"])


def _validate_ohlcv(df: pd.DataFrame) -> None:
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"OHLCV missing columns: {missing}")
    if len(df) < 2:
        raise ValueError("backtest requires at least 2 bars")
    close = pd.to_numeric(df["close"], errors="coerce")
    if close.isna().any() or ~np.isfinite(close.to_numpy()).all():
        raise ValueError("close prices must be finite")
    if (close <= 0).any():
        raise ValueError("close prices must be positive")


def causal_signal_mismatches(strategy: Strategy, df: pd.DataFrame,
                             max_checks: int = 40) -> list[int]:
    """Return bar indices where the full-sample signal differs from a truncated sample.

    A causal strategy may only use rows ``0..t`` when emitting the signal for bar *t*.
    """
    full = strategy.generate_signals(df).fillna(0.0)
    n = len(df)
    if n == 0:
        return []
    step = max(1, n // max_checks)
    indices = list(range(0, n, step))
    if n - 1 not in indices:
        indices.append(n - 1)
    mismatches: list[int] = []
    for i in indices:
        truncated = strategy.generate_signals(df.iloc[: i + 1].copy()).fillna(0.0)
        left = float(truncated.iloc[-1])
        right = float(full.iloc[i])
        if not (math.isfinite(left) and math.isfinite(right) and math.isclose(left, right)):
            mismatches.append(i)
    return mismatches


def assert_no_lookahead(strategy: Strategy, df: pd.DataFrame, max_checks: int = 40) -> None:
    mismatches = causal_signal_mismatches(strategy, df, max_checks=max_checks)
    if mismatches:
        raise LookaheadError(
            f"strategy {strategy.name!r} used future data at bars {mismatches[:10]}"
        )


def run_backtest(df: pd.DataFrame, strategy: Strategy, initial_equity: float = 10_000.0,
                 fee_bps: float = 5.0, slippage_bps: float = 2.0,
                 check_lookahead: bool = True) -> BacktestResult:
    """Signals are shifted one bar. Costs charged on position changes."""
    _validate_ohlcv(df)
    if not math.isfinite(initial_equity) or initial_equity <= 0:
        raise ValueError("initial_equity must be a finite positive number")
    if not math.isfinite(fee_bps) or fee_bps < 0:
        raise ValueError("fee_bps must be a finite non-negative number")
    if not math.isfinite(slippage_bps) or slippage_bps < 0:
        raise ValueError("slippage_bps must be a finite non-negative number")
    if check_lookahead:
        assert_no_lookahead(strategy, df)

    signals = strategy.generate_signals(df).fillna(0.0)
    if len(signals) != len(df):
        raise ValueError("strategy signals must align with the input bars")
    pos = signals.shift(1).fillna(0.0)
    bar_ret = df["close"].pct_change().fillna(0.0)
    turnover = pos.diff().abs().fillna(pos.abs())
    costs = turnover * (fee_bps + slippage_bps) / 10_000
    strat_ret = pos * bar_ret - costs
    equity = initial_equity * (1 + strat_ret).cumprod()
    equity.index = df["timestamp"]
    trades = _extract_trades(df, pos, strat_ret)
    metrics = compute_metrics(equity, strat_ret, trades, _periods_per_year(df["timestamp"]))
    assumptions = {
        "execution_model": EXECUTION_MODEL,
        "fee_bps": fee_bps,
        "slippage_bps": slippage_bps,
        "initial_equity": initial_equity,
        "bars": int(len(df)),
        "lookahead_checked": check_lookahead,
        "strategy": strategy.name,
    }
    log_event(logger, "backtest_complete", **{k: assumptions[k] for k in assumptions},
              total_return_pct=metrics["total_return_pct"])
    return BacktestResult(equity, strat_ret, pos, trades, metrics, assumptions)


def plot_equity(result: BacktestResult, path: str | Path, title: str = "Equity curve") -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 6), sharex=True,
                                   gridspec_kw={"height_ratios": [3, 1]})
    ax1.plot(result.equity.index, result.equity.values)
    ax1.set_title(title)
    ax1.set_ylabel("Equity")
    dd = (result.equity / result.equity.cummax() - 1) * 100
    ax2.fill_between(dd.index, dd.values, 0, color="tab:red", alpha=0.4)
    ax2.set_ylabel("Drawdown %")
    fig.tight_layout()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=100)
    plt.close(fig)
    return path
