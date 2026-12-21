# Architecture

This repository is an educational trading-automation toolkit. It is not a production trading system and it is not a profitability claim.

## Components

| Module | Responsibility |
|---|---|
| `tradebot.data` | Load OHLCV CSV files and generate deterministic **synthetic** bars |
| `tradebot.strategies` | Causal signal interface and an EMA crossover example |
| `tradebot.backtest` | Vectorized backtest, metrics, lookahead checks, equity plot |
| `tradebot.risk` | Position sizing, daily loss halt, max drawdown halt, notional cap |
| `tradebot.connectors.paper` | In-memory paper fills, cash, positions, idempotent client order IDs |
| `tradebot.connectors.exchange` | ccxt factory: paper by default, testnet optional, live opt-in |
| `tradebot.webhook` | FastAPI TradingView receiver that only talks to `PaperExecutor` |
| `tradebot.mt5_bridge` | Optional MetaTrader 5 helpers; order placement is opt-in |
| `tradebot.journal` | Offline journal statistics and an LLM-ready prompt (no API calls) |
| `mql5/` | Uncompiled Expert Advisor sources for MetaTrader 5 |

## Runtime paths

```mermaid
flowchart LR
    TV[TradingView alert] --> WH[webhook]
    WH --> PE[PaperExecutor]
    PE --> RM[RiskManager]
    CSV[OHLCV CSV] --> ST[Strategy]
    ST --> BT[Backtester]
    BT --> MET[Metrics]
```

The webhook never constructs a live exchange client. `create_exchange(..., mode="paper")` returns a public market-data client with no API keys.

## Configuration

- Python package metadata: `pyproject.toml`
- Risk defaults: `RiskConfig`
- Exchange mode: `ExchangeConfig.mode` (`paper` default)
- Secrets: environment variables only (see `.env.example`)

## Design constraints

- Prefer small modules over a rewrite
- Keep live-order paths behind explicit opt-in flags
- Keep demos offline with synthetic data
- Do not treat this layout as evidence of production readiness
