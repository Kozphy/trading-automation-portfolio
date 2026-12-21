# Backtesting methodology

## Data

Bundled files under `data/` are **synthetic**:

- `synthetic_btcusdt_1h.csv` is a seeded random walk from `scripts/generate_sample_data.py`
- `synthetic_trade_journal.csv` is a seeded random journal

These files are not historical market prices. Metrics computed on them only show that the pipeline runs.

On this synthetic series, `open[t] == close[t-1]` by construction.

## Signal timing and execution

1. A strategy may use bars `0..t` when emitting the signal for bar `t`.
2. `run_backtest` shifts signals by one bar.
3. The position earns the close-to-close return of the next bar.
4. That is modeled as a fill at the signal bar close, not as a next-bar open fill.

`BacktestResult.assumptions["execution_model"]` records:

`signal_at_close_t__fill_at_close_t__earn_close_to_close_t_plus_1`

## Lookahead checks

By default, `run_backtest(..., check_lookahead=True)` compares sampled full-sample signals with signals recomputed on truncated history. If a strategy changes its bar-`t` signal after future rows appear, the run raises `LookaheadError`.

The included `EmaCrossStrategy` is tested as causal. A deliberate peek-future strategy is tested as rejected.

This check is sampled, not a proof over every possible strategy implementation.

## Costs

On each absolute position change, the backtester deducts:

`(fee_bps + slippage_bps) / 10_000 * turnover`

A flip from `+1` to `-1` has turnover `2` and is charged twice. Default demo costs are 5 bps fee + 2 bps slippage per side.

Costs are proportional and do not model spread, borrow, funding, latency, or partial fills.

## Metrics

Computed by `compute_metrics`:

- total return, CAGR, max drawdown, Sharpe, trade count, win rate, profit factor

Sharpe uses the sample standard deviation of bar returns and annualizes with the median timestamp delta. CAGR on a few months of synthetic bars is not a meaningful performance statistic.

## Reproducibility

- Synthetic generation is seed-deterministic
- Repeated `run_backtest` calls on the same inputs are tested for identical equity and metrics
- There is no walk-forward or out-of-sample split in the default demo script

## What backtests here do not show

- Real-market profitability
- Live execution quality
- Capacity or market impact
- Robustness across instruments or regimes
