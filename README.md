# Trading Automation Portfolio

Educational trading-automation building blocks:

- an **MT5/MQL5 Expert Advisor** with prop-firm style risk controls (uncompiled in this repo's CI)
- a **Python crypto toolkit** with ccxt connectors (Binance, Bybit, OKX), a risk manager, a vectorized backtester, a TradingView webhook, an optional MetaTrader 5 bridge, and trade-journal analytics

> **Disclaimer:** This repository is for education and demonstration. It is **not financial advice** and it does not claim that any strategy is profitable. Trading can lose money. Connectors default to **paper** mode. Use paper, demo, or testnet only.

## Purpose

This project demonstrates software-engineering practice around trading automation: safety defaults, risk checks, backtest integrity, tests, and documentation. It is not a live trading service.

## Architecture

See [`docs/architecture.md`](docs/architecture.md).

```mermaid
flowchart LR
    TV[TradingView alert] -->|JSON webhook| WH[FastAPI webhook]
    WH --> PE[PaperExecutor]
    PE --> RM[RiskManager]
    DATA[(OHLCV CSV / ccxt / MT5)] --> ST[Strategy interface]
    ST --> BT[Vectorized backtester]
    BT --> MET[Metrics + equity PNG]
```

## Implemented features

| Area | Where |
|---|---|
| MT5 EA with risk controls | `mql5/RangeBreakoutEA.mq5` (**NOT VERIFIED**: not compiled here) |
| Python risk manager | `tradebot.risk` plus executor cash/notional/halt checks |
| Paper execution | `tradebot.connectors.paper` |
| Multi-exchange market data | `tradebot.connectors.exchange`: paper by default, keys only from env vars |
| Backtesting | `tradebot.backtest`: shifted signals, costs, metrics, sampled lookahead checks |
| TradingView webhook | `tradebot.webhook`: shared secret, replay rejection, paper fills only |
| Python ↔ MT5 | `tradebot.mt5_bridge`: optional, Windows; orders require `TRADEBOT_ALLOW_MT5_ORDERS=1` |
| Journal stats | `tradebot.journal` |

## Repository layout

```
mql5/                    MT5 Expert Advisor + include (see mql5/README.md)
python/tradebot/         Python package
data/                    SYNTHETIC sample OHLCV + journal (not real prices)
scripts/                 generate data, run backtest, analyze journal
tests/                   offline pytest suite
docs/                    architecture, security, risk, backtesting, testing, verification
```

## Installation

Python 3.10+.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Unix:    source .venv/bin/activate
pip install -e ".[dev,exchange,webhook]"
```

Copy [`.env.example`](.env.example) if you need local environment variables. Never commit real credentials.

## Local development and testing

```bash
ruff check .
pytest -q
python scripts/run_backtest.py
python scripts/analyze_journal.py
```

Webhook (paper only):

```bash
# set TRADEBOT_WEBHOOK_SECRET first
uvicorn tradebot.webhook:app --port 8000
```

Example alert body:

```json
{"secret": "change-me", "symbol": "BTC/USDT", "side": "buy", "qty": 0.01, "price": 65000, "alert_id": "unique-id"}
```

Live ccxt clients require both `mode="live"` and `TRADEBOT_ALLOW_LIVE=1`. MT5 order placement requires `TRADEBOT_ALLOW_MT5_ORDERS=1` and a demo terminal.

## Safety limitations

- Paper trading is the default, not a guarantee that a modified caller cannot opt into live APIs.
- Webhook state and paper positions are in memory.
- The repository is **not production ready**.
- See [`docs/known-limitations.md`](docs/known-limitations.md) and [`docs/security-model.md`](docs/security-model.md).

## Backtesting methodology

Signals are shifted one bar. The model fills at the signal bar close and earns the next bar's close-to-close return. Fees and slippage are charged on turnover. Details: [`docs/backtesting-methodology.md`](docs/backtesting-methodology.md).

## Backtest results (bundled synthetic data)

These figures come from `python scripts/run_backtest.py` on `data/synthetic_btcusdt_1h.csv` with `EmaCrossStrategy(20, 50)`, long-only, 5 bps fee + 2 bps slippage per side. The file holds 3,000 hourly bars of **synthetic** prices from a seeded random walk. **These numbers say nothing about real-market performance.**

| Metric | Value |
|---|---|
| Total return | 59.14% |
| CAGR | 288.34% (annualized from ~4 months of synthetic bars, which makes it meaningless) |
| Max drawdown | -17.95% |
| Sharpe | 3.76 |
| Trades | 20 |
| Win rate | 35.0% |
| Profit factor | 3.12 |

![Equity curve](docs/equity_curve.png)

## Verification status

Independent command evidence is recorded in [`docs/verification-report.md`](docs/verification-report.md). MQL5 compilation is **NOT VERIFIED** in the available environment.

## Documentation

- [`docs/architecture.md`](docs/architecture.md)
- [`docs/security-model.md`](docs/security-model.md)
- [`docs/risk-management.md`](docs/risk-management.md)
- [`docs/backtesting-methodology.md`](docs/backtesting-methodology.md)
- [`docs/testing-strategy.md`](docs/testing-strategy.md)
- [`docs/known-limitations.md`](docs/known-limitations.md)
- [`docs/verification-report.md`](docs/verification-report.md)

## MQL5 EA

See [`mql5/README.md`](mql5/README.md). Compile and test on a demo account before any use. MetaEditor is not available in this verification environment.

## License

MIT
