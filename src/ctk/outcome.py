"""What goes into an implementation besides the value, and what can come out of it."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Call:
    """What an implementation gets besides the value. Nobody interrupts it: keeping to ``timeout_ms`` is its own work."""
    context: Any
    timeout_ms: int | None


@dataclass(frozen=True)
class Outcome:
    """What an implementation says when it is not only a result. ``...`` is what was not given; ``None`` is a null.

    ``reasons`` are objects with a ``code`` and maybe a ``message``. An ``error`` has exactly one, which can also have a ``path``
    and a ``property``. ``operation`` says whom to ask later: ``owner``, ``id``, and the capability that can ``observe`` it.
    """
    status: str
    result: Any = ...
    reasons: tuple[Mapping[str, Any], ...] = ()
    details: Any = ...
    operation: Mapping[str, str] | None = None


# What is hidden and what does not exist give this same answer, from everywhere.
UNKNOWN = Outcome("error", reasons=({"code": "UNKNOWN_CAPABILITY", "message": "No such capability here"},))
