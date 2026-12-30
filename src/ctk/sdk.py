"""The same service from a program: the same envelopes, and no other way in."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .service import Service


class Client:
    """The host makes it, over a service that already knows who calls. It adds no check and skips none."""

    def __init__(self, service: Service):
        self._service = service

    def invoke(self, capability: str, value: Any, *, execute: bool = False) -> dict[str, Any]:
        """``execute`` asks for a capability with a ``local`` effect to be done. It authorizes nothing."""
        return self._service.invoke(capability, value, execute=execute)

    def list(self, **filters: str) -> dict[str, Any]:
        """``namespace`` and ``class`` filter it. The second is a word of Python: give it as ``**{"class": "query"}``."""
        return self.invoke("reflect.list@1", filters)

    def describe(self, capability: str) -> dict[str, Any]:
        return self.invoke("reflect.describe@1", {"capability": capability})

    def validate(self, capability: str, value: Any) -> dict[str, Any]:
        return self.invoke("reflect.validate@1", {"capability": capability, "input": value})

    def check(self, definition: Mapping[str, Any]) -> dict[str, Any]:
        """Whether a composition could run, without running it. ``ctk.compose`` makes one."""
        return self.invoke("compose.check@1", definition)

    def run(self, definition: Mapping[str, Any], value: Any) -> dict[str, Any]:
        return self.invoke("compose.run@1", {"composition": definition, "input": value})

    def help(self, capability: str) -> dict[str, Any]:
        return self.invoke("reflect.help@1", {"capability": capability})
