"""A small provider of pure functions of text, and of a composition of them. It is an example, and nothing of the core knows it."""
from __future__ import annotations

import unicodedata
from collections.abc import Callable
from typing import Any

from .composition import compose, step
from .registry import QUERY, Binding, Provider


def _shown(name: str, description: str) -> dict[str, Any]:
    return {"id": name, "descriptorVersion": 1, "description": description, "inputType": "text.value@1", "outputType": "text.value@1",
            "effects": {"class": QUERY, "purity": "pure", "deterministic": True}, "examples": [{"text": "  hello  "}]}


def _pure(name: str, description: str, function: Callable[[str], str]) -> Binding:
    return Binding(_shown(name, description), QUERY, lambda value, call: {"text": function(value["text"])}, neutral=True)


CLEAN = compose(step("normalize", "text.normalize@1"), step("trim", "text.trim@1"), input_type="text.value@1", output_type="text.value@1",
                limits={"maxCalls": 2, "timeoutMs": 2000}).to_definition()


TEXT = Provider("text", {"text.value@1": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"],
                                          "additionalProperties": False}}, (
    _pure("text.normalize@1", "The text in the normal form NFC of Unicode.", lambda text: unicodedata.normalize("NFC", text)),
    _pure("text.trim@1", "The text without the spaces at its ends.", str.strip),
    Binding(_shown("text.clean@1", "The text normalized, and then trimmed."), QUERY, definition=CLEAN, neutral=True)))
