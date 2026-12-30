"""What a host installs: providers of types and capabilities, checked once and whole, and never changed."""
from __future__ import annotations

import re
from copy import deepcopy
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Iterable, Mapping

from .schema import BadSchema, NotData, checked_schema, problem, snapshot

ID = re.compile(r"[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)+@[1-9][0-9]*")
QUERY, LOCAL, SENSITIVE = "query", "local", "sensitive"


def closed(required: str, **properties: Any) -> dict[str, Any]:
    """The schema of an object that has only these properties."""
    return {"type": "object", "properties": properties, "required": required.split(), "additionalProperties": False}


TEXT = {"type": "string"}
DESCRIPTOR = checked_schema(closed(
    "id descriptorVersion description inputType outputType effects",
    id=TEXT, descriptorVersion={"const": 1}, description=TEXT, inputType=TEXT, outputType=TEXT, detailsType=TEXT,
    effects=closed("class", **{"class": {"enum": [QUERY, LOCAL, SENSITIVE]}}, purity={"const": "pure"}, deterministic={"type": "boolean"}),
    limits=closed("", timeoutMs={"type": "integer", "minimum": 1}),
    examples={"type": "array"},
    deprecated=closed("message", message=TEXT, replacement=TEXT)))


class RegistryError(ValueError):
    """The catalog is refused whole: nothing of it is served."""


@dataclass(frozen=True)
class Binding:
    """Trusted code behind a descriptor. ``effect`` and ``neutral`` are said here, in code; the descriptor only shows the first.

    A neutral capability says nothing of the state that the host manages, and is the only kind that needs no context.
    """
    descriptor: Mapping[str, Any]
    effect: str
    run: Callable[..., Any]
    neutral: bool = False


@dataclass(frozen=True)
class Provider:
    name: str
    types: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    bindings: tuple[Binding, ...] = ()


class Registry:
    """The types and capabilities of some providers. What it gives is a copy: nobody can change what was checked."""

    def __init__(self, providers: Iterable[Provider]):
        providers = tuple(providers)
        self._types: dict[str, dict[str, Any]] = {}
        self._bindings: dict[str, Binding] = {}
        for provider in providers:
            for name, schema in provider.types.items():
                self._new(provider, "type", name, self._types)
                try:
                    self._types[name] = checked_schema(schema)
                except BadSchema as exc:
                    raise _refused(provider, f"type {name}", str(exc)) from None
        added = [(provider, self._add(provider, binding)) for provider in providers for binding in provider.bindings]
        for provider, name in added:  # a replacement can be of a later provider
            other = self._bindings[name].descriptor.get("deprecated", {}).get("replacement")
            if other == name:
                raise _refused(provider, name, "it is its own replacement")
            if other is not None and other not in self._bindings:
                raise _refused(provider, name, f"its replacement {other} is not registered")

    def ids(self) -> tuple[str, ...]:
        """The capabilities, in order."""
        return tuple(sorted(self._bindings))

    def binding(self, name: str) -> Binding | None:
        found = self._bindings.get(name)
        return None if found is None else replace(found, descriptor=deepcopy(found.descriptor))

    def schema(self, name: str) -> dict[str, Any]:
        """The schema of a registered type."""
        return deepcopy(self._types[name])

    def _new(self, provider: Provider, what: str, name: Any, known: Mapping[str, Any]) -> None:
        if not isinstance(name, str) or not ID.fullmatch(name):
            raise _refused(provider, f"{what} {name!r}", "not an ID with a version, as in text.trim@1")
        if name in known:
            raise _refused(provider, f"{what} {name}", "registered twice")

    def _add(self, provider: Provider, binding: Binding) -> str:
        """Check a binding and keep it, with a copy of its descriptor. The one that was given is not read again."""
        try:
            shown = snapshot(binding.descriptor)
        except NotData as exc:
            raise _refused(provider, "a descriptor", str(exc)) from None
        name = shown.get("id") if isinstance(shown, dict) else None
        self._new(provider, "capability", name, self._bindings)
        if found := problem(shown, DESCRIPTOR):
            where = f"{found.path}{'/' + found.property if found.property is not None else ''}"
            raise _refused(provider, name, f"descriptor, at {where}: {found.message}")
        if shown["effects"]["class"] != binding.effect:
            raise _refused(provider, name, "its class of effect is not the one of its binding")
        if binding.effect != QUERY and "purity" in shown["effects"]:
            raise _refused(provider, name, "what has an effect is not pure")
        if not isinstance(binding.neutral, bool) or binding.neutral and binding.effect != QUERY:
            raise _refused(provider, name, "only a query is neutral")  # it would run with nobody asked
        if not callable(binding.run):
            raise _refused(provider, name, "it has no implementation")
        for key in ("inputType", "outputType", "detailsType"):
            if key in shown and shown[key] not in self._types:
                raise _refused(provider, name, f"{key} {shown[key]} is not registered")
        for index, example in enumerate(shown.get("examples", ())):
            if found := problem(example, self._types[shown["inputType"]]):
                raise _refused(provider, name, f"example {index}, at {found.path or 'the root'}: {found.message}")
        self._bindings[name] = replace(binding, descriptor=shown)
        return name


def _refused(provider: Provider, what: str, why: str) -> RegistryError:
    return RegistryError(f"provider {provider.name}: {what}: {why}")
