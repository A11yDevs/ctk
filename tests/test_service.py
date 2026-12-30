"""Invocation, mediation and results (C1-13 to 21; RC-02, 03 and 15). The table of the specification, 4, is the oracle."""
from __future__ import annotations

import json
import sys

import pytest

from ctk import LOCAL, QUERY, SENSITIVE, Binding, Call, NotData, Outcome, Provider, Service

SHAPE = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"], "additionalProperties": False}
TYPES = {"text.value@1": SHAPE, "text.why@1": {"type": "object", "properties": {"left": {"type": "integer"}}, "required": ["left"]}}
SECRET = "the password is 1234"
ASK = {"owner": "jobs", "id": "7", "observe": "jobs.show@1"}
WHY = ({"code": "BECAUSE"},)
GOOD = {"text": "a"}


def fails(*_):
    raise RuntimeError(SECRET)


def leaves(*_):
    sys.exit(SECRET)


class Host:
    """A mediation, and what it and the implementation were asked."""

    def __init__(self, visible=lambda *_: True, decide=lambda *_: ()):
        self.asked, self._visible, self._decide = [], visible, decide

    def visible(self, context, descriptor):
        self.asked.append("visible")
        return self._visible(context, descriptor)

    def decide(self, context, descriptor, value):
        self.asked.append("decide")
        return self._decide(context, descriptor, value)


def served(run=lambda value, call: value, *, effect=QUERY, neutral=False, host=..., context=lambda: "someone", details=False, limits=None):
    """A service with one capability; the calls of its implementation; and what the host was told."""
    ran, told = [], []

    def counted(value, call):
        ran.append(call)
        return run(value, call)
    descriptor = {"id": "text.trim@1", "descriptorVersion": 1, "description": "Trim.", "inputType": "text.value@1", "outputType": "text.value@1",
                  "effects": {"class": effect}, **({"detailsType": "text.why@1"} if details else {}), **({"limits": limits} if limits else {})}
    service = Service([Provider("text", TYPES, (Binding(descriptor, effect, counted, neutral),))], mediation=Host() if host is ... else host,
                      context=context, diagnose=lambda *all: told.append(all))
    return service, ran, told


def error(code, **more):
    return {"protocol": 1, "capability": "text.trim@1", "status": "error", "error": {"code": code, **more}}


def refusal(status, code, **more):
    return {"protocol": 1, "capability": "text.trim@1", "status": status, "reasons": [{"code": code, **more}]}


ABSENT = error("UNKNOWN_CAPABILITY", message="No such capability here")
BROKEN = error("IMPLEMENTATION_FAILED", message="It gave no valid answer")
UNDECIDED = refusal("denied", "MEDIATION_UNAVAILABLE", message="Nobody could decide")

HIDDEN = {
    "no context port": {"context": None}, "a null context": {"context": lambda: None}, "a context that fails": {"context": fails},
    "a context that leaves": {"context": leaves}, "no mediation": {"host": None}, "not visible": {"host": Host(lambda *_: False)},
    "visible fails": {"host": Host(fails)}, "visible leaves": {"host": Host(leaves)}, "visible says 1": {"host": Host(lambda *_: 1)},
    "visible says yes": {"host": Host(lambda *_: "yes")}, "visible says nothing": {"host": Host(lambda *_: None)}}
NOT_YES = {"None": None, "True": True, "a list": [], "False": False, "a text": "", "codes": ("NO",), "a reason without a code": ({},),
           "a reason with more": ({"code": "NO", "more": 1},), "an empty code": ({"code": ""},)}


# C1-14: one line of the table each, in its order. ``ran`` is how many times the implementation did

LINES = [
    *((f"1 {name}", given, GOOD, ABSENT, 0) for name, given in HIDDEN.items()),
    ("1 before 2", {"context": None}, len, ABSENT, 0), ("1 before 3", {"context": None}, {}, ABSENT, 0),
    ("1 before 4", {"context": None, "effect": LOCAL}, GOOD, ABSENT, 0),
    ("2", {}, len, error("NOT_DATA", message="not data"), 0), ("2 before 4", {"effect": LOCAL}, (1,), error("NOT_DATA", message="not data"), 0),
    ("3", {}, {}, error("INVALID_INPUT", message="Required property missing", path="", property="text"), 0),
    ("3 with a path", {}, {"text": 1}, error("INVALID_INPUT", message="Expected string", path="/text"), 0),
    ("3 before 4", {"effect": SENSITIVE}, {"text": 1}, error("INVALID_INPUT", message="Expected string", path="/text"), 0),
    ("3 before 6", {"host": Host(decide=lambda *_: WHY)}, {"text": 1}, error("INVALID_INPUT", message="Expected string", path="/text"), 0),
    *((f"4 {effect}", {"effect": effect, "host": Host(decide=lambda *_: WHY)}, GOOD, refusal("refused", "NOT_OFFERED", message="Only queries can be invoked"), 0)
      for effect in (LOCAL, SENSITIVE)),
    ("5 fails", {"host": Host(decide=fails)}, GOOD, UNDECIDED, 0), ("5 leaves", {"host": Host(decide=leaves)}, GOOD, UNDECIDED, 0),
    *((f"5 says {name}", {"host": Host(decide=lambda *_, said=said: said)}, GOOD, UNDECIDED, 0) for name, said in NOT_YES.items()),
    ("6", {"host": Host(decide=lambda *_: ({"code": "A", "message": "b"}, {"code": "C"}))}, GOOD,
     {**refusal("denied", "A"), "reasons": [{"code": "A", "message": "b"}, {"code": "C"}]}, 0),
    ("7 fails", {"run": fails}, GOOD, BROKEN, 1), ("7 leaves", {"run": leaves}, GOOD, BROKEN, 1),
    ("7 another type", {"run": lambda *_: {"text": 1}}, GOOD, BROKEN, 1), ("7 not data", {"run": lambda *_: {"text": len}}, GOOD, BROKEN, 1),
    ("7 nothing", {"run": lambda *_: None}, GOOD, BROKEN, 1),
    ("8", {}, GOOD, {"protocol": 1, "capability": "text.trim@1", "status": "ok", "resultType": "text.value@1", "result": GOOD}, 1),
    ("8 neutral", {"neutral": True, "host": None, "context": None}, GOOD,
     {"protocol": 1, "capability": "text.trim@1", "status": "ok", "resultType": "text.value@1", "result": GOOD}, 1),
    ("8 neutral is not mediated", {"neutral": True, "host": Host(fails, fails), "context": fails}, GOOD,
     {"protocol": 1, "capability": "text.trim@1", "status": "ok", "resultType": "text.value@1", "result": GOOD}, 1)]


@pytest.mark.parametrize("given, value, answer, times", [line[1:] for line in LINES], ids=[line[0] for line in LINES])
def test_c1_14_the_first_line_that_applies_decides(given, value, answer, times):
    service, ran, _ = served(**given)
    assert service.invoke("text.trim@1", value) == answer
    assert len(ran) == times


@pytest.mark.parametrize("name", ["text.trim@2", "text.trim", "", "reflect", "text.trim@1 "])
def test_c1_14_what_does_not_exist_is_told_as_what_is_hidden(name):
    assert served()[0].invoke(name, GOOD) == {**ABSENT, "capability": name}


@pytest.mark.parametrize("name", [None, 1, ["text.trim@1"], len, "\ud800", type("Text", (str,), {})("text.trim@1")])
def test_c1_14_what_is_not_a_name_is_not_repeated(name):
    service, ran, _ = served()
    assert service.invoke(name, GOOD) == {**ABSENT, "capability": ""} and not ran


@pytest.mark.parametrize("message", ["\ud800", "a" * 2_000_000, len, ["a"]], ids=["half", "huge", "function", "list"])
def test_c1_17_a_reason_for_not_being_data_never_breaks_the_answer(message):
    answer = served()[0].invoke("text.trim@1", NotData(message))
    assert answer["error"]["code"] == "NOT_DATA" and json.dumps(answer, ensure_ascii=False).encode()


def test_c1_13_one_with_an_effect_is_not_even_decided():
    host = Host()
    service, ran, _ = served(effect=LOCAL, host=host)
    assert service.invoke("text.trim@1", GOOD)["status"] == "refused"
    assert (host.asked, ran) == (["visible"], [])


# C1-15 and 21

def test_c1_15_the_context_is_asked_again_at_each_call():
    who = iter(["one", None, "two"])
    service, ran, _ = served(context=lambda: next(who))
    assert [service.invoke("text.trim@1", GOOD)["status"] for _ in range(3)] == ["ok", "error", "ok"]
    assert [call.context for call in ran] == ["one", "two"]


def test_c1_15_a_payload_does_not_say_who_calls():
    service, ran, _ = served(context=None)
    for name in ("context", "role", "mode"):
        assert service.invoke("text.trim@1", {**GOOD, name: "admin"}) == ABSENT
    assert not ran


def test_c1_15_the_context_goes_as_it_is_to_whoever_the_host_connected():
    context, seen = object(), []
    host = Host(lambda who, _: seen.append(who) is None, lambda who, *_: seen.append(who) or ())
    service, ran, _ = served(host=host, context=lambda: context)
    assert service.invoke("text.trim@1", GOOD)["status"] == "ok"
    assert all(who is context for who in (*seen, ran[0].context)) and len(seen) == 2


@pytest.mark.parametrize("limits, given", [(None, None), ({"timeoutMs": 50}, 50)])
def test_c1_21_the_implementation_gets_its_time_and_cannot_change_the_call(limits, given):
    service, ran, _ = served(limits=limits)
    service.invoke("text.trim@1", GOOD)
    assert ran == [Call("someone", given)]
    with pytest.raises(AttributeError):
        ran[0].timeout_ms = 9


# C1-17 and 18: what an implementation can say, and the exact fields of each answer

BASE = {"protocol", "capability", "status"}
SAID = [
    (Outcome("ok", GOOD), BASE | {"result", "resultType"}),
    (Outcome("observed"), BASE | {"reasons"}), (Outcome("observed", details={"left": 1}), BASE | {"reasons", "details", "detailsType"}),
    (Outcome("denied", reasons=WHY), BASE | {"reasons"}), (Outcome("refused", reasons=WHY, details={"left": 1}), BASE | {"reasons", "details", "detailsType"}),
    (Outcome("unknown"), BASE | {"reasons"}), (Outcome("unknown", reasons=WHY + WHY), BASE | {"reasons"}), (Outcome("blocked"), BASE | {"reasons"}),
    (Outcome("pending", operation=ASK), BASE | {"reasons", "operation"}), (Outcome("uncertain", operation=ASK), BASE | {"reasons", "operation"}),
    (Outcome("uncertain"), BASE | {"reasons"}),
    (Outcome("error", reasons=({"code": "CANCELLED"},)), BASE | {"error"}),
    (Outcome("error", reasons=({"code": "BAD", "message": "m", "path": "/a", "property": "b"},), details={"left": 1}), BASE | {"error", "details", "detailsType"})]


@pytest.mark.parametrize("said, fields", SAID, ids=lambda v: v.status if isinstance(v, Outcome) else "")
def test_c1_17_each_result_has_exactly_its_fields(said, fields):
    service, ran, told = served(lambda *_: said, details=True)
    answer = service.invoke("text.trim@1", GOOD)
    assert answer.keys() == fields and answer["status"] == said.status and len(ran) == 1 and not told
    assert json.loads(json.dumps(answer)) == answer
    if said.status == "error":
        assert answer["error"] == said.reasons[0]
    elif said.status != "ok":
        assert answer["reasons"] == list(said.reasons)
    if "details" in fields:
        assert (answer["details"], answer["detailsType"]) == ({"left": 1}, "text.why@1")
    assert answer.get("operation") == said.operation


def test_c1_17_the_nine_results_are_there():
    assert {said.status for said, _ in SAID} == {"ok", "observed", "denied", "refused", "unknown", "blocked", "pending", "uncertain", "error"}


BAD_ASKS = [None, {}, {**ASK, "id": ""}, {**ASK, "owner": 1}, {**ASK, "more": "a"}, {**ASK, "observe": "jobs.show"}, {"owner": "a", "id": "b"}, "7", ("a",)]


@pytest.mark.parametrize("said", [
    Outcome("done"), Outcome(None), Outcome(["ok"]), Outcome("ok"), Outcome("ok", GOOD, reasons=WHY), Outcome("ok", GOOD, details={"left": 1}),
    Outcome("ok", GOOD, operation=ASK), Outcome("observed", GOOD), Outcome("error", GOOD, reasons=WHY),
    Outcome("error"), Outcome("error", reasons=WHY + WHY), Outcome("denied"), Outcome("refused"),
    Outcome("unknown", reasons=({"message": "no code"},)), Outcome("unknown", reasons=({"code": ""},)), Outcome("unknown", reasons=("CODE",)),
    Outcome("unknown", reasons=({"code": "A", "path": ""},)), Outcome("error", reasons=({"code": "A", "more": 1},)), Outcome("unknown", reasons=None),
    *(Outcome(status, *result, reasons=none) for status, result in (("ok", [GOOD]), ("observed", [])) for none in (None, "", {}, 0, iter(()))),
    Outcome("unknown", details={"left": "1"}), Outcome("unknown", details=None), Outcome("unknown", details=len),
    *(Outcome(status, reasons=WHY, operation=ASK) for status in ("observed", "denied", "refused", "unknown", "blocked", "error")),
    *(Outcome("pending", operation=ask) for ask in BAD_ASKS)], ids=repr)
def test_c1_17_an_answer_of_another_form_is_a_failure(said):
    service, _, told = served(lambda *_: said, details=True)
    assert service.invoke("text.trim@1", GOOD) == BROKEN and len(told) == 1


def test_c1_17_details_without_a_declared_type_are_a_failure():
    assert served(lambda *_: Outcome("unknown", details={"left": 1}))[0].invoke("text.trim@1", GOOD) == BROKEN


@pytest.mark.parametrize("ask", BAD_ASKS, ids=repr)
def test_c1_18_uncertain_stays_uncertain_without_an_operation_that_can_be_asked(ask):
    answer = served(lambda *_: Outcome("uncertain", operation=ask))[0].invoke("text.trim@1", GOOD)
    assert answer == {"protocol": 1, "capability": "text.trim@1", "status": "uncertain", "reasons": []}


# C1-19

def test_c1_19_nobody_changes_what_another_got():
    given, kept, reason, ask = {"text": "a"}, {"text": "result"}, {"code": "A"}, dict(ASK)

    def decide(_, descriptor, value):
        value["text"] = descriptor["effects"]["class"] = "changed"
        return ()

    def run(value, _):
        assert value == {"text": "a"}
        value["text"] = "changed"
        return kept
    service, *_ = served(run, host=Host(lambda _, d: d["effects"].clear() is None, decide))
    first = service.invoke("text.trim@1", given)
    kept["text"] = "later"
    assert first["result"] == {"text": "result"} and given == {"text": "a"}
    first["result"]["text"] = "mine"
    assert kept == {"text": "later"} and service.invoke("text.trim@1", given)["result"] == {"text": "later"}
    answer = served(lambda *_: Outcome("pending", reasons=(reason,), operation=ask))[0].invoke("text.trim@1", GOOD)
    reason["code"] = ask["id"] = "later"
    assert (answer["reasons"], answer["operation"]) == ([{"code": "A"}], ASK)


# C1-20

@pytest.mark.parametrize("given, what", [
    ({"run": fails}, "the implementation gave no valid answer"), ({"host": Host(decide=fails)}, "the mediation did not decide"),
    ({"host": Host(fails)}, "hidden: the mediation failed"), ({"context": fails}, "the host gave no context")])
def test_c1_20_what_was_raised_is_told_to_the_host_only(given, what):
    service, _, told = served(**given)
    assert SECRET not in json.dumps(service.invoke("text.trim@1", GOOD))
    assert [(name, said, str(exc)) for name, said, exc in told if exc] == [("text.trim@1", what, SECRET)]


@pytest.mark.parametrize("name, given, what", [
    ("no.such@1", {}, "not registered"), ("text.trim@1", {"context": None}, "hidden: there is no context"),
    ("text.trim@1", {"host": None}, "hidden: there is no mediation"), ("text.trim@1", {"host": Host(lambda *_: False)}, "hidden: the mediation does not show it")])
def test_c1_20_the_host_is_told_why_something_is_not_there(name, given, what):
    service, _, told = served(**given)
    service.invoke(name, GOOD)
    assert told == [(name, what, None)]


@pytest.mark.parametrize("diagnose", [None, fails, leaves])
def test_c1_20_a_diagnosis_does_not_change_the_answer(diagnose):
    for run, answer in ((fails, BROKEN), (lambda *_: {}, BROKEN)):
        descriptor = {"id": "text.trim@1", "descriptorVersion": 1, "description": "", "inputType": "text.value@1", "outputType": "text.value@1", "effects": {"class": QUERY}}
        service = Service([Provider("text", TYPES, (Binding(descriptor, QUERY, run, True),))], diagnose=diagnose)
        assert service.invoke("text.trim@1", GOOD) == answer


def test_c1_20_an_interrupt_of_a_person_goes_on():
    def interrupted(*_):
        raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        served(interrupted)[0].invoke("text.trim@1", GOOD)
