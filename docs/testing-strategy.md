# Testing strategy

## Goals

Tests target safety, accounting, and backtest integrity rather than maximizing count.

## How to run

```bash
pip install -e ".[dev,exchange,webhook]"
ruff check .
pytest -q
```

The suite is offline. Exchange tests that need ccxt skip if the extra is missing. MT5 tests do not require a terminal.

## What is covered

| Area | Examples |
|---|---|
| Risk | sizing, notional cap, daily halt/reset, permanent max DD, invalid config |
| Paper execution | round trip, cash check, halt flatten vs reverse, kill switch, idempotent client IDs |
| Webhook | auth, header secret, validation, replay, stale timestamp, halt 423 |
| Backtest | causal EMA, lookahead rejection, fee math, determinism, invalid inputs |
| Data | synthetic determinism, OHLC sanity, NaN/duplicate rejection |
| Connectors | paper default, live opt-in, env credentials |
| MT5 | import guard, order opt-in default |
| Logging | secret redaction |

## What is not covered

- Live exchange order placement
- Network failure injection against real APIs
- MT5 terminal integration
- MQL5 compilation or Strategy Tester runs
- Browser/UI flows (this repo has no web UI beyond the webhook)

## CI

GitHub Actions runs Ruff, pytest on Python 3.10 and 3.12, the synthetic backtest script, and `pip-audit`. CI does not compile MQL5.
