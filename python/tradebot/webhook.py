"""FastAPI TradingView webhook receiver -> PaperExecutor.

TradingView alert message (JSON) example:
  {"secret": "...", "symbol": "BTC/USDT", "side": "buy", "qty": 0.01, "price": 65000,
   "alert_id": "unique-id"}
Secret is read from env TRADEBOT_WEBHOOK_SECRET. Run:
  uvicorn tradebot.webhook:app --port 8000
"""

from __future__ import annotations

import hashlib
import hmac
import math
import os
import time
from collections.abc import Callable

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from .connectors.paper import PaperExecutor
from .logging_utils import get_logger, log_event

logger = get_logger("tradebot.webhook")

MAX_PAYLOAD_BYTES = 16_384
REPLAY_WINDOW_SECONDS = 60.0
TIMESTAMP_MAX_SKEW_SECONDS = 300.0


class TVAlert(BaseModel):
    secret: str | None = None
    symbol: str = Field(min_length=1, max_length=64)
    side: str = Field(pattern="^(buy|sell|BUY|SELL)$")
    qty: float = Field(gt=0)
    price: float = Field(gt=0)
    alert_id: str | None = Field(default=None, min_length=1, max_length=128)
    timestamp: float | None = None

    @field_validator("qty", "price", "timestamp")
    @classmethod
    def _finite_number(cls, value: float | None) -> float | None:
        if value is None:
            return value
        if not math.isfinite(value):
            raise ValueError("must be a finite number")
        return value


def _secrets_match(provided: str | None, expected: str) -> bool:
    if not expected or not provided:
        return False
    provided_b = provided.encode("utf-8")
    expected_b = expected.encode("utf-8")
    if len(provided_b) != len(expected_b):
        hmac.compare_digest(expected_b, expected_b)
        return False
    return hmac.compare_digest(provided_b, expected_b)


def _fingerprint(alert: TVAlert) -> str:
    raw = f"{alert.symbol}|{alert.side.lower()}|{alert.qty}|{alert.price}|{alert.alert_id or ''}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _sanitize_non_finite(value):
    if isinstance(value, float) and not math.isfinite(value):
        return "non-finite"
    if isinstance(value, dict):
        return {k: _sanitize_non_finite(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_sanitize_non_finite(v) for v in value]
    return value


def create_app(
    executor: PaperExecutor | None = None,
    secret: str | None = None,
    clock: Callable[[], float] | None = None,
) -> FastAPI:
    app = FastAPI(title="tradebot TradingView webhook (paper)")
    app.state.executor = executor or PaperExecutor()
    expected = secret if secret is not None else os.getenv("TRADEBOT_WEBHOOK_SECRET", "")
    app.state.seen_alert_ids = {}
    app.state.seen_fingerprints = {}
    now = clock or time.time

    @app.middleware("http")
    async def limit_payload_size(request: Request, call_next):
        length = request.headers.get("content-length")
        if length is not None:
            try:
                size = int(length)
            except ValueError:
                return JSONResponse({"detail": "invalid content-length"}, status_code=400)
            if size > MAX_PAYLOAD_BYTES:
                return JSONResponse({"detail": "payload too large"}, status_code=413)
        return await call_next(request)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        detail = _sanitize_non_finite(jsonable_encoder(exc.errors()))
        return JSONResponse(status_code=422, content={"detail": detail})

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "mode": "paper"}

    @app.post("/webhook/tradingview")
    def tradingview(alert: TVAlert, request: Request) -> dict:
        header_secret = request.headers.get("x-tradebot-secret")
        provided = header_secret if header_secret is not None else alert.secret
        if not _secrets_match(provided, expected):
            log_event(logger, "webhook_auth_failed")
            raise HTTPException(status_code=401, detail="invalid secret")

        if alert.timestamp is not None:
            skew = abs(now() - float(alert.timestamp))
            if skew > TIMESTAMP_MAX_SKEW_SECONDS:
                raise HTTPException(status_code=401, detail="stale or skewed timestamp")

        ts_now = now()
        if alert.alert_id:
            previous = app.state.seen_alert_ids.get(alert.alert_id)
            if previous is not None:
                raise HTTPException(status_code=409, detail="duplicate alert_id")
        fingerprint = _fingerprint(alert)
        last_seen = app.state.seen_fingerprints.get(fingerprint)
        if last_seen is not None and ts_now - last_seen < REPLAY_WINDOW_SECONDS:
            raise HTTPException(status_code=409, detail="duplicate alert")

        ex: PaperExecutor = app.state.executor
        try:
            order = ex.place_order(
                alert.symbol,
                alert.side,
                alert.qty,
                alert.price,
                client_order_id=alert.alert_id,
            )
        except PermissionError as e:
            raise HTTPException(status_code=423, detail=str(e)) from e
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e

        if alert.alert_id:
            app.state.seen_alert_ids[alert.alert_id] = ts_now
        app.state.seen_fingerprints[fingerprint] = ts_now
        log_event(
            logger,
            "webhook_filled",
            order_id=order.order_id,
            symbol=order.symbol,
            side=order.side,
            qty=order.qty,
        )
        return {
            "status": "filled",
            "order_id": order.order_id,
            "symbol": order.symbol,
            "side": order.side,
            "qty": order.qty,
            "price": order.price,
            "position": ex.positions[order.symbol],
            "equity": ex.equity(),
        }

    return app


app = create_app()
