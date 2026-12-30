"""A small provider of pure functions of text. It is an example, and nothing of the core knows it."""
from __future__ import annotations

import unicodedata
from collections.abc import Callable

from .registry import QUERY, Binding, Provider


def _pure(name: str, description: str, function: Callable[[str], str]) -> Binding:
    return Binding({"id": name, "descriptorVersion": 1, "description": description, "inputType": "text.value@1", "outputType": "text.value@1",
                    "effects": {"class": QUERY, "purity": "pure", "deterministic": True}, "examples": [{"text": "  hello  "}]},
                   QUERY, lambda value, call: {"text": function(value["text"])}, neutral=True)


TEXT = Provider("text", {"text.value@1": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"],
                                          "additionalProperties": False}}, (
    _pure("text.normalize@1", "The text in the normal form NFC of Unicode.", lambda text: unicodedata.normalize("NFC", text)),
    _pure("text.trim@1", "The text without the spaces at its ends.", str.strip)))
