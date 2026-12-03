"""Independent nominal views and access/call contracts shared by X rules."""

from dataclasses import dataclass


@dataclass(frozen=True)
class View:
    semantic: str
    layout: str | None


@dataclass(frozen=True)
class Access:
    base: str
    kind: str
    fields: tuple[str, ...]
    type: object


@dataclass(frozen=True)
class Call:
    kind: str
    target: str
    inputs: tuple
    result: object
    receiver: Access | None = None
    contract: object = None
