"""Reflection (C1-22 to 26; RC-02, 03 and 17): it says what the registry says, to whom would be served."""
from __future__ import annotations

import json
import shlex

import pytest

from ctk import LOCAL, QUERY, Binding, Provider, Service, digest

VALUE = {"type": "object", "properties": {"text": {"type": "string", "description": "Any text"}, "times": {"type": ["integer", "null"]},
                                          "how": {"enum": ["a", None]}}, "required": ["text"], "additionalProperties": False}
TYPES = {"text.value@1": VALUE, "text.size@1": {"type": "number"}, "text.why@1": {"type": "object"}}
OWN = ["compose.check@1", "compose.run@1", "reflect.describe@1", "reflect.help@1", "reflect.list@1", "reflect.validate@1"]


def never(*_):
    raise AssertionError("it was run")


def made(name, neutral=True, effect=QUERY, run=never, **more):
    return Binding({"id": name, "descriptorVersion": 1, "description": f"About {name}.", "inputType": "text.value@1", "outputType": "text.size@1",
                    "effects": {"class": effect}, **more}, effect, run, neutral)


SECRET = {"text.secret@1": made("text.secret@1", neutral=False, effect=LOCAL)}
OPEN = [made("text.trim@1", detailsType="text.why@1", limits={"timeoutMs": 9}, examples=[{"text": "it's"}],
             deprecated={"message": "Old.", "replacement": "text.secret@1"}), made("textbook.read@1"), made("text.deep.cut@2", neutral=False)]


class Shows:
    """It shows only what it was given."""

    def __init__(self, *names):
        self.names = names

    def visible(self, context, descriptor):
        return descriptor["id"] in self.names

    decide = never


def service(*bindings, mediation=Shows("text.secret@1", "text.deep.cut@2"), context=lambda: "someone", types=TYPES, diagnose=None):
    return Service([Provider("text", types, bindings or (*OPEN, *SECRET.values()))], mediation=mediation, context=context, diagnose=diagnose)


def asked(served, name, value):
    answer = served.invoke(f"reflect.{name}@1", value)
    assert answer["status"] == "ok", answer
    return answer["result"]


def ids(served, **value):
    return [one["id"] for one in asked(served, "list", value)["capabilities"]]


def fails(*_):
    raise RuntimeError


class Fails:
    visible = fails


BLIND = {"no context": {"context": None}, "a null context": {"context": lambda: None}, "no mediation": {"mediation": None}, "it fails": {"mediation": Fails()},
         "it shows nothing": {"mediation": Shows()}}


# C1-22

def test_c1_22_the_ones_of_the_core_are_there_with_nothing_connected():
    empty = Service([])
    assert ids(empty) == OWN
    for name in OWN:
        described = asked(empty, "describe", {"capability": name})
        for example in described["capability"]["examples"]:  # each example works
            assert empty.invoke(name, example)["status"] == "ok"


# C1-23

@pytest.mark.parametrize("given", BLIND.values(), ids=BLIND)
def test_c1_23_only_the_neutral_ones_are_shown(given):
    served = service(**given)
    assert ids(served) == [*OWN, "text.trim@1", "textbook.read@1"]
    assert "secret" not in json.dumps([asked(served, "list", {}), asked(served, "describe", {"capability": "text.trim@1"}),
                                       asked(served, "help", {"capability": "text.trim@1"})])


@pytest.mark.parametrize("given", BLIND.values(), ids=BLIND)
@pytest.mark.parametrize("more", [{}, {"input": {"text": "a"}}, {"input": 1}])
def test_c1_23_a_hidden_one_is_told_as_one_that_does_not_exist(given, more):
    served = service(**given)
    without = service(made("text.trim@1"), **given)
    for name in ("validate",) if more else ("describe", "help"):
        hidden = served.invoke(f"reflect.{name}@1", {"capability": "text.secret@1", **more})
        assert hidden == without.invoke(f"reflect.{name}@1", {"capability": "text.secret@1", **more})
        assert hidden == served.invoke(f"reflect.{name}@1", {"capability": "no.such@1", **more})
        assert hidden["error"] == served.invoke("text.secret@1", {})["error"] == {"code": "UNKNOWN_CAPABILITY", "message": "No such capability here"}


def test_c1_23_whoever_sees_it_gets_all_of_it():
    served = service()
    assert "text.secret@1" in ids(served)
    assert asked(served, "describe", {"capability": "text.secret@1"})["capability"]["effects"] == {"class": LOCAL}
    assert asked(served, "describe", {"capability": "text.trim@1"})["capability"]["deprecated"] == {"message": "Old.", "replacement": "text.secret@1"}
    assert "Deprecated: Old. Use text.secret@1." in asked(served, "help", {"capability": "text.trim@1"})["text"]


def test_c1_23_what_failed_in_a_list_is_told_to_the_host():
    told = []
    ids(service(mediation=Fails(), diagnose=lambda *all: told.append(all[:2])))
    assert ("text.deep.cut@2", "hidden: the mediation failed") in told


def test_c1_23_a_list_asks_once_for_each_and_a_hidden_replacement_is_no_news():
    class Counts(Shows):
        def visible(self, context, descriptor):
            asked_for.append(descriptor["id"])
            return super().visible(context, descriptor)
    asked_for, told = [], []
    hidden = [made("text.secret@1", neutral=False), *(made(f"text.old{n}@1", deprecated={"message": "Old.", "replacement": "text.secret@1"}) for n in range(3))]
    for mediation, times in ((Counts(), 1), (Counts("text.secret@1"), 1), (None, 0)):
        served = service(*hidden, mediation=mediation, diagnose=lambda *all: told.append(all))
        for name, value in (("list", {}), ("describe", {"capability": "text.old0@1"}), ("help", {"capability": "text.old0@1"})):
            asked_for.clear()
            asked(served, name, value)
            assert asked_for == ["text.secret@1"] * times and told == []


def test_c1_23_a_mediation_that_changes_its_mind_gives_one_answer():
    class Once(Shows):
        def visible(self, *_):
            self.names = (*self.names, 1)
            return len(self.names) == 1
    old = made("text.old@1", deprecated={"message": "Old.", "replacement": "text.secret@1"})
    both = (made("text.secret@1", neutral=False), old)
    assert asked(service(*both, mediation=Once()), "list", {}) == asked(service(*both, mediation=Shows("text.secret@1")), "list", {})


@pytest.mark.parametrize("name", ["list", "describe"])
def test_c1_23_a_replacement_that_could_not_be_judged_is_told(name):
    told = []
    served = service(made("text.secret@1", neutral=False), made("text.old@1", deprecated={"message": "Old.", "replacement": "text.secret@1"}),
                     mediation=Fails(), diagnose=lambda *all: told.append(all[:2]))
    asked(served, name, {} if name == "list" else {"capability": "text.old@1"})
    assert told == [("text.secret@1", "hidden: the mediation failed")]


# C1-24

@pytest.mark.parametrize("value, found", [
    ({"namespace": "text"}, ["text.deep.cut@2", "text.secret@1", "text.trim@1"]), ({"namespace": "text."}, ["text.deep.cut@2", "text.secret@1", "text.trim@1"]),
    ({"namespace": "text.deep"}, ["text.deep.cut@2"]), ({"namespace": "tex"}, []), ({"namespace": "text.trim"}, []), ({"namespace": "."}, []),
    ({"class": LOCAL}, ["text.secret@1"]), ({"class": QUERY, "namespace": "text"}, ["text.deep.cut@2", "text.trim@1"]), ({"class": "sensitive"}, [])])
def test_c1_24_the_list_is_filtered(value, found):
    assert ids(service(), **value) == found


def test_c1_24_the_order_and_the_digest_are_of_the_catalog_and_not_of_the_call():
    whole = asked(service(), "list", {})
    names = [one["id"] for one in whole["capabilities"]]
    assert names == sorted(names)
    assert asked(service(*reversed([*OPEN, *SECRET.values()])), "list", {}) == whole
    assert asked(service(), "list", {"namespace": "text"})["digest"] == whole["digest"]
    assert whole["capabilities"][-2] == {"id": "text.trim@1", "description": "About text.trim@1.", "class": QUERY, "deprecated": True}


def test_c1_24_the_digest_changes_with_what_is_seen_and_with_the_contract_only():
    def one(changed=None, given=None, **more):
        return asked(service(made("text.trim@1", **more), types={**TYPES, **(changed or {})}, **(given or {})), "list", {})["digest"]
    was = one()
    assert one(examples=[{"text": "a"}]) == was == one({"text.more@1": {"type": "null"}})  # a type that nothing uses
    assert one(run=len) == was
    changed = [one({"text.value@1": {**VALUE, "minProperties": 1}}), one({"text.size@1": {"type": "integer"}}), one(limits={"timeoutMs": 1}),
               one(detailsType="text.why@1"), one(deprecated={"message": "Old."})]
    assert len({was, *changed}) == 6
    assert asked(service(), "list", {})["digest"] != asked(service(mediation=None), "list", {})["digest"]


def test_c1_24_an_example_with_a_fraction_does_not_stop_the_digest():
    served = service(Binding({**made("text.half@1").descriptor, "inputType": "text.size@1", "examples": [0.5]}, QUERY, never, True))
    assert "text.half@1" in ids(served)
    assert "Example: text.half@1 0.5" in asked(served, "help", {"capability": "text.half@1"})["text"]


# C1-25

def test_c1_25_describe_brings_the_types_with_their_digests():
    found = asked(service(), "describe", {"capability": "text.trim@1"})
    assert found == {"capability": OPEN[0].descriptor, **{key: {"id": name, "digest": digest(TYPES[name]), "schema": TYPES[name]} for key, name in
                                                          (("input", "text.value@1"), ("output", "text.size@1"), ("details", "text.why@1"))}}
    assert "details" not in asked(service(), "describe", {"capability": "textbook.read@1"})


@pytest.mark.parametrize("value, verdict", [
    ({"text": "a"}, {"valid": True}), ({}, {"valid": False, "message": "Required property missing", "path": "", "property": "text"}),
    ({"text": 1}, {"valid": False, "message": "Expected string", "path": "/text"}), (None, {"valid": False, "message": "Expected object", "path": ""})])
def test_c1_25_validate_runs_nothing(value, verdict):
    for name in ("text.trim@1", "text.secret@1"):  # ``never`` fails if it is run
        assert asked(service(), "validate", {"capability": name, "input": value}) == verdict


@pytest.mark.parametrize("value", [{"capability": "text.trim@1"}, {"capability": "text.trim@1", "input": {}, "mode": 1}, {"input": {}, "mode": 1}])
def test_c1_25_validate_takes_a_name_and_an_input_only(value):
    assert service().invoke("reflect.validate@1", value)["error"]["code"] == "INVALID_INPUT"


# C1-26

def test_c1_26_help_is_made_from_the_contract():
    text = asked(service(mediation=None), "help", {"capability": "text.trim@1"})["text"]
    assert text.splitlines() == [
        "text.trim@1 (query)", "About text.trim@1.", "Deprecated: Old.", "Time limit: 9 ms", "Input: text.value@1", "  text: string. Any text",
        "  times: integer or null, optional", '  how: one of "a", null, optional', "Output: text.size@1", "  number",
        "Details, when there is no result: text.why@1", "  any property", "Example: text.trim@1 '{\"text\": \"it'\"'\"'s\"}'"]
    assert shlex.split(text.splitlines()[-1])[1:] == ["text.trim@1", '{"text": "it\'s"}']


@pytest.mark.parametrize("schema, lines", [
    ({"type": "object", "properties": {}}, ["any property"]), ({"type": "object"}, ["any property"]),
    ({"type": "object", "additionalProperties": False}, ["nothing"]), ({"type": "object", "maxProperties": 0}, ["nothing"]),
    ({"type": "object", "required": ["x"]}, ["x: any value", "any other property"]),
    ({"type": "object", "required": ["x"], "maxProperties": 1}, ["x: any value"]),
    ({"type": ["object", "null"], "properties": {"a": {"type": "string"}}, "additionalProperties": False}, ["a: string, optional", "or null, in place of the object"]),
    ({"type": ["null", "array"]}, ["null or array"]), ({"const": {"a": 1}}, ['one of {"a": 1}']), ({"type": "object", "enum": [{}]}, ["one of {}"])])
def test_c1_26_help_says_what_the_type_takes(schema, lines):
    served = service(made("text.trim@1"), types={**TYPES, "text.value@1": schema})
    text = asked(served, "help", {"capability": "text.trim@1"})["text"].splitlines()
    assert text[text.index("Input: text.value@1") + 1:text.index("Output: text.size@1")] == [f"  {line}" for line in lines]


def test_rc_17_a_new_provider_is_in_everything_without_a_change():
    served = Service([Provider("jobs", {"jobs.none@1": {"type": "object", "properties": {}, "additionalProperties": False}}, (
        Binding({"id": "jobs.count@1", "descriptorVersion": 1, "description": "How many.", "inputType": "jobs.none@1", "outputType": "jobs.none@1",
                 "effects": {"class": QUERY}}, QUERY, lambda value, call: value, True),))])
    assert ids(served) == sorted(["jobs.count@1", *OWN])
    assert asked(served, "help", {"capability": "jobs.count@1"})["text"].splitlines()[2:] == ["Input: jobs.none@1", "  nothing", "Output: jobs.none@1", "  nothing"]
    assert served.invoke("jobs.count@1", {})["result"] == {}
