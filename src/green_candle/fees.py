"""Exact fee arithmetic, in Decimal, from dated schedules.

Standard fees and promotions are separate rows, and promotions must be asked for by name.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_EVEN, Decimal
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator, model_validator

from green_candle.config import PROJECT_ROOT, read_toml
from green_candle.errors import ConfigError, InvalidRecord
from green_candle.timeutil import ensure_utc, parse_utc

ZERO = Decimal(0)
ONE = Decimal(1)
CENT = Decimal("0.01")
MICRO = Decimal("0.000001")

Role = Literal["maker", "taker"]
Kind = Literal["standard", "promotion"]
Rounding = Literal["order_cent_half_even", "kalshi_balance_cent", "kalshi_balance_centicent"]


class FeeSchedule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    fee_id: str
    exchange_id: str
    channel: Literal["api", "app"]
    liquidity_role: Role
    kind: Kind
    coefficient: Decimal
    rebate_fraction: Decimal = ZERO
    rounding: Rounding
    valid_from: datetime
    valid_to: datetime | None = None
    label: Literal["VERIFIED", "PARTIALLY VERIFIED", "ASSUMPTION"]
    source_url: str

    @field_validator("coefficient", "rebate_fraction", mode="before")
    @classmethod
    def _no_floats(cls, value: object) -> object:
        if isinstance(value, float):
            raise ValueError("write fee numbers as text, not floats")
        return value

    @field_validator("valid_from", "valid_to", mode="before")
    @classmethod
    def _utc(cls, value: object) -> object:
        return parse_utc(value) if isinstance(value, str) else value

    @model_validator(mode="after")
    def _sane(self) -> FeeSchedule:
        if self.coefficient < 0 or not ZERO <= self.rebate_fraction <= ONE:
            raise ValueError("coefficient or rebate_fraction is out of range")
        if self.kind == "standard" and self.rebate_fraction != 0:
            raise ValueError("a temporary rebate must be recorded as a promotion")
        if self.kind == "promotion" and self.valid_to is None:
            raise ValueError("a promotion needs an end date")
        if self.valid_to is not None and self.valid_to <= self.valid_from:
            raise ValueError("valid_to is not after valid_from")
        return self


@dataclass(frozen=True)
class Fill:
    price: Decimal
    contracts: Decimal

    def __post_init__(self) -> None:
        for value in (self.price, self.contracts):
            if not isinstance(value, Decimal) or not value.is_finite():
                raise InvalidRecord("prices and sizes must be finite Decimals")
        if not ZERO <= self.price <= ONE:
            raise InvalidRecord(f"price is outside 0 to 1: {self.price}")
        if self.contracts <= 0:
            raise InvalidRecord(f"size is not positive: {self.contracts}")


def model_fee(coefficient: Decimal, fill: Fill) -> Decimal:
    """The unrounded fee."""
    return coefficient * fill.contracts * fill.price * (ONE - fill.price)


def _cent_half_even(schedule: FeeSchedule, fills: Sequence[Fill]) -> list[Decimal]:
    # Polymarket US: round each fill to the cent, half to even. The order's running total may
    # not pass the rounded running total of exact fees. Adjustments only ever reduce a charge.
    charged, exact, result = ZERO, ZERO, []
    for fill in fills:
        fee = model_fee(schedule.coefficient, fill)
        exact += fee
        ceiling = exact.quantize(CENT, ROUND_HALF_EVEN) - charged
        amount = max(ZERO, min(fee.quantize(CENT, ROUND_HALF_EVEN), ceiling))
        charged += amount
        result.append(amount)
    return result


def _kalshi(schedule: FeeSchedule, fills: Sequence[Fill], step: Decimal) -> list[Decimal]:
    # Kalshi, buyer side: fee up to $0.000001, balance change down to the step, and the excess
    # refunded in whole steps once an order has accumulated one.
    accumulated, result = ZERO, []
    for fill in fills:
        fee = model_fee(schedule.coefficient, fill).quantize(MICRO, ROUND_CEILING)
        change = -(fill.price * fill.contracts) - fee
        aligned = (change / step).to_integral_value(ROUND_FLOOR) * step
        rounding = change - aligned
        accumulated += rounding
        rebate = (accumulated / step).to_integral_value(ROUND_FLOOR) * step
        rebate = min(rebate, ((fee + rounding) / step).to_integral_value(ROUND_FLOOR) * step)
        accumulated -= rebate
        result.append(fee + rounding - rebate)
    return result


def order_fees(schedule: FeeSchedule, fills: Sequence[Fill]) -> list[Decimal]:
    """Dollar fee charged on each fill of one buy order, before any promotion."""
    if not fills:
        return []
    if schedule.rounding == "order_cent_half_even":
        return _cent_half_even(schedule, fills)
    step = CENT if schedule.rounding == "kalshi_balance_cent" else Decimal("0.0001")
    return _kalshi(schedule, fills, step)


def promotion_rebate(schedule: FeeSchedule, charged: Decimal) -> Decimal:
    """Expected rebate. Cut to the cent, because the rounding rule is not published."""
    return (charged * schedule.rebate_fraction).quantize(CENT, ROUND_FLOOR)


class FeeBook:
    def __init__(self, schedules: Sequence[FeeSchedule]) -> None:
        self.schedules = list(schedules)
        ids = [s.fee_id for s in schedules]
        if len(ids) != len(set(ids)):
            raise ConfigError("duplicate fee_id")

    @classmethod
    def load(cls, path: Path | None = None) -> FeeBook:
        path = path or PROJECT_ROOT / "config" / "fee_schedules.toml"
        try:
            return cls([FeeSchedule.model_validate(s) for s in read_toml(path)["schedule"]])
        except (KeyError, ValidationError) as exc:
            raise ConfigError(f"invalid fee schedules in {path}: {exc}") from exc

    def at(
        self,
        when: datetime,
        *,
        exchange_id: str,
        role: Role,
        channel: str = "api",
        kind: Kind = "standard",
    ) -> FeeSchedule:
        """The one schedule in force. None, or two, is an error rather than a default of zero."""
        when = ensure_utc(when)
        found = [
            s
            for s in self.schedules
            if (s.exchange_id, s.liquidity_role, s.channel, s.kind)
            == (exchange_id, role, channel, kind)
            and s.valid_from <= when
            and (s.valid_to is None or when < s.valid_to)
        ]
        if len(found) != 1:
            raise ConfigError(
                f"{len(found)} {kind} {role} schedules for {exchange_id}/{channel} at {when}"
            )
        return found[0]
