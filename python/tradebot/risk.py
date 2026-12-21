"""Risk manager: position sizing by % risk, daily loss limit, max drawdown guard."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date

from .logging_utils import get_logger, log_event

logger = get_logger("tradebot.risk")


def _finite(value: float, name: str) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    return float(value)


@dataclass
class RiskConfig:
    risk_per_trade_pct: float = 1.0      # % of equity risked per trade
    daily_loss_limit_pct: float = 4.0    # prop-firm style daily loss cap
    max_drawdown_pct: float = 10.0       # trailing max drawdown from peak equity
    max_position_notional_pct: float = 100.0  # cap notional as % of equity (leverage cap)

    def __post_init__(self) -> None:
        self.risk_per_trade_pct = _finite(self.risk_per_trade_pct, "risk_per_trade_pct")
        self.daily_loss_limit_pct = _finite(self.daily_loss_limit_pct, "daily_loss_limit_pct")
        self.max_drawdown_pct = _finite(self.max_drawdown_pct, "max_drawdown_pct")
        self.max_position_notional_pct = _finite(
            self.max_position_notional_pct, "max_position_notional_pct"
        )
        if not 0 < self.risk_per_trade_pct <= 100:
            raise ValueError("risk_per_trade_pct must be in (0, 100]")
        if not 0 < self.daily_loss_limit_pct <= 100:
            raise ValueError("daily_loss_limit_pct must be in (0, 100]")
        if not 0 < self.max_drawdown_pct <= 100:
            raise ValueError("max_drawdown_pct must be in (0, 100]")
        if self.max_position_notional_pct <= 0:
            raise ValueError("max_position_notional_pct must be positive")


@dataclass
class RiskManager:
    config: RiskConfig = field(default_factory=RiskConfig)
    peak_equity: float = 0.0
    day_start_equity: float = 0.0
    current_day: date | None = None
    halted_reason: str | None = None
    _last_equity: float = field(default=0.0, repr=False)

    def update_equity(self, equity: float, today: date) -> None:
        equity = _finite(equity, "equity")
        self._last_equity = equity
        previous = self.halted_reason
        if self.current_day != today:
            self.current_day = today
            self.day_start_equity = equity
            if self.halted_reason == "daily_loss":
                self.halted_reason = None  # daily halt resets next day
        self.peak_equity = max(self.peak_equity, equity)
        if self.peak_equity > 0:
            dd = (self.peak_equity - equity) / self.peak_equity * 100
            if dd >= self.config.max_drawdown_pct:
                self.halted_reason = "max_drawdown"  # permanent until manual reset
        if self.day_start_equity > 0 and self.halted_reason != "max_drawdown":
            day_loss = (self.day_start_equity - equity) / self.day_start_equity * 100
            if day_loss >= self.config.daily_loss_limit_pct:
                self.halted_reason = "daily_loss"
        if self.halted_reason != previous:
            log_event(
                logger,
                "risk_state_change",
                previous=previous,
                halted_reason=self.halted_reason,
                equity=equity,
                peak_equity=self.peak_equity,
                day_start_equity=self.day_start_equity,
            )

    @property
    def can_trade(self) -> bool:
        return self.halted_reason is None

    def reset_max_drawdown_halt(self, current_equity: float | None = None) -> None:
        """Manual reset after a max-drawdown halt. Daily-loss halts expire on the next day."""
        baseline = (
            _finite(current_equity, "current_equity")
            if current_equity is not None
            else self._last_equity
        )
        if self.halted_reason == "max_drawdown":
            self.peak_equity = max(0.0, baseline)
            self.halted_reason = None
            log_event(
                logger,
                "risk_manual_reset",
                halted_reason=None,
                peak_equity=self.peak_equity,
            )

    def position_size(self, equity: float, entry: float, stop: float) -> float:
        """Units to buy/sell so that hitting `stop` loses risk_per_trade_pct of equity."""
        if not self.can_trade:
            return 0.0
        equity = _finite(equity, "equity")
        entry = _finite(entry, "entry")
        stop = _finite(stop, "stop")
        if equity <= 0:
            raise ValueError("equity must be positive")
        per_unit_risk = abs(entry - stop)
        if per_unit_risk <= 0 or entry <= 0:
            raise ValueError("entry and stop must differ and be positive")
        qty = equity * self.config.risk_per_trade_pct / 100 / per_unit_risk
        max_qty = equity * self.config.max_position_notional_pct / 100 / entry
        sized = min(qty, max_qty)
        log_event(
            logger,
            "risk_position_size",
            equity=equity,
            entry=entry,
            stop=stop,
            qty=sized,
        )
        return sized

    def max_notional(self, equity: float) -> float:
        equity = _finite(equity, "equity")
        if equity <= 0:
            return 0.0
        return equity * self.config.max_position_notional_pct / 100
