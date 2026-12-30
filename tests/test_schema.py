"""JSON as data (C1-01, 02, 04 and 07) and the profile of schemas (C1-03 to 07)."""
from __future__ import annotations

import collections
import enum
import hashlib
import json
import random
import time

import pytest
from jsonschema import Draft202012Validator

from ctk import BadSchema, NotData, checked_schema, digest, loads, snapshot
from ctk import schema as module
from ctk.schema import MAX_BYTES, MAX_INT, problem


# C1-01

@pytest.mark.parametrize("text, why", [
    ('{"a": 1, "a": 1}', "repeated"), ('{"a": 1, "\\u0061": 2}', "repeated"), ("[NaN]", "NaN"), ("-Infinity", "Infinity"), ("", "not JSON"),
    ("{'a': 1}", "not JSON"), ("[1,]", "not JSON"), ("1 2", "not JSON"), ("[1", "not JSON"), ("]" * 9, "not JSON"), ("01", "not JSON"),
    ('"\\ud800"', "half"), ('"\ud800"', "half"), (b'"\xff"', "UTF-8"), ('"a\nb"', "not JSON"), ('"never ends', "not JSON"),
    ("\ufeff{}", "not JSON")])
def test_c1_01_what_is_not_strict_json_is_refused(text, why):
    with pytest.raises(NotData, match=why):
        loads(text)


def test_c1_01_text_and_bytes_give_the_same_value():
    text = '{"a": ["\\ud83d\\ude00", "é", true, null, -3, 0.5]}'
    assert loads(text) == loads(text.encode()) == {"a": ["😀", "é", True, None, -3, 0.5]}


@pytest.mark.parametrize("fits, over, why", [
    ('"' + "a" * (MAX_BYTES - 2) + '"', '"' + "a" * (MAX_BYTES - 1) + '"', "large"),
    ('"' + "é" * (MAX_BYTES // 2 - 1) + '"', '"' + "é" * (MAX_BYTES // 2) + '"', "large"),  # bytes, and not characters
    ("[" * 32 + "]" * 32, "[" * 33 + "]" * 33, "deep"),
    ('{"a":' * 31 + "{}" + "}" * 31, '{"a":' * 32 + "{}" + "}" * 32, "deep"),
    (json.dumps([0] * 19_999), json.dumps([0] * 20_000), "many"),
    (json.dumps([[]] * 19_999), json.dumps([[]] * 20_000), "many"),
    (json.dumps([[0]] * 9_999 + [0]), json.dumps([[0]] * 10_000), "many"),
    (json.dumps({str(n): "," for n in range(19_999)}), json.dumps({str(n): "," for n in range(20_000)}), "many"),
    (json.dumps(["[" * 40, '"[{' * 40, "\\"]), "[" * 100_000, "deep")])  # a mark inside a text is not one
def test_c1_01_the_limits_are_told_before_any_value_is_built(monkeypatch, fits, over, why):
    loads(fits)
    monkeypatch.setattr(module.json, "loads", lambda *_, **__: pytest.fail("a value was built"))
    with pytest.raises(NotData, match=why):
        loads(over)


@pytest.mark.parametrize("text", ['"' + '\\"' * 500_000, "[]" * 500_000, "1 " * 500_000, "\\" * 1_000_000, "0." + "0" * 1_000_000 + "1"],
                         ids=["quotes", "lists", "numbers", "bars", "digits"])
def test_c1_01_a_hostile_text_is_refused_in_linear_time(text):
    started = time.perf_counter()
    with pytest.raises(NotData):
        loads(text)
    assert time.perf_counter() - started < 5  # it takes a part of a second; a quadratic one takes minutes


@pytest.mark.parametrize("given", [None, 1, ["{}"], memoryview(b"{}"), bytearray(b"{}")], ids=lambda v: type(v).__name__)
def test_c1_01_what_is_not_a_text_is_refused(given):
    with pytest.raises(NotData, match="not a text"):
        loads(given)


def test_c1_01_a_huge_text_is_refused_before_it_is_encoded():
    class Huge(str):
        def encode(self, *_):
            pytest.fail("it was encoded")
    with pytest.raises(NotData, match="large"):
        loads(Huge("a" * (MAX_BYTES + 1)))


# C1-02

class Text(str):
    pass


class Fraction(float):
    pass


class Level(enum.IntEnum):
    ONE = 1


@pytest.mark.parametrize("value", [
    (1, 2), {"a": (1,)}, {1: "a"}, {True: 1}, {None: 1}, {1: 1, "1": 1}, len, {"a": {1, 2}}, float("nan"), float("inf"), b"a", "\ud800",
    MAX_INT + 1, Text("a"), collections.OrderedDict(a=1), 10**5000,
    Level.ONE, [Fraction(1.5)], {Text("a"): 1}, {"a": {Text("a"): 1}}], ids=lambda v: type(v).__name__)
def test_c1_02_a_value_that_json_would_change_is_refused(value):
    with pytest.raises(NotData):
        snapshot(value)


def test_c1_02_what_contains_itself_or_is_too_deep_is_refused():
    loop: list = []
    loop.append(loop)
    deep: list = []
    for _ in range(100_000):
        deep = [deep]
    for value in (loop, deep):
        with pytest.raises(NotData):
            snapshot(value)
    while deep:  # one level at a time: some versions of Python cannot free it at once
        deep = deep.pop()


def test_c1_02_a_copy_is_of_nobody_else_and_keeps_the_order():
    given = {"b": [1.0, {"c": None}], "a": True}
    copy = snapshot(given)
    assert copy == given and list(copy) == ["b", "a"] and type(copy["b"][0]) is int
    given["b"][1]["c"] = 1
    assert copy["b"][1] == {"c": None}


# C1-04

@pytest.mark.parametrize("text, value", [
    ("1.0", 1), ("1e0", 1), ("1", 1), ("-0.0", 0), ("-0", 0), ("0e999999999999999999999", 0), ("9007199254740991", MAX_INT),
    ("-9007199254740991.0", -MAX_INT), ("90071992547409.91e2", MAX_INT), ("100e-2", 1)])
def test_c1_04_a_number_without_a_fraction_is_the_integer(text, value):
    assert loads(text) == value and type(loads(text)) is int and str(loads(text)) == str(value)


@pytest.mark.parametrize("text", ["0.1", "-2.5", "5e-324", "4503599627370495.5"])
def test_c1_04_a_fraction_is_the_nearest_double(text):
    assert loads(text) == float(text) and type(loads(text)) is float


@pytest.mark.parametrize("text", [
    "9007199254740992", "-9007199254740992", "9007199254740992.0", "9007199254740991.4", "9007199254740990.9999999", "1e-400", "-1e-400",
    "1e16", "1e400", "1e999999999999999999999", "1e-999999999999999999999", "1" * 5000, "1.00000000000000000000000000000000000001"])
def test_c1_04_a_number_that_would_be_another_is_refused(text):
    with pytest.raises(NotData, match="number"):
        loads(text)


ZEROS = {"false": False, "0": 0, "null": None, "''": "", "[]": [], "{}": {}}


@pytest.mark.parametrize("name", ZEROS)
@pytest.mark.parametrize("keyword", ["const", "enum"])
def test_c1_04_the_empty_values_are_all_different(keyword, name):
    schema = checked_schema({keyword: ZEROS[name] if keyword == "const" else [ZEROS[name]]})
    assert [other for other, value in ZEROS.items() if problem(value, schema) is None] == [name]
    nested = checked_schema({keyword: [ZEROS[name]] if keyword == "const" else [[ZEROS[name]]]})
    assert [other for other, value in ZEROS.items() if problem([value], nested) is None] == [name]


@pytest.mark.parametrize("schema", [{"type": "integer"}, {"type": "number"}, {"type": "number", "minimum": 0}, {"const": 1}, {"enum": [1, 0]}])
def test_c1_04_a_boolean_is_not_a_number(schema):
    assert problem(True, checked_schema(schema)) and not problem(1, checked_schema(schema))


# C1-03

EVERY = {"$schema": module.DIALECT, "title": "t", "description": "d", "type": "object", "required": ["a"], "minProperties": 1, "maxProperties": 9,
         "additionalProperties": False, "properties": {
             "a": {"type": ["string", "null"], "minLength": 0, "maxLength": 3, "enum": ["x", None]},
             "b": {"type": ["null", "array"], "items": {"type": "integer", "minimum": -1, "maximum": 1}, "minItems": 0, "maxItems": 2},
             "c": {"const": {"deep": [1, False]}}, "d": {"type": "boolean"}, "e": {"type": "null"}, "f": {"type": "number", "maximum": 2.0}}}


def test_c1_03_every_word_of_the_profile_is_taken():
    assert checked_schema(EVERY) == EVERY
    words = {word for schema in (EVERY, *EVERY["properties"].values(), EVERY["properties"]["b"]["items"]) for word in schema}
    assert words == module.KEYS


@pytest.mark.parametrize("schema, why", [
    *(({"type": "string", word: value}, word) for word, value in {
        "pattern": "a", "format": "date", "default": "a", "$ref": "#", "anyOf": [], "oneOf": [], "allOf": [], "not": {}, "$defs": {},
        "examples": [], "$id": "a", "$comment": "a", "deprecated": True}.items()),
    ({"type": "number", "exclusiveMinimum": 1}, "exclusiveMinimum"), ({"type": "array", "uniqueItems": True}, "uniqueItems"),
    ({"type": "string", "minimum": 1}, "minimum"), ({"type": "boolean", "minLength": 1}, "minLength"), ({"enum": [1], "minimum": 1}, "minimum"),
    ({"type": "null", "minLength": 1}, "minLength"), ({"type": ["string", "null"], "items": {"type": "null"}}, "items"),
    ({"type": "text"}, "type"), ({"type": 1}, "type"), ({"type": None}, "type"), ({"type": []}, "type"), ({"type": ["string"]}, "type"),
    ({"type": ["string", "integer"]}, "type"), ({"type": ["null", "null"]}, "type"), ({"type": ["string", "integer", "null"]}, "type"),
    ({"type": [["string"], "null"]}, "type"), ({"type": [{}, "null"]}, "type"),
    ({}, "no type"), ({"title": "a"}, "no type"), (True, "object"), ([], "object"), ({"$schema": "http://json-schema.org/draft-07/schema#", "type": "null"}, "dialect"),
    ({"type": "null", "title": 1}, "texts"), ({"type": "null", "description": None}, "texts"), ({"enum": []}, "enum"), ({"enum": "ab"}, "enum"),
    ({"type": "string", "minLength": -1}, "count"), ({"type": "string", "minLength": True}, "count"), ({"type": "string", "maxLength": 1.5}, "count"),
    ({"type": "number", "minimum": "1"}, "integer"), ({"type": "number", "minimum": True}, "integer"), ({"type": "number", "maximum": None}, "integer"),
    ({"type": "object", "additionalProperties": {"type": "null"}}, "additionalProperties"), ({"type": "object", "additionalProperties": 0}, "additionalProperties"),
    ({"type": "object", "properties": []}, "properties"), ({"type": "object", "required": "a"}, "required"),
    ({"type": "object", "required": ["a", "a"]}, "required"), ({"type": "object", "required": [1]}, "required"), ({"type": "array", "items": [{"type": "null"}]}, "object"),
    ({"type": "string", "title": len}, "not data")])
def test_c1_03_what_is_not_of_the_profile_is_refused(schema, why):
    with pytest.raises(BadSchema, match=why.replace("$", r"\$")):
        checked_schema(schema)


def test_c1_03_the_refusal_says_where():
    schema = {"type": "object", "properties": {"a/b~": {"type": "array", "items": {"type": "string", "pattern": "a"}}}}
    with pytest.raises(BadSchema, match="^at /properties/a~1b~0/items: not in the profile: pattern$"):
        checked_schema(schema)


@pytest.mark.parametrize("schema", [
    {"type": ["string", "null"], "minLength": 1}, {"type": ["null", "integer"], "minimum": 1}, {"type": ["array", "null"], "minItems": 1, "items": {"type": "null"}},
    {"type": ["object", "null"], "minProperties": 1, "required": ["a"], "properties": {"a": {"type": "null"}}, "additionalProperties": False}])
def test_c1_03_a_word_that_limits_says_nothing_of_a_null(schema):
    assert problem(None, checked_schema(schema)) is None
    assert problem({"string": "", "integer": 0, "array": [], "object": {}}[next(k for k in schema["type"] if k != "null")], checked_schema(schema))


@pytest.mark.parametrize("limit", [{"enum": ["a"]}, {"const": "a"}])
def test_c1_03_enum_and_const_are_for_a_null_too(limit):
    assert problem(None, checked_schema({"type": ["string", "null"], **limit})).message.startswith("Not ")


# C1-05

SHAPE = checked_schema({"type": "object", "required": ["b", "a"], "additionalProperties": False, "properties": {
    "a": {"type": "integer", "minimum": 2, "maximum": 3}, "b": {"type": "string", "minLength": 1, "maxLength": 2},
    "l/~": {"type": "array", "minItems": 1, "maxItems": 2, "items": {"type": "object", "required": ["n"], "properties": {"n": {"type": ["number", "null"]}}}}}})
FINE = {"a": 2, "b": "😀é"}


@pytest.mark.parametrize("value, found", [
    (FINE, None), ({**FINE, "l/~": [{"n": None}, {"n": 0.5, "more": 1}]}, None),
    ([], ("Expected object", "", None)), ({}, ("Required property missing", "", "b")), ({"b": "x"}, ("Required property missing", "", "a")),
    ({**FINE, "z": 1}, ("Property not expected", "", "z")), ({**FINE, "a": 1}, ("Too small", "/a", None)), ({**FINE, "a": 4}, ("Too large", "/a", None)),
    ({**FINE, "b": ""}, ("Too small", "/b", None)), ({**FINE, "b": "abc"}, ("Too large", "/b", None)), ({**FINE, "a": 2.5}, ("Expected integer", "/a", None)),
    ({**FINE, "l/~": []}, ("Too small", "/l~1~0", None)), ({**FINE, "l/~": [{"n": 1}, {}]}, ("Required property missing", "/l~1~0/1", "n")),
    ({**FINE, "l/~": [{"n": "1"}]}, ("Expected number or null", "/l~1~0/0/n", None))])
def test_c1_05_the_first_problem_says_where_it_is(value, found):
    assert problem(snapshot(value), SHAPE) == found


# C1-06

NAMES = ["a", "b", "a/b", "~"]


def some_value(r: random.Random, depth: int = 0):
    kind = r.randrange(9 if depth < 3 else 7)
    if kind < 7:
        return r.choice([None, True, False, 0, 1, -1, 2, 3, 0.5, -1.5, 1.0, "", "a", "ab", "é😀", "1"])
    if kind == 7:
        return [some_value(r, depth + 1) for _ in range(r.randrange(4))]
    return {name: some_value(r, depth + 1) for name in r.sample(NAMES, r.randrange(4))}


def some_schema(r: random.Random, depth: int = 0) -> dict:
    def integers(value):
        return snapshot(value) if not module._has_fraction(snapshot(value)) else 1
    if r.random() < 0.15:
        return {"enum": [integers(some_value(r, 2)) for _ in range(r.randrange(1, 4))]} if r.random() < 0.5 else {"const": integers(some_value(r, 1))}
    kind = r.choice(["object", "array", "string", "integer", "number", "boolean", "null"] if depth < 3 else ["string", "integer", "number", "boolean", "null"])
    schema: dict = {"type": r.sample([kind, "null"], 2) if kind != "null" and r.random() < 0.3 else kind}
    for low, high in {"object": [("minProperties", "maxProperties")], "array": [("minItems", "maxItems")], "string": [("minLength", "maxLength")],
                      "integer": [("minimum", "maximum")], "number": [("minimum", "maximum")]}.get(kind, ()):
        if r.random() < 0.3:
            schema[low] = r.randrange(0, 2)
        if r.random() < 0.3:
            schema[high] = r.randrange(1, 4)
    if kind == "object":
        schema["properties"] = {name: some_schema(r, depth + 1) for name in r.sample(NAMES, r.randrange(4))}
        schema["required"] = r.sample(NAMES, r.choice([0, 0, 1, 2]))
        schema["additionalProperties"] = r.random() < 0.5
    if kind == "array" and r.random() < 0.8:
        schema["items"] = some_schema(r, depth + 1)
    return schema


def near(r: random.Random, schema: dict):
    """A value that is often of the schema: a random one of a deep schema almost never is."""
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return r.choice(schema["enum"])
    kinds = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
    kind = r.choice(kinds)
    if kind == "object":
        inner = schema["properties"]
        names = {*schema["required"], *r.sample(sorted(inner), r.randrange(len(inner) + 1))}
        return {name: near(r, inner[name]) if name in inner else some_value(r, 2) for name in names}
    if kind == "array":
        return [near(r, schema["items"]) if "items" in schema else some_value(r, 2) for _ in range(r.randrange(4))]
    return {"string": r.choice(["", "a", "ab", "é😀b"]), "integer": r.randrange(5), "number": r.choice([0, 0.5, 1, 2.5]), "boolean": r.random() < 0.5, "null": None}[kind]


def test_c1_06_the_answer_is_the_one_of_jsonschema():
    r, count = random.Random(5), collections.Counter()
    for _ in range(1500):
        schema = some_schema(r)
        Draft202012Validator.check_schema(schema)
        ours, theirs = checked_schema(schema), Draft202012Validator(schema)
        for value in (near(r, schema), near(r, schema), some_value(r)):
            value = snapshot(value)
            valid = problem(value, ours) is None
            assert valid == theirs.is_valid(value), (schema, value)
            count[valid] += 1
    assert min(count[True], count[False]) >= 1000, count


# C1-07

def test_c1_07_the_digest_is_of_the_sorted_json():
    assert digest({"b": [1.0, None], "a": "é\n"}) == hashlib.sha256('{"a":"é\\n","b":[1,null]}'.encode()).hexdigest()
    assert digest(checked_schema({"type": "number", "minimum": 1})) == digest(checked_schema({"type": "number", "minimum": 1.0}))


@pytest.mark.parametrize("value", [0.5, [0.5], {"a": {"b": [0.5]}}])
def test_c1_07_a_fraction_has_no_digest(value):
    with pytest.raises(NotData, match="integers"):
        digest(value)


@pytest.mark.parametrize("schema", [
    {"type": "number", "minimum": 0.5}, {"type": "number", "maximum": 0.5}, {"const": 0.5}, {"const": {"a": [0.5]}}, {"enum": [1, 0.5]}])
def test_c1_07_a_fraction_in_a_schema_is_refused(schema):
    with pytest.raises(BadSchema, match="integer"):
        checked_schema(schema)


def test_c1_07_a_value_of_type_number_can_have_a_fraction():
    assert problem(0.5, checked_schema({"type": "number", "minimum": 0})) is None
