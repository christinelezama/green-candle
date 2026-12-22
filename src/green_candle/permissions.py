"""The data-permission gate.

SCOUT cannot open a connection, and VAULT cannot import a dataset, without a Permit. Permits
come only from the register in config/permissions.toml. Anything unlisted is refused.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from green_candle.config import PROJECT_ROOT, read_toml
from green_candle.errors import ConfigError, PermissionBlocked


class Use(StrEnum):
    PROBE = "probe"  # A handful of requests, nothing kept
    COLLECT = "collect"  # Repeated or bulk requests
    STORE = "store"  # Keep the responses
    MODEL = "model"  # Fit any statistical model to them


class Status(StrEnum):
    GRANTED = "granted"
    BLOCKED = "blocked"
    UNKNOWN = "unknown"


class UseRule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    status: Status
    reason: str
    granted_by: str | None = None
    granted_at: date | None = None
    evidence: str | None = None

    @model_validator(mode="after")
    def _grant_needs_evidence(self) -> UseRule:
        if self.status is Status.GRANTED and not (
            self.granted_by and self.granted_at and self.evidence
        ):
            raise ValueError("a grant needs granted_by, granted_at and evidence")
        return self


class SourceRule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    description: str
    terms_url: str
    reviewed_at: date
    uses: dict[Use, UseRule]


_ISSUER = object()


@dataclass(frozen=True)
class Permit:
    """Proof that the register allowed these uses. Only the register can create one."""

    source_id: str
    uses: frozenset[Use]
    _issuer: object = None

    def __post_init__(self) -> None:
        if self._issuer is not _ISSUER:
            raise PermissionBlocked("a permit can only be issued by the permission register")

    def check(self, source_id: str, *uses: Use) -> None:
        missing = [u.value for u in uses if u not in self.uses]
        if source_id != self.source_id or missing:
            raise PermissionBlocked(
                f"permit for {self.source_id} does not cover {source_id}: {missing or 'source'}"
            )


class PermissionRegister:
    def __init__(self, sources: dict[str, SourceRule]) -> None:
        self.sources = sources

    @classmethod
    def load(cls, path: Path | None = None) -> PermissionRegister:
        path = path or PROJECT_ROOT / "config" / "permissions.toml"
        raw = read_toml(path)
        if set(raw) != {"sources"}:
            raise ConfigError(f"{path} must contain only [sources.*] tables")
        try:
            return cls({k: SourceRule.model_validate(v) for k, v in raw["sources"].items()})
        except ValidationError as exc:
            raise ConfigError(f"invalid permission register {path}: {exc}") from exc

    def status(self, source_id: str, use: Use) -> tuple[Status, str]:
        source = self.sources.get(source_id)
        if source is None:
            return Status.UNKNOWN, "source is not in the register"
        rule = source.uses.get(use)
        if rule is None:
            return Status.UNKNOWN, "use is not in the register"
        return rule.status, rule.reason

    def require(self, source_id: str, *uses: Use) -> Permit:
        if not uses:
            raise PermissionBlocked("no use was named")
        for use in uses:
            status, reason = self.status(source_id, use)
            if status is not Status.GRANTED:
                raise PermissionBlocked(f"{source_id}: {use.value} is {status.value}. {reason}")
        return Permit(source_id, frozenset(uses), _ISSUER)
