"""The registry (C1-08 to 13), and the core that depends on nothing (RC-17)."""
from __future__ import annotations

import ast
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest

import ctk
from ctk import LOCAL, QUERY, SENSITIVE, Binding, Provider, Registry, RegistryError

TEXT = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"], "additionalProperties": False}


def shown(**changes):
    whole = {"id": "text.trim@1", "descriptorVersion": 1, "description": "Without the spaces around it.", "inputType": "text.value@1",
             "outputType": "text.value@1", "effects": {"class": QUERY}, **changes}
    return {key: value for key, value in whole.items() if value is not ...}


def bound(effect=QUERY, run=lambda value, call: value, neutral=False, **changes):
    return Binding(shown(**changes), effect, run, neutral)


def provider(*bindings, name="text", types=None):
    return Provider(name, {"text.value@1": TEXT} if types is None else types, bindings)


# C1-08

@pytest.mark.parametrize("name", ["text.trim@1", "a.b.c@10", "a_b.c-d@2", "a1.b2@99", "text.type@1"])
def test_c1_08_an_id_has_segments_and_a_version(name):
    assert Registry([provider(bound(id=name))]).ids() == (name,)
    Registry([provider(types={name: TEXT})])


@pytest.mark.parametrize("name", ["text.trim", "trim@1", "text.trim@0", "text.trim@01", "text.trim@", "text.trim@latest", "Text.trim@1", "text..trim@1", ".trim@1",
                                  "text.1trim@1", "text._trim@1", "text.trim@1\n", " text.trim@1", "text.trim@１", "téxt.trim@1", "", None, 1])
def test_c1_08_anything_else_is_refused(name):
    with pytest.raises(RegistryError, match="provider text.*not an ID"):
        Registry([provider(bound(id=name))])
    with pytest.raises(RegistryError, match="provider text: type.*not an ID"):
        Registry([provider(types={name: TEXT})])


# C1-09

def test_c1_09_nothing_that_was_given_or_taken_changes_the_registry():
    descriptor, schema = shown(examples=[{"text": " a "}]), {**TEXT, "required": ["text"]}
    registry = Registry([Provider("text", {"text.value@1": schema}, (Binding(descriptor, QUERY, len),))])
    before = deepcopy((registry.binding("text.trim@1"), registry.schema("text.value@1")))
    for held in (descriptor, registry.binding("text.trim@1").descriptor):
        held["effects"]["class"] = SENSITIVE
        held["examples"].append(1)
    for held in (schema, registry.schema("text.value@1")):
        held["required"].append("more")
    assert (registry.binding("text.trim@1"), registry.schema("text.value@1")) == before


def test_c1_09_what_is_not_there_has_no_binding():
    assert Registry([]).binding("text.trim@1") is None and Registry([]).ids() == ()


# C1-10

@pytest.mark.parametrize("changes", [
    {"detailsType": "text.value@1"}, {"limits": {"timeoutMs": 1}}, {"examples": []}, {"examples": [{"text": ""}]}, {"deprecated": {"message": "old"}},
    {"effects": {"class": QUERY, "purity": "pure", "deterministic": False}}])
def test_c1_10_a_descriptor_can_say_more(changes):
    registry = Registry([provider(bound(**changes))])
    assert registry.binding("text.trim@1").descriptor == shown(**changes)


@pytest.mark.parametrize("changes, where", [
    *(({key: ...}, key) for key in ("descriptorVersion", "description", "inputType", "outputType", "effects")),
    ({"schema": TEXT}, "schema"), ({"inputSchema": TEXT}, "inputSchema"), ({"inputType": TEXT}, "inputType"), ({"mode": "observe"}, "mode"),
    ({"descriptorVersion": True}, "descriptorVersion"), ({"descriptorVersion": 2}, "descriptorVersion"),
    ({"descriptorVersion": "1"}, "descriptorVersion"), ({"description": None}, "description"), ({"effects": QUERY}, "effects"), ({"effects": {}}, "class"),
    ({"effects": {"class": "read"}}, "class"), ({"effects": {"class": QUERY, "mode": "observe"}}, "mode"), ({"effects": {"class": QUERY, "purity": "impure"}}, "purity"),
    ({"effects": {"class": QUERY, "deterministic": 1}}, "deterministic"), ({"limits": {"timeoutMs": 0}}, "timeoutMs"), ({"limits": {"timeoutMs": True}}, "timeoutMs"),
    ({"limits": {"timeoutMs": 1.5}}, "timeoutMs"), ({"limits": {"maxInputBytes": 1}}, "maxInputBytes"), ({"examples": {}}, "examples"),
    ({"deprecated": True}, "deprecated"), ({"deprecated": {}}, "message"), ({"deprecated": {"message": "old", "since": "1"}}, "since")])
def test_c1_10_a_descriptor_is_closed(changes, where):
    with pytest.raises(RegistryError, match=f"provider text: text.trim@1: descriptor, at [a-zA-Z/]*{where}:"):
        Registry([provider(bound(**changes))])


def test_c1_10_a_replacement_is_another_capability():
    with pytest.raises(RegistryError, match="provider text: text.trim@1: it is its own replacement"):
        Registry([provider(bound(deprecated={"message": "old", "replacement": "text.trim@1"}))])


def test_c1_10_bindings_that_can_be_read_only_once_are_checked_too():
    old = bound(deprecated={"message": "old", "replacement": "text.strip@1"})
    with pytest.raises(RegistryError, match="text.strip@1 is not registered"):
        Registry([Provider("text", {"text.value@1": TEXT}, iter([old]))])


@pytest.mark.parametrize("effect", [LOCAL, SENSITIVE])
def test_c1_10_what_has_an_effect_is_not_pure(effect):
    with pytest.raises(RegistryError, match="not pure"):
        Registry([provider(bound(effect, effects={"class": effect, "purity": "pure"}))])


def test_c1_10_a_replacement_is_of_the_catalog():
    old = bound(deprecated={"message": "old", "replacement": "text.strip@1"})
    with pytest.raises(RegistryError, match="text.strip@1 is not registered"):
        Registry([provider(old)])
    assert Registry([provider(old), provider(bound(id="text.strip@1"), name="later", types={})]).ids() == ("text.strip@1", "text.trim@1")


@pytest.mark.parametrize("descriptor", [None, [], "text.trim@1", {"id": ("a",)}, {1: 2}])
def test_c1_10_what_is_not_a_descriptor_is_refused(descriptor):
    with pytest.raises(RegistryError, match="provider text"):
        Registry([provider(Binding(descriptor, QUERY, len))])


# C1-11 and 13

@pytest.mark.parametrize("told", [QUERY, LOCAL, SENSITIVE])
@pytest.mark.parametrize("effect", [QUERY, LOCAL, SENSITIVE])
def test_c1_11_the_class_of_effect_is_the_one_of_the_code(effect, told):
    given = [provider(bound(effect, effects={"class": told}))]
    if effect != told:
        with pytest.raises(RegistryError, match="class of effect"):
            Registry(given)
    else:  # C1-13: one with an effect is registered too
        assert Registry(given).binding("text.trim@1").effect == effect


@pytest.mark.parametrize("effect, neutral, taken", [
    (QUERY, True, True), (QUERY, False, True), (LOCAL, True, False), (SENSITIVE, True, False), (QUERY, "no", False), (QUERY, 1, False), (LOCAL, False, True)])
def test_c1_11_only_a_query_is_neutral(effect, neutral, taken):
    given = [provider(bound(effect, neutral=neutral, effects={"class": effect}))]
    if taken:
        assert Registry(given).binding("text.trim@1").neutral is neutral
    else:
        with pytest.raises(RegistryError, match="neutral"):
            Registry(given)


# C1-12

@pytest.mark.parametrize("bad, why", [
    (provider(bound(), name="other", types={}), "provider other: capability text.trim@1: registered twice"),
    (provider(name="other"), "provider other: type text.value@1: registered twice"),
    (provider(bound(id="a.b@1", inputType="no.type@1"), name="other", types={}), "provider other: a.b@1: inputType no.type@1 is not registered"),
    (provider(bound(id="a.b@1", outputType="no.type@1"), name="other", types={}), "provider other: a.b@1: outputType no.type@1 is not registered"),
    (provider(bound(id="a.b@1", detailsType="no.type@1"), name="other", types={}), "provider other: a.b@1: detailsType no.type@1 is not registered"),
    (provider(bound(id="a.b@1", examples=[{"text": "a"}, {"text": 1}]), name="other", types={}), "provider other: a.b@1: example 1, at /text: Expected string"),
    (provider(bound(id="a.b@1", run=None), name="other", types={}), "provider other: a.b@1: it has no implementation"),
    (provider(name="other", types={"a.b@1": {"type": "string", "pattern": "a"}}), "provider other: type a.b@1: at the root: not in the profile: pattern")])
def test_c1_12_one_thing_wrong_refuses_the_whole_catalog(bad, why):
    with pytest.raises(RegistryError) as told:
        Registry([provider(bound()), bad])
    assert str(told.value) == why


def test_c1_12_a_type_can_be_of_a_later_provider():
    assert Registry([provider(bound(), types={}), provider(name="later")]).ids() == ("text.trim@1",)


# RC-17

def test_rc_17_the_package_does_not_offer_a_check_that_trusts_its_input():
    assert "problem" not in ctk.__all__ and not hasattr(ctk, "problem")


def test_rc_17_the_core_imports_only_itself_and_the_standard_library():
    files = sorted(Path(ctk.__file__).parent.rglob("*.py"))
    assert files
    for file in files:
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module] if isinstance(node, ast.ImportFrom) and not node.level else []
            for name in names:
                assert name.partition(".")[0] in sys.stdlib_module_names, f"{file.name}: {name}"


def test_c1_33_importing_the_package_loads_only_the_core():
    code = "import sys, ctk; print(*sorted(name for name in sys.modules if name.partition('.')[0] == 'ctk'))"
    loaded = subprocess.run([sys.executable, "-c", code], env={"PYTHONPATH": str(Path(ctk.__file__).parents[1])}, capture_output=True, text=True, check=True)
    assert loaded.stdout.split() == ["ctk", "ctk.composition", "ctk.outcome", "ctk.reflection", "ctk.registry", "ctk.schema", "ctk.service"]
