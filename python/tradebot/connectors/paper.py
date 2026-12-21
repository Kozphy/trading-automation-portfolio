"""In-memory paper executor: simulated fills, positions, PnL, risk checks."""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from ..logging_utils import get_logger, log_event
from ..risk import RiskManager

logger = get_logger("tradebot.paper")


def _finite_positive(value: float, name: str) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    if value <= 0:
        raise ValueError(f"{name} must be positive")
    return float(value)


@dataclass
class Order:
    symbol: str
    side: str  # "buy" | "sell"
    qty: float
    price: float
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    fee: float = 0.0
    order_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    client_order_id: str | None = None


@dataclass
class PaperExecutor:
    cash: float = 10_000.0
    fee_bps: float = 5.0
    risk: RiskManager = field(default_factory=RiskManager)
    positions: dict[str, float] = field(default_factory=dict)
    avg_price: dict[str, float] = field(default_factory=dict)
    last_price: dict[str, float] = field(default_factory=dict)
    orders: list[Order] = field(default_factory=list)
    realized_pnl: float = 0.0
    kill_switch: bool = False
    _orders_by_client_id: dict[str, Order] = field(default_factory=dict, repr=False)

    def equity(self) -> float:
        marked = 0.0
        for symbol, qty in self.positions.items():
            marked += qty * self.last_price.get(symbol, 0.0)
        return self.cash + marked

    def engage_kill_switch(self, reason: str = "manual") -> None:
        self.kill_switch = True
        log_event(logger, "kill_switch_engaged", reason=reason, equity=self.equity())

    def release_kill_switch(self) -> None:
        self.kill_switch = False
        log_event(logger, "kill_switch_released", equity=self.equity())

    def place_order(
        self,
        symbol: str,
        side: str,
        qty: float,
        price: float,
        client_order_id: str | None = None,
    ) -> Order:
        if not isinstance(symbol, str) or not symbol.strip():
            raise ValueError("symbol must be a non-empty string")
        symbol = symbol.strip()
        side = side.lower()
        if side not in {"buy", "sell"}:
            raise ValueError("side must be buy or sell")
        qty = _finite_positive(qty, "qty")
        price = _finite_positive(price, "price")
        if not math.isfinite(self.fee_bps) or self.fee_bps < 0:
            raise ValueError("fee_bps must be a finite non-negative number")

        if client_order_id:
            existing = self._orders_by_client_id.get(client_order_id)
            if existing is not None:
                if (
                    existing.symbol != symbol
                    or existing.side != side
                    or existing.qty != qty
                    or existing.price != price
                ):
                    log_event(
                        logger,
                        "order_rejected",
                        reason="client_order_id_conflict",
                        client_order_id=client_order_id,
                        symbol=symbol,
                        side=side,
                        qty=qty,
                        price=price,
                    )
                    raise ValueError(
                        f"client_order_id {client_order_id!r} already used with different order"
                    )
                log_event(
                    logger,
                    "order_idempotent_replay",
                    client_order_id=client_order_id,
                    order_id=existing.order_id,
                )
                return existing

        self.last_price[symbol] = price
        equity = self.equity()
        self.risk.update_equity(equity, datetime.now(timezone.utc).date())
        cur = self.positions.get(symbol, 0.0)
        signed = qty if side == "buy" else -qty
        new = cur + signed
        closes_existing = cur != 0 and (cur > 0) != (signed > 0)
        reducing = closes_existing and abs(signed) <= abs(cur)

        halted = self.kill_switch or not self.risk.can_trade
        if halted and not reducing:
            reason = "kill_switch" if self.kill_switch else self.risk.halted_reason
            log_event(
                logger,
                "order_rejected",
                reason=reason,
                symbol=symbol,
                side=side,
                qty=qty,
            )
            raise PermissionError(f"risk halt: {reason}")

        fee = qty * price * self.fee_bps / 10_000
        notional = abs(new) * price
        if not reducing:
            if equity <= 0:
                raise PermissionError("risk halt: non_positive_equity")
            max_notional = self.risk.max_notional(equity)
            if notional > max_notional + 1e-9:
                log_event(
                    logger,
                    "order_rejected",
                    reason="max_position_notional",
                    symbol=symbol,
                    notional=notional,
                    max_notional=max_notional,
                )
                raise PermissionError("order exceeds max position notional")
        if side == "buy" and self.cash + 1e-9 < qty * price + fee:
            log_event(
                logger,
                "order_rejected",
                reason="insufficient_cash",
                symbol=symbol,
                cash=self.cash,
                required=qty * price + fee,
            )
            raise PermissionError("insufficient cash for paper buy")

        if closes_existing:
            closed = min(abs(signed), abs(cur))
            self.realized_pnl += closed * (price - self.avg_price[symbol]) * (1 if cur > 0 else -1)
        if new == 0:
            self.avg_price.pop(symbol, None)
        elif cur == 0 or (cur > 0) != (new > 0):
            self.avg_price[symbol] = price
        elif not closes_existing:
            self.avg_price[symbol] = (self.avg_price[symbol] * abs(cur) + price * qty) / abs(new)
        self.positions[symbol] = new
        self.cash -= signed * price + fee
        self.realized_pnl -= fee
        order = Order(symbol, side, qty, price, fee=fee, client_order_id=client_order_id)
        self.orders.append(order)
        if client_order_id:
            self._orders_by_client_id[client_order_id] = order
        log_event(
            logger,
            "order_filled",
            order_id=order.order_id,
            client_order_id=client_order_id,
            symbol=symbol,
            side=side,
            qty=qty,
            price=price,
            fee=fee,
            position=new,
            equity=self.equity(),
        )
        return order
