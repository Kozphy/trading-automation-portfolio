# Verification report

Date: 2026-12-21  
Repository: `Kozphy/trading-automation-portfolio`  
Environment: Windows, project virtualenv `.venv`, CPython 3.14.6  
Scope: local inspection, fixes, tests, lint, dependency audit, and synthetic backtest  

This report distinguishes **VERIFIED**, **FAILED**, **NOT VERIFIED**, and **NOT APPLICABLE**. It does not claim production readiness or trading profitability.

## 1. Executive summary

The repository already contained a compact paper-trading toolkit, 26 passing offline tests, and a synthetic backtest whose published metrics matched a fresh run. Inspection also confirmed several safety and integrity defects: halted paper accounts could reverse into new exposure, duplicate webhooks stacked positions, paper buys could drive cash negative, non-finite quantities were accepted, and a strategy that read future closes was not rejected.

Those confirmed issues were patched. After the changes, the local suite reported **54 passed**, Ruff reported **All checks passed**, project-scoped `pip-audit` reported **No known vulnerabilities found**, and the synthetic backtest metrics were unchanged. MQL5 compilation remains **NOT VERIFIED**.

## 2. Initial audit findings

Baseline commands, before code changes, using the then-current interpreter (`Python 3.14.6`):

| Check | Result | Evidence |
|---|---|---|
| `python -m pytest -q` | VERIFIED pass | `26 passed in 2.38s` |
| `python -m ruff check .` | VERIFIED pass | `All checks passed!` |
| `python scripts/run_backtest.py` | VERIFIED | total return 59.142%, matching README |

### AUD-001
- Severity: P0
- Category: Execution safety / risk
- Affected files: `python/tradebot/connectors/paper.py`
- Evidence: With a long `0.1` and `daily_loss` halt, `place_order(..., "sell", 5.0, 20000)` filled and left position `-4.9`.
- Reproduction method: mark the long down so equity breaches the daily loss limit, then submit an oversized opposite-side order.
- Impact: Halt logic treated any opposite-side order as a reduce, so new reverse exposure could be opened while halted.
- Recommended correction: Allow only reducing or flattening orders while halted.
- Status after fix: VERIFIED corrected (`PermissionError: risk halt: daily_loss`, position remained `0.1`; flatten then succeeded).

### AUD-002
- Severity: P0
- Category: Execution safety / webhook replay
- Affected files: `python/tradebot/webhook.py`, `python/tradebot/connectors/paper.py`
- Evidence: Two identical valid webhook posts both returned 200; position moved from `0.01` to `0.02`.
- Reproduction method: POST the same JSON alert twice.
- Impact: Retries or captured alerts stacked paper exposure.
- Recommended correction: Reject duplicate payloads / `alert_id`s and support idempotent client order IDs.
- Status after fix: VERIFIED corrected (second identical post returned 409; position stayed `0.01`).

### AUD-003
- Severity: P0
- Category: Execution safety
- Affected files: `python/tradebot/mt5_bridge.py`
- Evidence: `market_order` called `mt5.order_send` with no environment interlock. README paper-default claim did not apply to this path.
- Reproduction method: source inspection. Runtime MT5 send was **NOT VERIFIED** because MetaTrader5 is not installed.
- Impact: A caller could submit a terminal order with no software opt-in.
- Recommended correction: Require `TRADEBOT_ALLOW_MT5_ORDERS=1`.
- Status after fix: VERIFIED default block (`PermissionError: MT5 order placement disabled...`). Actual `order_send` remains **NOT VERIFIED**.

### AUD-004
- Severity: P1
- Category: Risk / accounting
- Affected files: `python/tradebot/connectors/paper.py`
- Evidence: `PaperExecutor(cash=1000).place_order("BTC/USDT", "buy", 1.0, 50000)` filled and left cash `-49000.0`. `RiskConfig.max_position_notional_pct` was unused on the execution path.
- Impact: Paper accounting allowed unbounded leverage and negative cash.
- Status after fix: VERIFIED oversized buy rejected (`order exceeds max position notional` or `insufficient cash for paper buy`, depending on which constraint binds).

### AUD-005
- Severity: P1
- Category: Input validation
- Affected files: `python/tradebot/connectors/paper.py`, `python/tradebot/risk.py`, `python/tradebot/data.py`, `python/tradebot/webhook.py`
- Evidence: `qty=nan` and `qty=inf` were accepted by the paper executor; `position_size(-100, 100, 99)` returned `-1.0`; `load_ohlcv` accepted NaN closes.
- Status after fix: VERIFIED rejection of non-finite qty, non-positive equity, and invalid OHLCV rows in unit tests / reproduction.

### AUD-006
- Severity: P1
- Category: Backtesting integrity
- Affected files: `python/tradebot/backtest.py`
- Evidence: A strategy using `close.shift(-1)` produced win rate 100% and Sharpe 96.72 on a 10-bar synthetic sample. The one-bar shift did not stop future-row access.
- Impact: Lookahead strategies could report inflated synthetic metrics.
- Status after fix: VERIFIED `LookaheadError` for the peek-future strategy; `EmaCrossStrategy` passed the causal check.

### AUD-007
- Severity: P2
- Category: Documentation / methodology
- Affected files: `python/tradebot/backtest.py`, `README.md`
- Evidence: Docstring said “execute next bar,” while AlwaysLong equity equaled `close[-1]/close[0]`, i.e. a fill at the signal-bar close. On the bundled synthetic series, `open[t] == close[t-1]`, so next-open and close-fill coincide there.
- Status after fix: execution model is recorded on `BacktestResult.assumptions` and documented. Fill model itself was left unchanged so existing metrics stayed comparable.

### AUD-008
- Severity: P2
- Category: Testing / operations
- Affected files: `docs/`, `.github/workflows/ci.yml`
- Evidence: No architecture/security/risk/backtest methodology docs existed. CI ran tests and the demo backtest only.
- Status after fix: docs added; CI now also runs `pip-audit`. GitHub Actions execution of the updated workflow is **NOT VERIFIED** in this session.

### Not classified as confirmed defects
- `hmac.compare_digest` length mismatch returned 401, not 500. **NOT** a defect on this interpreter.
- Empty webhook secret failed closed with 401.
- ccxt default timeout was not independently measured here.
- MQL5 range-copy and partial-TP comment parsing were not executed.

## 3. Implemented changes

1. Paper executor: finite-input checks, cash check, notional cap, halt reduce-only behavior, kill switch, client-order idempotency, order IDs, structured logs.
2. Risk manager: config validation, finite equity checks, manual max-DD reset, notional helper, halt logs.
3. Webhook: header or body secret, constant-time compare, payload-size limit, finite qty/price, optional timestamp skew check, duplicate `alert_id` / fingerprint rejection, sanitized 422 bodies.
4. Backtester: input validation, sampled lookahead detection, recorded execution assumptions.
5. Data loader: finite OHLC checks, OHLC consistency, duplicate timestamp rejection.
6. MT5 bridge: order placement opt-in flag.
7. Journal: empty-journal profit factor `0.0` instead of `inf`.
8. Tests, docs, README, CI dependency audit, `.env.example`.

Trading signal logic in `EmaCrossStrategy` was not changed to improve reported performance. Synthetic metrics after the backtester validation changes remained 59.142% total return.

## 4. Files modified

Modified:
- `.github/workflows/ci.yml`
- `README.md`
- `docs/equity_curve.png` (regenerated by the unchanged-metric demo run)
- `pyproject.toml`
- `python/tradebot/backtest.py`
- `python/tradebot/connectors/paper.py`
- `python/tradebot/data.py`
- `python/tradebot/journal.py`
- `python/tradebot/mt5_bridge.py`
- `python/tradebot/risk.py`
- `python/tradebot/webhook.py`
- `scripts/run_backtest.py`
- `tests/test_backtest.py`
- `tests/test_connectors.py`
- `tests/test_data.py`
- `tests/test_journal_mt5.py`
- `tests/test_risk.py`
- `tests/test_webhook.py`

Added:
- `.env.example`
- `docs/architecture.md`
- `docs/backtesting-methodology.md`
- `docs/known-limitations.md`
- `docs/risk-management.md`
- `docs/security-model.md`
- `docs/testing-strategy.md`
- `docs/verification-report.md`
- `python/tradebot/logging_utils.py`
- `tests/test_execution_safety.py`
- `tests/test_logging_utils.py`

## 5. Tests added

New or expanded tests cover invalid inputs, cash and notional rejection, halt flatten vs reverse, kill switch, idempotent client IDs, webhook auth/replay/timestamp/payload handling, causal vs peek-future backtests, fee math, deterministic reruns, OHLCV validation, empty-journal profit factor, MT5 order opt-in, and log redaction.

Initial suite: 26 tests. Final suite: 54 tests.

## 6. Verification commands

Executed from the repository root with `.venv\Scripts\python.exe`:

```text
.\.venv\Scripts\python.exe -m pytest -q --tb=short
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pip_audit
.\.venv\Scripts\python.exe scripts/run_backtest.py --out docs/equity_curve.png
```

Additional reproduction script: duplicate webhook, halt reverse, cash/notional, non-finite qty, peek-future strategy, paper default, live opt-in, MT5 order opt-in.

## 7. Actual test results

### pytest
- Command: `.\.venv\Scripts\python.exe -m pytest -q --tb=short`
- Result: **VERIFIED pass**
- Output: `54 passed, 1 warning in 2.08s`
- Warning: Starlette/FastAPI `TestClient` deprecation about `httpx` vs `httpx2`. Tests still passed.

### Ruff
- Command: `.\.venv\Scripts\python.exe -m ruff check .`
- Result: **VERIFIED pass**
- Output: `All checks passed!`

### pip-audit
- First project venv audit, pip 26.1.2: **FAILED** with `Found 2 known vulnerabilities in 1 package` (`pip` `PYSEC-2026-3721`, fix 26.2).
- After `python -m pip install --upgrade pip` to 26.3.1: **VERIFIED pass**
- Output: `No known vulnerabilities found`
- A global-interpreter audit was discarded as out of scope because it included unrelated packages.

### Synthetic backtest
- Command: `.\.venv\Scripts\python.exe scripts/run_backtest.py --out docs/equity_curve.png`
- Result: **VERIFIED** pipeline run
- Output metrics: total_return_pct 59.142, cagr_pct 288.34, max_drawdown_pct -17.952, sharpe 3.763, num_trades 20, win_rate_pct 35.0, profit_factor 3.12
- These figures are from **synthetic** data.

### Safety reproductions after fixes
- Duplicate webhook: first 200, second 409, position `0.01` — **VERIFIED**
- Halted reverse sell: `PermissionError: risk halt: daily_loss`, position remained `0.1` — **VERIFIED**
- Flatten while halted: position `0.0` — **VERIFIED**
- Non-finite qty: `ValueError` — **VERIFIED**
- Peek-future strategy: `LookaheadError` — **VERIFIED**
- Default exchange mode `paper`; live mode without opt-in raised `PermissionError` — **VERIFIED**
- MT5 `market_order` without opt-in raised `PermissionError` — **VERIFIED**
- Isolated cash check: `PermissionError: insufficient cash for paper buy` — **VERIFIED**

## 8. Security improvements

- Webhook secret comparison uses `hmac.compare_digest`
- Optional `X-Tradebot-Secret` header
- Replay rejection for duplicate alerts
- Optional timestamp skew check
- 16 KiB content-length limit
- Auth failures return a generic 401
- MT5 orders disabled by default
- Live ccxt mode still requires `TRADEBOT_ALLOW_LIVE=1`
- Log redaction helper for credential-like keys
- `.env.example` contains placeholders only

No real API keys were added to tests or source.

## 9. Remaining risks

- In-memory paper, replay, and kill-switch state
- Webhook quantity is caller-supplied
- Sampled lookahead detection is incomplete by construction
- Close-fill backtest model remains optimistic versus next-open fills on gapped data
- Opt-in flags can still enable live ccxt clients or MT5 orders
- FastAPI TestClient deprecation warning
- GitHub Actions has not been re-run on these uncommitted changes

## 10. Unverified functionality

| Item | Status | Limitation |
|---|---|---|
| MQL5 compile of `RangeBreakoutEA.mq5` and `SwingFib.mqh` | NOT VERIFIED | `metaeditor64.exe` not found under Program Files; MetaQuotes AppData folder absent |
| MT5 `initialize` / `copy_rates_from_pos` / `order_send` | NOT VERIFIED | MetaTrader5 package/terminal not available |
| Live or testnet exchange order placement | NOT APPLICABLE | Intentionally not executed; no real orders submitted |
| ccxt `fetch_ohlcv_df` against a live API | NOT VERIFIED | Offline verification only |
| Updated GitHub Actions workflow on GitHub | NOT VERIFIED | Changes were not committed or pushed |
| TLS / internet exposure of the webhook | NOT VERIFIED | Local TestClient only |

## 11. Recommended future improvements

1. Persist paper orders and webhook idempotency keys if the process must survive restarts.
2. Drive webhook size from `RiskManager.position_size` instead of trusting alert quantity.
3. Add an optional next-open execution model and keep close-fill as a documented alternative.
4. Compile and Strategy-Test the MQL5 EA in MetaEditor, then record compiler output.
5. Add offline mocks for ccxt network failures and timeouts.
6. Pin CI dependency hashes if stricter supply-chain control is required.

## Safety invariants checked

- Paper remains the default exchange mode — **VERIFIED**
- Live ccxt creation blocked without `TRADEBOT_ALLOW_LIVE=1` — **VERIFIED**
- MT5 orders blocked without `TRADEBOT_ALLOW_MT5_ORDERS=1` — **VERIFIED**
- No real orders submitted during this work — **VERIFIED**
- README still labels bundled data synthetic — **VERIFIED**
- Production readiness — **NOT** claimed
