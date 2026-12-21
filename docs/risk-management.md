# Risk management

Risk controls exist in two places: the Python `RiskManager` / `PaperExecutor`, and the uncompiled MQL5 EA.

## Python controls

`RiskConfig` defaults:

- `risk_per_trade_pct = 1.0`
- `daily_loss_limit_pct = 4.0`
- `max_drawdown_pct = 10.0`
- `max_position_notional_pct = 100.0`

`RiskManager.update_equity`:

- Daily loss halt resets on the next calendar day
- Max drawdown halt stays until `reset_max_drawdown_halt()`
- Non-finite equity is rejected

`PaperExecutor.place_order`:

- Rejects non-finite or non-positive qty/price and empty symbols
- Marks the symbol, then updates risk from marked equity
- While halted or kill-switched, only reducing/flattening orders are accepted
- A reverse through flat is treated as new risk and is rejected while halted
- Increasing exposure must respect the notional cap
- Buys must have enough cash for notional plus fee
- `client_order_id` makes retries idempotent

`position_size` remains available for stop-based sizing. The webhook currently uses the quantity supplied in the alert, then applies executor-level cash, notional, and halt checks.

## Failure behavior

- Risk halt -> HTTP 423 from the webhook
- Kill switch -> new risk rejected until `release_kill_switch()`
- Invalid size -> `ValueError` / HTTP 422 or 400

## MQL5 EA

`mql5/RangeBreakoutEA.mq5` implements percent-risk lots, a daily loss guard, and a max-drawdown guard. Those MQL5 paths are **NOT VERIFIED** in this environment because MetaEditor is not available.

## Limitations

- Paper fills are immediate and complete; there is no partial-fill model
- There is no persistent risk state across process restarts
- The backtester does not apply `RiskManager`
- Passing unit tests is not evidence that a live account would respect prop-firm rules
