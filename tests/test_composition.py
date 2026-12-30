"""Composition (C2-01 to 22; RC-04, 05, 08 and 16). The two tables of the specification, 4 and 5, are the oracle."""
from __future__ import annotations

import importlib.util
import json
import os
import shlex
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest

import ctk.service
from ctk import LOCAL, QUERY, SENSITIVE, Binding, NotData, Outcome, Provider, RegistryError, Service, compose, digest, step
from ctk.sdk import Client
from ctk.text import CLEAN, TEXT

ROOT = Path(__file__).resolve().parents[1]
SHAPE = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"], "additionalProperties": False}
TYPES = {"a.one@1": SHAPE, "a.two@1": SHAPE, "a.size@1": {"type": "integer"}, "a.why@1": {"type": "object"}}  # one and two have the same form
ASK = {"owner": "jobs", "id": "7", "observe": "jobs.show@1"}


def definition(*names, takes="a.one@1", gives="a.one@1", calls=9, timeout=60_000, **changes):
    ids = ["$input", *(f"s{n}" for n in range(len(names)))]
    return {"compositionVersion": 1, "inputType": takes, "outputType": gives, "output": ids[-1], "limits": {"maxCalls": calls, "timeoutMs": timeout},
            "steps": [{"id": at, "capability": name, "from": origin} for at, name, origin in zip(ids[1:], names, ids)], **changes}


class Host:
    """What each capability does is said by name; what was asked and what was run is kept."""

    def __init__(self, says=(), hides=(), denies=(), **bindings):
        self.ran, self.asked, self.contexts, self.told = [], [], [], []
        self.says, self.hides, self.denies = dict(says), hides, denies
        made = [self.made("a.first@1"), self.made("a.last@1"), self.made("a.other@1", "a.one@1", "a.two@1"), self.made("a.size@1", "a.one@1", "a.size@1"),
                self.made("a.local@1", effect=LOCAL), self.made("a.sensitive@1", effect=SENSITIVE), self.made("a.free@1", neutral=True)]
        made += [self.made(f"a.{name}@1", **given) for name, given in bindings.items()]
        self.service = Service([Provider("a", TYPES, tuple(made))], mediation=self, context=self.context, diagnose=lambda *all: self.told.append(all[:2]))

    def made(self, name, takes="a.one@1", gives="a.one@1", effect=QUERY, neutral=False, definition=None, effects=None, **more):
        def run(value, call):
            self.ran.append((name, value, call.timeout_ms))
            said = self.says.get(name, 1 if gives == "a.size@1" else value)
            return said(value) if callable(said) else said
        if definition is not None:
            takes, gives, run = definition["inputType"], definition["outputType"], None
        return Binding({"id": name, "descriptorVersion": 1, "description": "It.", "inputType": takes, "outputType": gives, "effects": {"class": effect, **(effects or {})},
                        **more}, effect, run, neutral, definition)

    def context(self):
        self.contexts.append(f"call {len(self.contexts) + 1}")
        return self.contexts[-1]

    def visible(self, context, descriptor):
        self.asked.append(("visible", descriptor["id"], context))
        return descriptor["id"] not in self.hides

    def decide(self, context, descriptor, value):
        self.asked.append(("decide", descriptor["id"], context))
        return ({"code": "NO"},) if descriptor["id"] in self.denies else ()

    def names(self):
        return [name for name, *_ in self.ran]

    def check(self, given):
        answer = Client(self.service).check(given)
        assert answer["status"] == "ok" and not self.ran
        return answer["result"]

    def run(self, given, value=None):
        return Client(self.service).run(given, {"text": "x"} if value is None else value)


def swapped(**changes):
    """Two steps, with something else in the second."""
    given = definition("a.first@1", "a.last@1")
    given["steps"][1].update({key.rstrip("_"): value for key, value in changes.items()})
    return given


# The table of 4: what is wrong with a definition, in the order in which it is told. (name, definition, what the host hides, code, step)
WRONG = [
    ("1 an id twice", swapped(id="s0"), (), "NOT_A_SEQUENCE", "s0"),
    ("1 an id that is the input", swapped(id="$input"), (), "NOT_A_SEQUENCE", "$input"),
    ("1 from the input again", swapped(from_="$input"), (), "NOT_A_SEQUENCE", "s1"),
    ("1 from itself", swapped(from_="s1"), (), "NOT_A_SEQUENCE", "s1"),
    ("1 from nowhere", swapped(from_="nope"), (), "NOT_A_SEQUENCE", "s1"),
    ("1 before 2", swapped(from_="nope", capability="no.such@1"), (), "NOT_A_SEQUENCE", "s1"),
    ("2 not there", definition("a.first@1", "no.such@1"), (), "UNKNOWN_CAPABILITY", "s1"),
    ("2 no version", definition("a.first"), (), "UNKNOWN_CAPABILITY", "s0"),
    ("2 hidden", definition("a.first@1", "a.last@1"), ("a.last@1",), "UNKNOWN_CAPABILITY", "s1"),
    ("2 before 3", definition("a.local@1"), ("a.local@1",), "UNKNOWN_CAPABILITY", "s0"),
    ("2 before 5", definition("a.size@1", "a.last@1"), ("a.last@1",), "UNKNOWN_CAPABILITY", "s1"),
    ("3 local", definition("a.first@1", "a.local@1"), (), "HAS_EFFECT", "s1"),
    ("3 sensitive", definition("a.sensitive@1"), (), "HAS_EFFECT", "s0"),
    ("3 before 5", definition("a.size@1", "a.local@1"), (), "HAS_EFFECT", "s1"),
    ("4 the one that runs others", definition("compose.run@1", takes="compose.request@1", gives="compose.value@1"), (), "NOT_COMPOSABLE", "s0"),
    ("5 another type", definition("a.size@1", "a.last@1"), (), "TYPE_MISMATCH", "s1"),
    ("5 the same form under another name", definition("a.other@1", "a.last@1"), (), "TYPE_MISMATCH", "s1"),
    ("5 the input", definition("a.first@1", takes="a.two@1"), (), "TYPE_MISMATCH", "s0"),
    ("5 a type that is not there", definition("a.first@1", takes="no.such@1"), (), "TYPE_MISMATCH", "s0"),
    ("6 the output is not the last", definition("a.first@1", "a.last@1", output="s0"), (), "NOT_A_SEQUENCE", None),
    ("6 before 7", definition("a.first@1", output="nope", gives="a.two@1"), (), "NOT_A_SEQUENCE", None),
    ("7 the promise", definition("a.first@1", gives="a.two@1"), (), "TYPE_MISMATCH", None),
    ("7 before 8", definition("a.first@1", "a.last@1", gives="a.two@1", calls=1), (), "TYPE_MISMATCH", None),
    ("8 calls", definition("a.first@1", "a.last@1", calls=1), (), "TOO_MANY_CALLS", None)]


@pytest.mark.parametrize("given, hides, code, at", [line[1:] for line in WRONG], ids=[line[0] for line in WRONG])
def test_c2_04_what_is_wrong_is_told_by_check_and_by_run_and_nothing_runs(given, hides, code, at):
    host = Host(hides=hides)
    verdict = host.check(given)
    assert (verdict["valid"], verdict["code"], verdict.get("step")) == (False, code, at)
    answer = host.run(given)
    assert answer == {"protocol": 1, "capability": "compose.run@1", "status": "refused", "reasons": [{"code": code, "message": verdict["message"]}],
                      **({} if at is None else {"step": [at]})}
    assert not host.ran and not [asked for asked in host.asked if asked[0] == "decide"]


@pytest.mark.parametrize("changes, path", [
    ({"compositionVersion": 2}, "/compositionVersion"), ({"compositionVersion": True}, "/compositionVersion"), ({"steps": []}, "/steps"),
    (definition(*["a.first@1"] * 17), "/steps"), ({"extra": 1}, ""), ({"limits": {"maxCalls": 1}}, "/limits"), ({"limits": {"maxCalls": 65, "timeoutMs": 1}}, "/limits/maxCalls"),
    ({"limits": {"maxCalls": 0, "timeoutMs": 1}}, "/limits/maxCalls"), ({"limits": {"maxCalls": 1, "timeoutMs": 0}}, "/limits/timeoutMs"),
    ({"steps": [{"id": "a", "capability": "a.first@1", "from": "$input", "with": {}}]}, "/steps/0"), ({"steps": [{"id": "", "capability": "a.first@1", "from": "$input"}]}, "/steps/0/id")])
def test_c2_01_another_form_is_an_input_of_another_type(changes, path):
    host, given = Host(), {**definition("a.first@1"), **changes}
    for answer, at in ((Client(host.service).check(given), path), (host.run(given), f"/composition{path}")):
        assert (answer["status"], answer["error"]["code"], answer["error"]["path"]) == ("error", "INVALID_INPUT", at)
    assert not host.ran


def test_c2_05_a_hidden_one_is_told_as_one_that_does_not_exist():
    given = definition("a.first@1", "a.last@1")
    without = json.loads(json.dumps(given).replace("a.last@1", "no.such@1"))
    host = Host(hides=("a.last@1",))
    assert host.check(given) == host.check(without) and host.run(given) == host.run(without)
    assert ("a.last@1", "hidden: the mediation does not show it") in host.told


def test_c2_05_with_nothing_connected_only_neutral_ones_are_composed():
    alone = Client(Service([Provider("a", TYPES, (Host().made("a.first@1"), Host().made("a.free@1", neutral=True)))]))
    assert alone.check(definition("a.free@1"))["result"] == {"valid": True}
    assert alone.run(definition("a.first@1"), {"text": ""})["reasons"][0]["code"] == "UNKNOWN_CAPABILITY"


# C2-07 to 12: the run

def test_c2_07_each_step_takes_the_result_of_the_one_before():
    host = Host(says={"a.first@1": lambda value: {"text": value["text"] + "1"}, "a.last@1": lambda value: {"text": value["text"] + "2"}})
    answer = host.run(definition("a.first@1", "a.last@1", "a.first@1"))
    assert answer == {"protocol": 1, "capability": "compose.run@1", "status": "ok", "resultType": "a.one@1", "result": {"text": "x121"}}
    assert [(name, value) for name, value, _ in host.ran] == [("a.first@1", {"text": "x"}), ("a.last@1", {"text": "x1"}), ("a.first@1", {"text": "x12"})]


def test_c2_07_the_type_of_the_result_is_the_one_of_the_definition():
    answer = Host().run(definition("a.first@1", "a.size@1", gives="a.size@1"))
    assert (answer["resultType"], answer["result"]) == ("a.size@1", 1)


def test_c2_08_the_input_is_of_the_type_of_the_definition():
    host = Host()
    assert host.run(definition("a.first@1"), {"text": 1})["error"] == {"code": "INVALID_INPUT", "message": "Expected string", "path": "/input/text"}
    assert host.run(definition("a.first@1", calls=1, gives="a.two@1"), {})["status"] == "refused"  # the definition comes first
    assert not host.ran


def test_c2_09_one_call_has_one_context_and_each_step_is_decided():
    host = Host()
    assert host.run(definition("a.first@1", "a.last@1"))["status"] == "ok"
    assert host.contexts == ["call 1"] and {who for *_, who in host.asked} == {"call 1"}
    assert [name for what, name, _ in host.asked if what == "decide"] == ["a.first@1", "a.last@1"]


def test_c2_09_a_check_gives_no_right_to_a_run():
    host, given = Host(), definition("a.first@1")
    assert host.check(given) == {"valid": True}
    host.hides = ("a.first@1",)
    assert host.run(given)["reasons"][0]["code"] == "UNKNOWN_CAPABILITY" and not host.ran


def test_c2_09_a_check_asks_once_for_each():
    host = Host(both={"definition": definition("a.first@1", "a.last@1")})
    host.check(definition("a.first@1", "a.both@1", "a.first@1", "a.both@1"))
    assert sorted(name for _, name, _ in host.asked) == ["a.both@1", "a.first@1", "a.last@1"]


# The table of 5: what a step answers, and what the composition does. (answer of the step, of the first; and of the last, if it differs)
WHY = ({"code": "BECAUSE", "message": "m"},)
ENDS = {
    "observed": (Outcome("observed", reasons=WHY, details={"n": 1}), {"status": "observed", "reasons": [*WHY]}),
    "denied": (Outcome("denied", reasons=WHY), {"status": "denied", "reasons": [*WHY]}), "refused": (Outcome("refused", reasons=WHY), {"status": "refused", "reasons": [*WHY]}),
    "unknown": (Outcome("unknown", details={"n": 1}), {"status": "unknown", "reasons": []}), "blocked": (Outcome("blocked"), {"status": "blocked", "reasons": []}),
    "pending": (Outcome("pending", operation=ASK), {"status": "pending", "reasons": [], "operation": ASK}),
    "uncertain": (Outcome("uncertain"), {"status": "uncertain", "reasons": []}), "error": (Outcome("error", reasons=WHY), {"status": "error", "error": WHY[0]}),
    "a result of another type": ({"text": 1}, {"status": "error", "error": {"code": "IMPLEMENTATION_FAILED", "message": "It gave no valid answer"}})}
MIDWAY = {"status": "blocked", "reasons": [{"code": "NO_RESULT", "message": "The step only observed, and the next one needs a result"}]}


@pytest.mark.parametrize("name", ENDS)
@pytest.mark.parametrize("last", [False, True], ids=["first", "last"])
def test_c2_10_what_is_not_ok_ends_it_and_feeds_nothing(name, last):
    said, expected = ENDS[name]
    if name == "observed" and not last:
        expected = {**MIDWAY, "reasons": [*MIDWAY["reasons"], *WHY]}  # why it stopped, and then what the step said
    more = {"details": {"n": 1}, "detailsType": "a.why@1"} if isinstance(said, Outcome) and said.details is not ... else {}
    host = Host(says={"a.odd@1": said}, odd={"detailsType": "a.why@1"})
    answer = host.run(definition(*(("a.first@1", "a.odd@1") if last else ("a.odd@1", "a.last@1"))))
    assert answer == {"protocol": 1, "capability": "compose.run@1", **expected, **more, "step": ["s1" if last else "s0"]}
    assert host.names() == (["a.first@1", "a.odd@1"] if last else ["a.odd@1"])


def test_c2_10_a_no_of_the_mediation_ends_it():
    host = Host(denies=("a.last@1",))
    answer = host.run(definition("a.first@1", "a.last@1", "a.first@1"))
    assert (answer["status"], answer["reasons"], answer["step"], host.names()) == ("denied", [{"code": "NO"}], ["s1"], ["a.first@1"])


def test_c2_10_only_a_composition_has_a_step():
    host = Host(says={"a.first@1": Outcome("refused", reasons=({"code": "A", "step": "x"},))})
    assert host.service.invoke("a.first@1", {"text": ""})["error"]["code"] == "IMPLEMENTATION_FAILED"
    assert "step" not in host.service.invoke("a.local@1", {"text": ""})


class Clock:
    """The time passes only when a step says so."""

    def __init__(self, monkeypatch):
        self.now = 0
        monkeypatch.setattr(ctk.service, "monotonic_ns", lambda: self.now)

    def takes(self, ms):
        def run(value):
            self.now += ms * 1_000_000
            return value
        return run


def test_c2_11_a_step_gets_the_time_that_is_left(monkeypatch):
    clock = Clock(monkeypatch)
    host = Host(says={"a.first@1": clock.takes(30), "a.short@1": clock.takes(5)}, short={"limits": {"timeoutMs": 20}},
                both={"definition": definition("a.first@1", "a.last@1", timeout=50)})
    host.run(definition("a.first@1", "a.short@1", "a.both@1", timeout=70))
    assert [(name, left) for name, _, left in host.ran] == [("a.first@1", 70), ("a.short@1", 20), ("a.first@1", 35), ("a.last@1", 5)]


@pytest.mark.parametrize("ms, status", [(99, "ok"), (100, "unknown"), (101, "unknown")])
@pytest.mark.parametrize("names", [("a.slow@1",), ("a.slow@1", "a.last@1")], ids=["last", "first"])
def test_c2_11_a_limit_that_was_reached_is_not_a_result(monkeypatch, ms, status, names):
    host = Host(says={"a.slow@1": Clock(monkeypatch).takes(ms)}, slow={})
    answer = host.run(definition(*names, timeout=100))
    assert answer["status"] == status and host.names() == list(names if status == "ok" else names[:1])
    if status != "ok":
        assert answer == {"protocol": 1, "capability": "compose.run@1", "status": "unknown", "step": ["s0"],
                          "reasons": [{"code": "TIME_LIMIT", "message": "The limit of 100 ms was reached"}]}


@pytest.mark.parametrize("name", ENDS)
@pytest.mark.parametrize("names", [("a.odd@1",), ("a.odd@1", "a.last@1")], ids=["last", "first"])
def test_c2_11_only_an_ok_is_lost_by_being_late(monkeypatch, name, names):
    answers = []
    for ms in (0, 500):
        clock = Clock(monkeypatch)
        host = Host(says={"a.odd@1": lambda value: clock.takes(ms)(ENDS[name][0])}, odd={"detailsType": "a.why@1"})
        answers.append(host.run(definition(*names, timeout=100)))
        assert host.names() == ["a.odd@1"]
    assert answers[0] == answers[1] and answers[0]["status"] != "ok"


def test_c2_12_a_step_that_keeps_or_changes_its_value_changes_nothing():
    kept = []

    def greedy(value):
        kept.append(value)
        value["text"] += "!"
        return value
    given, value = definition("a.first@1", "a.last@1"), {"text": "x"}
    before = deepcopy((given, value))
    host = Host(says={"a.first@1": greedy, "a.last@1": greedy})
    answer = host.run(given, value)
    for one in kept:
        one["text"] = "changed"
    assert answer["result"] == {"text": "x!!"} and (given, value) == before


# C2-13 to 18: a composition that a host installs

BOTH = definition("a.first@1", "a.last@1", calls=2)


def test_c2_13_an_installed_one_is_as_any_other():
    host = Host(both={"definition": BOTH})
    assert host.service.invoke("a.both@1", {"text": "x"}) == {"protocol": 1, "capability": "a.both@1", "status": "ok", "resultType": "a.one@1", "result": {"text": "x"}}
    assert [name for what, name, _ in host.asked if what == "decide"] == ["a.both@1", "a.first@1", "a.last@1"]  # it has a mediation too
    client = Client(host.service)
    assert "a.both@1" in [one["id"] for one in client.list()["result"]["capabilities"]]
    assert client.describe("a.both@1")["result"]["composition"] == BOTH and "composition" not in client.describe("a.first@1")["result"]
    assert "Steps: a.first@1, a.last@1" in client.help("a.both@1")["result"]["text"].splitlines()


def test_c2_13_what_was_given_or_taken_changes_nothing():
    given = deepcopy(BOTH)
    host = Host(both={"definition": given})
    given["steps"].pop()
    Client(host.service).describe("a.both@1")["result"]["composition"]["steps"].clear()
    host.service._registry.binding("a.both@1").definition["steps"].clear()
    assert host.service.invoke("a.both@1", {"text": "x"})["status"] == "ok" and host.names() == ["a.first@1", "a.last@1"]


def test_c2_13_the_digest_of_the_catalog_sees_the_composition():
    def one(given):
        return Client(Host(both={"definition": given}).service).list()["result"]["digest"]
    changed = [one(BOTH), one(definition("a.last@1", "a.first@1", calls=2)), one({**BOTH, "limits": {"maxCalls": 3, "timeoutMs": 60_000}})]
    assert len(set(changed)) == 3 and one(deepcopy(BOTH)) == changed[0]


def test_c2_14_a_no_inside_says_the_whole_way():
    host = Host(denies=("a.last@1",), both={"definition": BOTH}, more={"definition": definition("a.first@1", "a.both@1")})
    answer = host.run(definition("a.more@1"))
    assert (answer["status"], answer["step"]) == ("denied", ["s0", "s1", "s1"])
    alone = host.service.invoke("a.more@1", {"text": ""})
    assert (alone["capability"], alone["step"]) == ("a.more@1", ["s1", "s1"])


def test_c2_14_all_calls_count_at_every_level():
    host = Host(both={"definition": BOTH}, more={"definition": definition("a.first@1", "a.both@1")})
    assert host.check(definition("a.more@1", "a.both@1", calls=8)) == {"valid": True}
    assert host.check(definition("a.more@1", "a.both@1", calls=7))["message"] == "It makes 8 calls, and its limit is 7"
    assert host.run(definition("a.more@1", "a.both@1", calls=8))["status"] == "ok"
    assert len([1 for what, *_ in host.asked if what == "decide"]) == 8


def test_c2_15_one_with_a_hidden_step_is_hidden():
    host = Host(hides=("a.last@1",), both={"definition": BOTH}, more={"definition": definition("a.both@1")})
    without = Host(hides=("a.last@1",))
    client = Client(host.service)
    for name in ("a.both@1", "a.more@1"):
        assert host.service.invoke(name, {"text": ""}) == without.service.invoke(name, {"text": ""})
        assert client.describe(name) == Client(without.service).describe(name) and host.check(definition(name))["code"] == "UNKNOWN_CAPABILITY"
    assert client.list() == Client(without.service).list() and not host.ran
    assert ("a.both@1", "hidden: its step s1 is hidden") in host.told and ("a.more@1", "hidden: its step s0 is hidden") in host.told


BAD = {
    "a step with an effect": ({"definition": definition("a.first@1", "a.local@1")}, "step s1: a.local@1 is local"),
    "a step that is not there": ({"definition": definition("no.such@1")}, "step s0: No such"),
    "another type": ({"definition": definition("a.other@1", "a.last@1")}, "step s1: a.last@1 takes a.one@1, and gets a.two@1"),
    "too many calls": ({"definition": definition("a.first@1", "a.last@1", calls=1)}, "its composition: It makes 2 calls"),
    "one that runs others": ({"definition": definition("compose.run@1", takes="compose.request@1", gives="compose.value@1")}, "is not a step"),
    "itself": ({"definition": definition("a.bad@1")}, "it contains itself"),
    "another form": ({"definition": {**BOTH, "steps": []}}, "composition, at /steps: Too small"),
    "not data": ({"definition": {**BOTH, "steps": (len,)}}, "composition: not data"),
    "neutral over what is not": ({"definition": BOTH, "neutral": True}, "it is neutral, and a.first@1 is not"),
    "an effect": ({"definition": BOTH, "effect": LOCAL}, "a composition is a query"),
    "details of its own": ({"definition": BOTH, "detailsType": "a.why@1"}, "the details of a composition"),
    "more pure than its steps": ({"definition": BOTH, "effects": {"purity": "pure"}}, "it promises more than a.first@1"),
    "more deterministic": ({"definition": BOTH, "effects": {"deterministic": True}}, "it promises more than a.first@1")}


@pytest.mark.parametrize("given, why", BAD.values(), ids=BAD)
def test_c2_16_a_bad_one_refuses_the_whole_catalog(given, why):
    with pytest.raises(RegistryError, match="^provider a: a.bad@1: ") as found:
        Host(bad=given)
    assert why in str(found.value)


def test_c2_16_a_cycle_is_told_by_one_of_its_own():
    with pytest.raises(RegistryError, match="a.(left|right)@1: it contains itself"):
        Host(outside={"definition": definition("a.left@1")}, left={"definition": definition("a.right@1")}, right={"definition": definition("a.left@1")})


def test_c2_16_a_binding_has_one_implementation_and_the_types_of_its_composition():
    made = Host().made("a.both@1", definition=BOTH)
    first, last = Host().made("a.first@1"), Host().made("a.last@1")
    for bad, why in ((Binding(made.descriptor, QUERY, len, definition=BOTH), "two implementations"), (Binding(made.descriptor, QUERY), "no implementation"),
                     (Binding({**made.descriptor, "outputType": "a.two@1"}, QUERY, definition=BOTH), "its types are not the ones")):
        with pytest.raises(RegistryError, match=why):
            Service([Provider("a", TYPES, (first, last, bad))])


def test_c2_16_a_deep_chain_ends_at_the_limit_of_calls():
    chain = {f"n{n}": {"definition": definition("a.first@1" if not n else f"a.n{n - 1}@1", calls=64)} for n in range(1500)}
    with pytest.raises(RegistryError, match="a.n64@1: its composition: It makes 65 calls"):
        Host(**chain)


def test_c2_17_the_order_of_the_providers_does_not_matter():
    first = Provider("a", TYPES, (Host().made("a.first@1"), Host().made("a.last@1")))
    later = Provider("b", {}, (Host().made("b.more@1", definition=definition("b.both@1")), Host().made("b.both@1", definition=BOTH)))
    for order in ([first, later], [later, first]):
        assert Service(order, mediation=Host(), context=lambda: 1).invoke("b.more@1", {"text": "x"})["result"] == {"text": "x"}


# C2-19 and 20: the builder (RC-16)

def test_c2_19_the_builder_gives_the_data_that_a_person_writes():
    page = (ROOT / "README.md").read_text(encoding="utf-8")
    written = json.loads(page.split("```json\n")[1].split("```")[0])
    assert CLEAN == written and digest(CLEAN) == digest(written)
    assert json.loads(json.dumps(CLEAN)) == CLEAN and Client(Service([TEXT])).describe("text.clean@1")["result"]["composition"] == written


def test_c2_19_the_example_of_the_readme_runs():
    names: dict = {}
    exec(next(code for code in (ROOT / "README.md").read_text(encoding="utf-8").split("```python\n") if "client.check" in code).split("```")[0], names)
    assert names["clean"] == CLEAN and names["client"].run(names["clean"], {"text": "  hello  "})["result"] == {"text": "hello"}


def test_c2_19_building_asks_nobody():
    built = compose(step("a", "no.such@1"), input_type="no.type@1", output_type="no.type@1", limits={"maxCalls": 1, "timeoutMs": 1})
    assert Host().check(built.to_definition())["code"] == "UNKNOWN_CAPABILITY"
    held = {"maxCalls": 1, "timeoutMs": 1}
    kept = compose(step("a", "a.first@1"), input_type="a.one@1", output_type="a.one@1", limits=held)
    held["maxCalls"] = 0
    assert kept.to_definition()["limits"]["maxCalls"] == 1


def test_c2_19_what_was_built_does_not_change():
    built = compose(step("a", "a.first@1"), input_type="a.one@1", output_type="a.one@1", limits={"maxCalls": 1, "timeoutMs": 1})
    with pytest.raises(TypeError):
        built.limits["maxCalls"] = 9
    built.to_definition()["limits"]["maxCalls"] = 9
    assert built.to_definition()["limits"]["maxCalls"] == 1


@pytest.mark.parametrize("changes, at", [({"input_type": 1}, "/inputType"), ({"output_type": True}, "/outputType"), ({"limits": {}}, "the root|/limits"),
                                         ({"limits": {"maxCalls": 0, "timeoutMs": 1}}, "/limits/maxCalls"), ({"steps": ()}, "/steps"), ({"steps": (step("", "a.b@1"),)}, "/steps/0/id")])
def test_c2_20_another_form_is_refused_where_it_is_built(changes, at):
    given = {"input_type": "a.one@1", "output_type": "a.one@1", "limits": {"maxCalls": 1, "timeoutMs": 1}, "steps": (step("a", "a.b@1"),), **changes}
    with pytest.raises(ValueError, match=f"not a composition, at ({at}): "):
        compose(*given.pop("steps"), **given)


@pytest.mark.parametrize("made, error", [
    (lambda: compose(step("a", "b"), input_type="a", output_type="a", limits=1), TypeError),
    (lambda: step("a", len), TypeError), (lambda: step(lambda: 1, "a.first@1"), TypeError), (lambda: compose(len, input_type="a", output_type="a", limits={}), TypeError),
    (lambda: compose({"id": "a"}, input_type="a", output_type="a", limits={}), TypeError), (lambda: compose(step("a", "b"), input_type=str, output_type="a", limits={}), NotData),
    (lambda: compose(step("a", "b"), input_type="a", output_type="a", limits={"maxCalls": len}), NotData)])
def test_c2_20_what_is_not_data_is_refused_and_not_converted(made, error):
    with pytest.raises(error):
        made()


def test_c2_20_an_ad_hoc_one_and_an_installed_one_answer_the_same():
    client = Client(Service([TEXT]))
    for value in ({"text": "  e\u0301 "}, {"text": ""}):
        assert {**client.run(CLEAN, value), "capability": ""} == {**client.invoke("text.clean@1", value), "capability": ""}


# C2-21 (RC-08 and 17): the second domain

def loaded():
    spec = importlib.util.spec_from_file_location("documents", ROOT / "examples/documents.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_c2_21_a_second_domain_composes_with_the_first():
    documents = loaded()
    client = Client(Service([documents.DOCUMENTS, TEXT], mediation=documents.Reader(), context=lambda: "a visitor"))
    assert client.invoke("documents.size@1", {"name": "poem"})["result"] == {"words": 3}
    assert client.invoke("documents.size@1", {"name": "none"}) == {"protocol": 1, "capability": "documents.size@1", "status": "error",
                                                                   "error": {"code": "NO_DOCUMENT"}, "step": ["read"]}
    assert client.run(documents.SIZED.to_definition(), {"name": "diary"})["reasons"] == [{"code": "PRIVATE"}]
    alone = Client(Service([documents.DOCUMENTS, TEXT]))
    assert [one["id"] for one in alone.list(namespace="documents")["result"]["capabilities"]] == ["documents.count@1"]


# C2-22: the shell, which is another thing

def shell(line):
    run = f"{shlex.quote(sys.executable)} {shlex.quote(str(ROOT / 'examples/documents.py'))}"
    done = subprocess.run(["bash", "-c", f"set -o pipefail; t() {{ {run} \"$@\"; }}; {line}"], capture_output=True, text=True,
                          env={"PYTHONPATH": str(ROOT / "src"), "PATH": os.environ["PATH"]}, stdin=subprocess.DEVNULL)
    return done.returncode, done.stdout, [json.loads(one) for one in done.stderr.splitlines()]


def test_c2_22_values_go_through_a_pipe():
    assert shell("""t documents.read@1 --value '{"name": "poem"}' | t text.clean@1 --value | t documents.count@1 --value""") == (0, '{"words": 3}\n', [])
    request = shlex.quote(json.dumps({"composition": CLEAN, "input": {"text": " a "}}))
    assert shell(f"t compose.run@1 --value {request} | t documents.count@1 --value") == (0, '{"words": 1}\n', [])


def test_c2_22_a_failure_reaches_the_end_of_the_pipe_without_a_value():
    code, out, told = shell("""t documents.read@1 --value '{"name": "diary"}' | t text.clean@1 --value | t documents.count@1 --value""")
    assert (code, out) == (1, "") and sorted(one["status"] for one in told) == ["denied", "error", "error"]
    assert {one["error"]["code"] for one in told if "error" in one} == {"NOT_DATA"}


def test_c2_22_a_pipe_sees_the_form_and_a_composition_sees_the_type():
    """The same two capabilities: what one gives has the form, and not the type, of what the other takes."""
    host = Host()
    first = host.service.invoke("a.other@1", {"text": "x"})  # what --value would write, the next one would take
    assert host.service.invoke("a.last@1", first["result"])["status"] == "ok"
    host.ran.clear()
    assert host.check(definition("a.other@1", "a.last@1"))["code"] == "TYPE_MISMATCH"
