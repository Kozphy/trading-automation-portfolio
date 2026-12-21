# Security model

This document describes the controls that exist in the current code. It is not a penetration-test report.

## Trust boundaries

- The TradingView webhook is a local demo HTTP service. Anyone who can reach it and knows the shared secret can submit paper orders.
- Exchange API keys are read from environment variables only when `mode` is `testnet` or `live`.
- Live ccxt client creation requires `TRADEBOT_ALLOW_LIVE=1`.
- MT5 `market_order` requires `TRADEBOT_ALLOW_MT5_ORDERS=1`.

## Webhook controls

| Control | Implementation |
|---|---|
| Shared secret | Body `secret` or `X-Tradebot-Secret` header |
| Comparison | `hmac.compare_digest` on UTF-8 bytes; length mismatch returns 401 |
| Empty secret | Requests fail closed with 401 |
| Payload size | Reject `Content-Length` above 16 KiB |
| Schema | Pydantic validation for side, qty, price, symbol length |
| Finite numbers | qty/price/timestamp must be finite |
| Replay | Duplicate `alert_id` rejected; identical payloads rejected for 60 seconds |
| Optional timestamp | If present, skew above 300 seconds is rejected |
| Auth failure body | Generic `invalid secret` |
| Execution | Paper executor only |

The shared secret in the JSON body is a TradingView compatibility choice. Prefer HTTPS and a unique `alert_id` in any non-local deployment. This repository does not provide TLS termination.

## Credential handling

- Do not put API keys in source, tests, or committed `.env` files.
- `.gitignore` excludes `.env`.
- Tests use explicit dummy secrets such as `s3cret`.
- Structured logs redact keys matching secret/password/api key/token patterns.

## What is out of scope

- Mutual TLS, OAuth, or per-user accounts
- Durable replay caches across process restarts
- Exchange-side withdrawal permissions
- Compiled MQL5 runtime security

## Residual risk

A leaked webhook secret allows paper-order injection against a reachable process. Rotate `TRADEBOT_WEBHOOK_SECRET` if it is exposed. Process restart clears the in-memory replay cache.
