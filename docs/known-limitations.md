# Known limitations

## Safety and execution

- The project defaults to paper trading, but a user can still opt into live ccxt clients or MT5 orders with environment flags.
- Paper state, webhook replay caches, and kill-switch state are in memory and disappear on restart.
- Paper fills are all-or-nothing. Partial fills, rejects, and exchange disconnects are not simulated.
- The webhook trusts the caller-supplied quantity after cash, notional, and halt checks. It does not compute size from `RiskManager.position_size`.
- There is no distributed lock or durable idempotency store.

## Backtesting

- Fills are modeled at the signal bar close after a one-bar shift.
- The default demo has no out-of-sample split.
- Synthetic results are not market evidence.
- Sampled lookahead checks can miss a strategy that cheats only on unchecked bars.

## Data and connectors

- `fetch_ohlcv_df` performs a live network call and is not covered by the offline suite.
- ccxt behavior depends on the installed ccxt version and exchange APIs.
- CSV validation rejects NaNs and duplicate timestamps; it does not detect survivorship bias or bad vendor adjustments.

## MQL5

- EA sources have **not been compiled** in this verification environment.
- Session hours use broker server time.
- Strategy Tester results are not part of this repository's verified evidence.

## Operations

- Logging is local stdlib logging, not a hosted monitoring stack.
- There is no high-availability process manager, database, or order journal on disk.
- This repository is not production ready.
