"""The one service that invokes. Every interface calls it, and none has another way to an implementation."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from copy import deepcopy
from dataclasses import dataclass
from time import monotonic_ns
from typing import Any, Protocol

from .outcome import UNKNOWN, Call, Outcome
from .reflection import own
from .registry import ID, LOCAL, QUERY, Binding, Provider, Registry, Wrong
from .schema import NotData, checked_schema, closed, problem, snapshot

STATUSES = ("ok", "observed", "denied", "refused", "unknown", "blocked", "pending", "uncertain", "error")
FAILURES = (Exception, SystemExit)  # code that ends the process has failed too. An interrupt is of the person, and goes on
SOME, TEXT = {"type": "string", "minLength": 1}, {"type": "string"}
REASON = checked_schema(closed("code", code=SOME, message=TEXT))
ERROR = checked_schema(closed("code", code=SOME, message=TEXT, path=TEXT, property=TEXT))
OPERATION = checked_schema(closed("owner id observe", owner=SOME, id=SOME, observe=SOME))


class Mediation(Protocol):
    """The host decides. ``context`` is what the host resolved, and nothing here looks into it."""

    def visible(self, context: Any, descriptor: Mapping[str, Any]) -> bool:
        """Only ``True`` shows the capability."""

    def decide(self, context: Any, descriptor: Mapping[str, Any], value: Any) -> tuple[Mapping[str, Any], ...]:
        """The reasons against, as the ones of an ``Outcome``. Only an empty tuple is a yes."""


Diagnose = Callable[[str, str, BaseException | None], None]  # the capability, what happened, and what was raised


@dataclass(frozen=True)
class _Told:
    """An answer that is already whole, of a composition. Only its name changes."""
    answer: dict[str, Any]


class Service:
    """The capabilities of some providers, and the ones that describe and compose them.

    ``context`` is asked at each call who is calling, and the caller has no way to say it. Without it, or without ``mediation``,
    only the neutral capabilities are there. ``diagnose`` is told what an answer does not say. ``offers`` are the classes of effect
    that can be invoked here: queries, and maybe what is ``local``. It authorizes nothing: the caller has to ask for the
    execution too, and the mediation to have nothing against it.
    """

    def __init__(self, providers: Iterable[Provider], *, mediation: Mediation | None = None, context: Callable[[], Any] | None = None,
                 diagnose: Diagnose | None = None, offers: Iterable[str] = (QUERY,)):
        self._offers = frozenset(offers)
        if not {QUERY} <= self._offers <= {QUERY, LOCAL}:
            raise ValueError("a host offers queries, and maybe what is local")
        self._mediation, self._context, self._diagnose = mediation, context, diagnose
        core = own(self._find, self._visible, lambda name: self._registry.schema(name), self._wrong, self._compose)
        self._registry = Registry((core, *providers))

    def invoke(self, capability: str, value: Any, *, execute: bool = False) -> dict[str, Any]:
        """The envelope of the answer. The first thing that is wrong decides it, in the order of the lines below.

        ``execute``: the caller asks for what is ``local`` to be done, and only ``True`` says it. It is an intention and no
        authority, it changes nothing of a query, and it does not reach the steps of a composition.

        An interface that could not read the value gives the ``NotData`` in its place, so that the order is kept.
        """
        try:
            name = snapshot(capability)
        except NotData:
            name = None
        name = name if isinstance(name, str) else ""
        return self._answer(self._who(name), name, value, execute=execute)

    def _answer(self, context: Any, name: str, value: Any, within: int | None = None, *, execute: bool = False) -> dict[str, Any]:
        """``within`` is the time that a composition has left for this step."""
        binding = self._find(context, name)
        if binding is None:
            return self._envelope(name, None, UNKNOWN)
        shown = binding.descriptor

        def end(status: str, code: str, message: str, **where: str) -> dict[str, Any]:
            return self._envelope(name, shown, Outcome(status, reasons=({"code": code, "message": message, **where},)))
        try:
            if isinstance(value, NotData):
                raise value
            value = snapshot(value)
        except NotData as exc:
            try:
                return end("error", "NOT_DATA", str(exc))
            except FAILURES:  # one that was made outside can say anything
                return end("error", "NOT_DATA", "not data")
        if found := problem(value, self._registry.schema(shown["inputType"])):
            return end("error", "INVALID_INPUT", found.message, path=found.path,
                       **({} if found.property is None else {"property": found.property}))
        if binding.effect not in self._offers:
            return end("refused", "NOT_OFFERED", "Only queries can be invoked" if LOCAL not in self._offers else
                       f"What is {binding.effect} cannot be invoked here")
        if binding.effect != QUERY and execute is not True:
            return end("refused", "EXECUTE_REQUIRED", "It has an effect, and its execution was not asked for")
        if not binding.neutral:
            try:
                against = self._mediation.decide(context, deepcopy(shown), deepcopy(value))  # type: ignore[union-attr]
                if type(against) is not tuple:
                    raise TypeError("the mediation gave no tuple of reasons")
                if against:
                    return self._envelope(name, shown, Outcome("denied", reasons=against))
            except FAILURES as exc:
                self._tell(name, "the mediation did not decide", exc)
                return end("denied", "MEDIATION_UNAVAILABLE", "Nobody could decide")
        try:
            call = Call(context, _least(shown.get("limits", {}).get("timeoutMs"), within))
            said = self._steps(binding.definition, value, call) if binding.run is None else binding.run(value, call)  # type: ignore[arg-type]
            if type(said) is _Told:
                return {**said.answer, "capability": name}
            return self._envelope(name, shown, said if isinstance(said, Outcome) else Outcome("ok", said))
        except FAILURES as exc:
            self._tell(name, "the implementation gave no valid answer", exc)
            if binding.effect != QUERY:  # it ran, and may have done it: an error would be taken for nothing done
                return end("uncertain", "IMPLEMENTATION_FAILED", "It gave no valid answer, and it may have had its effect")
            return end("error", "IMPLEMENTATION_FAILED", "It gave no valid answer")

    def _wrong(self, context: Any, definition: Mapping[str, Any]) -> Wrong | None:
        """Why this caller cannot run a composition. Each capability is asked for once."""
        known: dict[str, Any] = {}
        return self._registry.wrong(definition, lambda name: self._find(context, name, known))

    def _compose(self, value: Mapping[str, Any], call: Call) -> Outcome | _Told:
        """What ``compose.run@1`` does: everything is checked again, whether or not somebody checked it, and then the steps are run."""
        definition = value["composition"]
        if found := self._wrong(call.context, definition):
            said = Outcome("refused", reasons=({"code": found.code, "message": found.message},))
            return said if found.step is None else self._at(found.step, self._envelope("", None, said))
        if bad := problem(value["input"], self._registry.schema(definition["inputType"]), "/input"):
            return Outcome("error", reasons=({"code": "INVALID_INPUT", **{k: v for k, v in bad._asdict().items() if v is not None}},))
        return self._steps(definition, value["input"], call)

    def _steps(self, definition: Mapping[str, Any], value: Any, call: Call) -> _Told:
        """Run a definition that was checked. Each step is a whole call, with its visibility, mediation and types, and one context.

        The first answer that is not ``ok`` ends it and feeds nothing. Nobody is interrupted: a step that took too long is seen after it.
        """
        start, limit = monotonic_ns(), _least(definition["limits"]["timeoutMs"], call.timeout_ms)
        left, answer = limit, {}
        for step in definition["steps"]:
            answer = self._answer(call.context, step["capability"], value, left)
            if answer["status"] == "observed" and step["id"] != definition["output"]:  # the rest was not done, and it must not look so
                answer = {**answer, "status": "blocked", "reasons": [{"code": "NO_RESULT", "message": "The step only observed, and the next one needs a result"},
                                                                    *answer["reasons"]]}
            if answer["status"] != "ok":
                return self._at(step["id"], answer)
            left = limit - (monotonic_ns() - start) // 1_000_000  # type: ignore[operator]
            if left <= 0:
                late = Outcome("unknown", reasons=({"code": "TIME_LIMIT", "message": f"The limit of {limit} ms was reached"},))
                return self._at(step["id"], self._envelope("", None, late))
            value = answer["result"]
        return _Told(answer)

    @staticmethod
    def _at(step: str, answer: Mapping[str, Any]) -> _Told:
        """The answer of a step, with the way to it: the outer step comes first."""
        return _Told({**answer, "step": [step, *answer.get("step", ())]})

    def _envelope(self, name: str, shown: Mapping[str, Any] | None, said: Outcome) -> dict[str, Any]:
        """The only place where an answer is made, of copies. An outcome of another form raises ``ValueError``.

        A composition gives the answer of one of its steps, which was made here too, and adds only ``step``.
        """
        def of_type(value: Any, key: str) -> Any:
            if shown is None or key not in shown:
                raise ValueError(f"the descriptor has no {key}")
            return _checked(value, self._registry.schema(shown[key]), key)
        status = said.status
        if type(status) is not str or status not in STATUSES:
            raise ValueError("not a status")
        if type(said.reasons) not in (tuple, list):  # an empty text would pass for no reasons
            raise ValueError("reasons are a tuple")
        told: dict[str, Any] = {"protocol": 1, "capability": name, "status": status}
        if status == "ok":
            if said.reasons or said.details is not ... or said.operation is not None:
                raise ValueError("ok has only a result")
            return {**told, "resultType": shown and shown["outputType"], "result": of_type(said.result, "outputType")}
        if said.result is not ...:
            raise ValueError("only ok has a result")
        reasons = [_checked(one, ERROR if status == "error" else REASON, "a reason") for one in said.reasons]
        if status == "error":
            if len(reasons) != 1:
                raise ValueError("an error has one code")
            told["error"] = reasons[0]
        else:
            if status in ("denied", "refused") and not reasons:
                raise ValueError(f"{status} has a reason")
            told["reasons"] = reasons
        if said.details is not ...:
            told["details"] = of_type(said.details, "detailsType")
            told["detailsType"] = shown and shown["detailsType"]
        if said.operation is not None and status not in ("pending", "uncertain"):
            raise ValueError(f"{status} has no operation")
        try:
            operation = _checked(said.operation, OPERATION, "operation")
            if not ID.fullmatch(operation["observe"]):
                raise ValueError("observe is not an ID")
            told["operation"] = operation
        except ValueError:  # one of another form is the same as none
            if status == "pending":
                raise
        return told

    def _who(self, name: str) -> Any:
        try:
            return None if self._context is None else self._context()
        except FAILURES as exc:
            self._tell(name, "the host gave no context", exc)
            return None

    def _hidden(self, context: Any, binding: Binding, known: dict[str, Any]) -> tuple[str, BaseException | None] | None:
        """Why a capability is not there for this call; None if it is. Nothing else decides that, here or in reflection.

        ``known`` has what was already decided for the call. A composition is there only for whom all of its steps are.
        """
        name = binding.descriptor["id"]
        if name not in known:
            known[name] = self._judged(context, binding)
            for step in binding.definition["steps"] if known[name] is None and binding.definition is not None else ():
                if why := self._hidden(context, self._registry.binding(step["capability"]), known):  # type: ignore[arg-type]
                    known[name] = f"hidden: its step {step['id']} is hidden", why[1]
                    break
        return known[name]

    def _judged(self, context: Any, binding: Binding) -> tuple[str, BaseException | None] | None:
        if binding.neutral:
            return None
        if context is None:
            return "hidden: there is no context", None
        if self._mediation is None:
            return "hidden: there is no mediation", None
        try:
            return None if self._mediation.visible(context, deepcopy(binding.descriptor)) is True else ("hidden: the mediation does not show it", None)
        except FAILURES as exc:
            return "hidden: the mediation failed", exc

    def _find(self, context: Any, name: str, known: dict[str, Any] | None = None) -> Binding | None:
        binding = self._registry.binding(name)
        why = ("not registered", None) if binding is None else self._hidden(context, binding, {} if known is None else known)
        if why:
            self._tell(name, *why)
        return None if why else binding

    def _visible(self, context: Any, names: Iterable[str] | None = None) -> list[Binding]:
        """The ones that are there for this call, of ``names`` or of all. Each is asked for once."""
        found, known = [], {}  # type: ignore[var-annotated]
        for name in self._registry.ids() if names is None else names:
            binding = self._registry.binding(name)
            why = self._hidden(context, binding, known)  # type: ignore[arg-type]
            if why is None:
                found.append(binding)
            elif why[1] is not None:  # one that is only hidden is no news in a list
                self._tell(name, *why)
        return found  # type: ignore[return-value]

    def _tell(self, name: str, what: str, exc: BaseException | None) -> None:
        if self._diagnose is not None:
            try:
                self._diagnose(name, what, exc)
            except FAILURES:
                pass  # it is told, and has no say in the answer


def _least(*limits: int | None) -> int | None:
    return min((one for one in limits if one is not None), default=None)


def _checked(value: Any, schema: Mapping[str, Any], what: str) -> Any:
    copy = snapshot(value)
    if found := problem(copy, schema):
        raise ValueError(f"{what}, at {found.path or 'the root'}: {found.message}")
    return copy
