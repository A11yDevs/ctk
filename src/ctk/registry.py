"""What a host installs: providers of types and capabilities, checked once and whole, and never changed."""
from __future__ import annotations

import re
from copy import deepcopy
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Iterable, Mapping, NamedTuple

from .composition import DEFINITION, INPUT, RUN
from .schema import BadSchema, NotData, Problem, checked_schema, closed, problem, snapshot

ID = re.compile(r"[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)+@[1-9][0-9]*")
QUERY, LOCAL, SENSITIVE = "query", "local", "sensitive"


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
    The implementation is a function, in ``run``, or a composition of other capabilities, in ``definition``.
    """
    descriptor: Mapping[str, Any]
    effect: str
    run: Callable[..., Any] | None = None
    neutral: bool = False
    definition: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class Provider:
    name: str
    types: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    bindings: tuple[Binding, ...] = ()


class Wrong(NamedTuple):
    """Why a composition cannot run, and at which step, if it is of one."""
    code: str
    message: str
    step: str | None = None


class Registry:
    """The types and capabilities of some providers. What it gives is a copy: nobody can change what was checked."""

    def __init__(self, providers: Iterable[Provider]):
        providers = tuple(providers)
        self._types: dict[str, dict[str, Any]] = {}
        self._bindings: dict[str, Binding] = {}
        self._calls: dict[str, int] = {}  # what each installed composition invokes, at every level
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
        self._resolve({name: provider for provider, name in added if self._bindings[name].definition is not None})

    def ids(self) -> tuple[str, ...]:
        """The capabilities, in order."""
        return tuple(sorted(self._bindings))

    def binding(self, name: str) -> Binding | None:
        found = self._bindings.get(name)
        return None if found is None else replace(found, descriptor=deepcopy(found.descriptor), definition=deepcopy(found.definition))

    def schema(self, name: str) -> dict[str, Any]:
        """The schema of a registered type."""
        return deepcopy(self._types[name])

    def wrong(self, definition: Mapping[str, Any], find: Callable[[str], Binding | None]) -> Wrong | None:
        """The first reason why a definition, of the type ``DEFINITION``, cannot run; None if it can. Nothing is run.

        ``find`` gives the capabilities that are there for whoever asks. Of one that is not, nothing else is said.
        An installed composition was looked at whole when it was installed, and so its steps are not looked at again.
        """
        last, carried, seen, calls = INPUT, definition["inputType"], {INPUT}, 0
        for step in definition["steps"]:
            at, name = step["id"], step["capability"]
            if at in seen or step["from"] != last:
                return Wrong("NOT_A_SEQUENCE", f"Each step has its own id, and takes from the one before: here, {last}", at)
            binding = find(name)
            if binding is None:
                return Wrong("UNKNOWN_CAPABILITY", "No such capability here", at)
            if binding.effect != QUERY:
                return Wrong("HAS_EFFECT", f"{name} is {binding.effect}, and only queries are composed", at)
            if name == RUN:  # its steps would come from a value, and nobody could check them before
                return Wrong("NOT_COMPOSABLE", f"{name} is not a step", at)
            if binding.descriptor["inputType"] != carried:
                return Wrong("TYPE_MISMATCH", f"{name} takes {binding.descriptor['inputType']}, and gets {carried}", at)
            last, carried, calls = at, binding.descriptor["outputType"], calls + 1 + self._calls.get(name, 0)
            seen.add(at)
        if definition["output"] != last:
            return Wrong("NOT_A_SEQUENCE", f"The output is the last step: here, {last}")
        if definition["outputType"] != carried:
            return Wrong("TYPE_MISMATCH", f"It promises {definition['outputType']}, and gives {carried}")
        if calls > definition["limits"]["maxCalls"]:
            return Wrong("TOO_MANY_CALLS", f"It makes {calls} calls, and its limit is {definition['limits']['maxCalls']}")
        return None

    def _resolve(self, waiting: dict[str, Provider]) -> None:
        """Check the installed compositions, each after the ones that it uses."""
        def uses(name: str) -> list[str]:
            return [step["capability"] for step in self._bindings[name].definition["steps"]]  # type: ignore[index]
        while waiting:
            ready = [name for name in waiting if not any(used in waiting for used in uses(name))]
            if not ready:  # follow one until it comes back
                name, passed = next(iter(waiting)), set()
                while name not in passed:
                    passed.add(name)
                    name = next(used for used in uses(name) if used in waiting)
                raise _refused(waiting[name], name, "it contains itself")
            for name in ready:
                provider, binding = waiting.pop(name), self._bindings[name]
                if found := self.wrong(binding.definition, self._bindings.get):  # type: ignore[arg-type]
                    raise _refused(provider, name, f"{'its composition' if found.step is None else f'step {found.step}'}: {found.message}")
                for used in map(self._bindings.__getitem__, uses(name)):
                    says, does = binding.descriptor["effects"], used.descriptor["effects"]
                    if binding.neutral and not used.neutral:
                        raise _refused(provider, name, f"it is neutral, and {used.descriptor['id']} is not")
                    if "purity" in says and "purity" not in does or says.get("deterministic") and not does.get("deterministic"):
                        raise _refused(provider, name, f"it promises more than {used.descriptor['id']}: pure or deterministic")
                self._calls[name] = sum(1 + self._calls.get(used, 0) for used in uses(name))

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
            raise _refused(provider, name, f"descriptor, at {_where(found)}: {found.message}")
        if shown["effects"]["class"] != binding.effect:
            raise _refused(provider, name, "its class of effect is not the one of its binding")
        if binding.effect != QUERY and "purity" in shown["effects"]:
            raise _refused(provider, name, "what has an effect is not pure")
        if not isinstance(binding.neutral, bool) or binding.neutral and binding.effect != QUERY:
            raise _refused(provider, name, "only a query is neutral")  # it would run with nobody asked
        definition = self._defined(provider, name, binding, shown)
        for key in ("inputType", "outputType", "detailsType"):
            if key in shown and shown[key] not in self._types:
                raise _refused(provider, name, f"{key} {shown[key]} is not registered")
        for index, example in enumerate(shown.get("examples", ())):
            if found := problem(example, self._types[shown["inputType"]]):
                raise _refused(provider, name, f"example {index}, at {found.path or 'the root'}: {found.message}")
        self._bindings[name] = replace(binding, descriptor=shown, definition=definition)
        return name

    def _defined(self, provider: Provider, name: str, binding: Binding, shown: Mapping[str, Any]) -> dict[str, Any] | None:
        """A copy of its composition, if that is what it has. Its steps are looked at later: they can be of another provider."""
        if binding.definition is None:
            if not callable(binding.run):
                raise _refused(provider, name, "it has no implementation")
            return None
        if binding.run is not None:
            raise _refused(provider, name, "it has two implementations")
        if binding.effect != QUERY:
            raise _refused(provider, name, "a composition is a query")
        if "detailsType" in shown:
            raise _refused(provider, name, "the details of a composition are the ones of its steps")
        try:
            definition = snapshot(binding.definition)
        except NotData as exc:
            raise _refused(provider, name, f"composition: {exc}") from None
        if found := problem(definition, DEFINITION):
            raise _refused(provider, name, f"composition, at {_where(found)}: {found.message}")
        if any(definition[key] != shown[key] for key in ("inputType", "outputType")):
            raise _refused(provider, name, "its types are not the ones of its composition")
        return definition


def _where(found: Problem) -> str:
    return f"{found.path}{'/' + found.property if found.property is not None else ''}" or "the root"


def _refused(provider: Provider, what: str, why: str) -> RegistryError:
    return RegistryError(f"provider {provider.name}: {what}: {why}")
