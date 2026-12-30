"""JSON as data, and the closed profile of JSON Schema 2020-12 that types use."""
from __future__ import annotations

import hashlib
import json
import re
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping, NamedTuple

MAX_BYTES, MAX_DEPTH, MAX_VALUES, MAX_INT = 1 << 20, 32, 20_000, 2**53 - 1
DIALECT = "https://json-schema.org/draft/2020-12/schema"
KINDS = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None), "integer": int, "number": (int, float)}
COUNTS = {"minProperties", "maxProperties", "minItems", "maxItems", "minLength", "maxLength"}
BOUNDS = {"minimum", "maximum"}
OF = {"object": {"properties", "required", "additionalProperties", "minProperties", "maxProperties"},
      "array": {"items", "minItems", "maxItems"}, "string": {"minLength", "maxLength"}, "number": BOUNDS, "integer": BOUNDS}
KEYS = {"$schema", "title", "description", "type", "enum", "const"}.union(*OF.values())
# A whole string, even one that never ends; a mark; or a run of anything else that is not a space.
TOKEN = re.compile(r'"[^"\\]*+(?:\\.[^"\\]*+)*+"?|[\[{\]},]|[^\s\[{\]},:"]++', re.DOTALL)


class NotData(ValueError):
    """What was given is not JSON that this protocol takes."""


class BadSchema(ValueError):
    """The schema is out of the profile."""


class Problem(NamedTuple):
    """Why a value is not of a type. ``path`` is a JSON Pointer to the innermost value that exists."""
    message: str
    path: str = ""
    property: str | None = None


def loads(text: str | bytes) -> Any:
    """The value that ``text`` spells. Its size, depth and number of values are checked before any value is built."""
    if not isinstance(text, (str, bytes)):
        raise NotData("not a text")
    try:
        if len(text) > MAX_BYTES:  # no text has fewer bytes than characters: a huge one is not even encoded
            raise NotData("too large")
        raw = text.encode() if isinstance(text, str) else text
        if len(raw) > MAX_BYTES:
            raise NotData("too large")
        text = raw.decode()
        _measure(text)
        value = json.loads(text, object_pairs_hook=_pairs, parse_constant=_constant, parse_int=_int, parse_float=_float)
        json.dumps(value, ensure_ascii=False).encode()  # an escape can spell half of a character
    except NotData:
        raise
    except UnicodeError:
        raise NotData("not UTF-8, or half of a character") from None
    except ValueError:
        raise NotData("not JSON") from None
    return value


def _measure(text: str) -> None:
    depth, values, opened = 0, 1, False
    for token in TOKEN.finditer(text):
        mark = token[0]
        if opened and mark not in ("]", "}"):  # the first value inside; each comma brings another
            values += 1
        opened = mark in ("[", "{")
        if opened:
            depth += 1
        elif mark in ("]", "}"):
            depth -= 1
        elif mark == ",":
            values += 1
        if depth > MAX_DEPTH:
            raise NotData("too deep")
        if values > MAX_VALUES:
            raise NotData("too many values")


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    found = dict(pairs)
    if len(found) != len(pairs):
        raise NotData("a key is repeated")
    return found


def _constant(name: str) -> Any:
    raise NotData(f"{name} is not a number of JSON")


def _int(text: str) -> int:
    if len(text) > len(str(-MAX_INT)) or abs(int(text)) > MAX_INT:
        raise NotData("a number is out of range")
    return int(text)


def _float(text: str) -> int | float:
    """``1.0`` is the integer 1. A fraction is the nearest double, and is refused if that would make it an integer."""
    if not text.lower().partition("e")[0].strip("-0."):
        return 0
    try:
        number = Decimal(text)
    except InvalidOperation:  # an exponent that not even Decimal takes
        raise NotData("a number is out of range") from None
    if number.copy_abs() > MAX_INT:
        raise NotData("a number is out of range")
    if number == number.to_integral_value():
        return int(number)
    if float(text).is_integer():
        raise NotData("a number would lose its fraction")
    return float(text)


def snapshot(value: Any) -> Any:
    """A copy of ``value`` that nobody else holds. What JSON would only take changed (a tuple, a key 1) is refused."""
    try:
        copy = loads(json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
        same = _same(copy, value)
    except NotData:
        raise
    except (TypeError, ValueError, RecursionError):
        raise NotData("not data") from None
    if not same:
        raise NotData("not data")
    return copy


def digest(value: Any) -> str:
    """SHA-256 of ``value`` with its keys in order of code points, no spaces, in UTF-8. A fraction is refused: languages write it differently."""
    value = snapshot(value)
    if _has_fraction(value):
        raise NotData("what has a digest has only integers")
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _has_fraction(value: Any) -> bool:
    inner = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return isinstance(value, float) or any(map(_has_fraction, inner))


def _is(value: Any, kind: str) -> bool:
    """In Python a boolean is an integer; here it is not."""
    return isinstance(value, KINDS[kind]) and (kind == "boolean" or not isinstance(value, bool))


def _same(a: Any, b: Any) -> bool:
    """The same data, of exactly the types of JSON: not a subclass, not even as a key."""
    if type(a) in (int, float) and type(b) in (int, float):
        return a == b
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return all(type(k) is str for k in (*a, *b)) and a.keys() == b.keys() and all(_same(v, b[k]) for k, v in a.items())
    return len(a) == len(b) and all(map(_same, a, b)) if isinstance(a, list) else a == b


def closed(required: str, **properties: Any) -> dict[str, Any]:
    """The schema of an object that has only these properties."""
    return {"type": "object", "properties": properties, "required": required.split(), "additionalProperties": False}


def checked_schema(schema: Any) -> dict[str, Any]:
    """A copy of ``schema``, if it is of the profile. What the profile does not have is never ignored."""
    try:
        schema = snapshot(schema)
    except NotData as exc:
        raise BadSchema(str(exc)) from None
    _check(schema, "")
    return schema


def _kinds(schema: Mapping[str, Any]) -> list[Any]:
    kinds = schema.get("type", [])
    return kinds if isinstance(kinds, list) else [kinds]


def _check(schema: Any, at: str) -> None:
    def need(holds: bool, why: str) -> None:
        if not holds:
            raise BadSchema(f"at {at or 'the root'}: {why}")
    need(isinstance(schema, dict), "a schema is an object")
    need(schema.keys() <= KEYS, f"not in the profile: {', '.join(sorted(schema.keys() - KEYS))}")
    kinds = _kinds(schema)
    need(all(isinstance(k, str) and k in KINDS for k in kinds), "type has a name that is not one")
    if isinstance(schema.get("type"), list):
        need(len(kinds) == 2 and len(set(kinds)) == 2 and "null" in kinds, "a list in type is one name and null")
    need(bool(kinds) or not schema.keys().isdisjoint({"enum", "const"}), "it says no type, enum or const")
    others = schema.keys() & set().union(*OF.values()) - set().union(*(OF.get(k, set()) for k in kinds))
    need(not others, f"says nothing of its type: {', '.join(sorted(others))}")
    need(schema.get("$schema", DIALECT) == DIALECT, "another dialect")
    need(all(isinstance(schema.get(key, ""), str) for key in ("title", "description")), "title and description are texts")
    need("enum" not in schema or isinstance(schema["enum"], list) and bool(schema["enum"]), "enum is a list with values")
    need(not _has_fraction([schema.get("enum"), schema.get("const")]), "a number in enum or const is an integer")
    for key in sorted(COUNTS & schema.keys()):
        need(_is(schema[key], "integer") and schema[key] >= 0, f"{key} is a count")
    for key in sorted(BOUNDS & schema.keys()):
        need(_is(schema[key], "integer"), f"{key} is an integer")
    need(isinstance(schema.get("additionalProperties", True), bool), "additionalProperties is true or false")
    properties, required = schema.get("properties", {}), schema.get("required", [])
    need(isinstance(properties, dict), "properties is an object")
    need(isinstance(required, list) and all(isinstance(n, str) for n in required) and len(set(required)) == len(required),
         "required lists different names")
    for name, inner in properties.items():
        _check(inner, f"{at}/properties/{_token(name)}")
    if "items" in schema:
        _check(schema["items"], f"{at}/items")


def _token(name: str) -> str:
    return name.replace("~", "~0").replace("/", "~1")


def problem(value: Any, schema: Mapping[str, Any], path: str = "") -> Problem | None:
    """The first reason why ``value`` is not of ``schema``; None if it is.

    It is of the core, and not exported: ``value`` must come from ``loads`` or ``snapshot``, and ``schema`` from ``checked_schema``.
    """
    kinds = _kinds(schema)
    if kinds and not any(_is(value, kind) for kind in kinds):
        return Problem(f"Expected {' or '.join(kinds)}", path)
    if "const" in schema and not _same(value, schema["const"]):
        return Problem("Not the constant", path)
    if "enum" in schema and not any(_same(value, one) for one in schema["enum"]):
        return Problem("Not one of the values", path)
    if value is None or isinstance(value, bool):
        return None
    size = value if _is(value, "number") else len(value)
    # The names of a size are of one type, and ``_check`` refused the ones of another.
    if any(size < schema[key] for key in ("minimum", "minLength", "minItems", "minProperties") if key in schema):
        return Problem("Too small", path)
    if any(size > schema[key] for key in ("maximum", "maxLength", "maxItems", "maxProperties") if key in schema):
        return Problem("Too large", path)
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        for name in schema.get("required", ()):
            if name not in value:
                return Problem("Required property missing", path, name)
        for name, inner in value.items():
            if name in properties:
                if found := problem(inner, properties[name], f"{path}/{_token(name)}"):
                    return found
            elif not schema.get("additionalProperties", True):
                return Problem("Property not expected", path, name)
    if isinstance(value, list) and "items" in schema:
        for index, inner in enumerate(value):
            if found := problem(inner, schema["items"], f"{path}/{index}"):
                return found
    return None
