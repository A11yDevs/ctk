"""The capabilities of the core: the ones that describe the others, and the ones that compose them.

They are neutral, invoked as any other, and see only what the caller sees.
"""
from __future__ import annotations

import json
import shlex
from collections.abc import Callable, Container, Mapping
from typing import Any

from .composition import DEFINITION, RUN
from .outcome import UNKNOWN, Call, Outcome
from .registry import LOCAL, QUERY, SENSITIVE, Binding, Provider, Wrong
from .schema import closed, digest, problem

TEXT, OPEN = {"type": "string"}, {"type": "object"}
TYPE = closed("id digest schema", id=TEXT, digest=TEXT, schema=OPEN)
TYPES = {
    "reflect.query@1": closed("", namespace={"type": "string", "minLength": 1, "description": "The first segments of the IDs, as in text"},
                              **{"class": {"enum": [QUERY, LOCAL, SENSITIVE], "description": "The class of effect"}}),
    "reflect.catalog@1": closed("digest capabilities", digest=TEXT, capabilities={"type": "array", "items": closed(
        "id description class deprecated", id=TEXT, description=TEXT, deprecated={"type": "boolean"}, **{"class": TEXT})}),
    "reflect.name@1": closed("capability", capability={**TEXT, "description": "An ID with its version, as in text.trim@1"}),
    "reflect.described@1": closed("capability input output", capability=OPEN, input=TYPE, output=TYPE, details=TYPE,
                                  composition={**OPEN, "description": "Its definition, if it is one"}),
    # ``input`` can be of any type, and so it is not declared: two required names, and room for no other
    "reflect.attempt@1": {"type": "object", "properties": {"capability": TEXT}, "required": ["capability", "input"], "maxProperties": 2},
    "reflect.verdict@1": closed("valid", valid={"type": "boolean"}, message=TEXT, path=TEXT, property=TEXT),
    "reflect.text@1": closed("text", text=TEXT),
    "compose.definition@1": DEFINITION,
    # ``input`` is of the type that the definition says
    "compose.request@1": {"type": "object", "properties": {"composition": DEFINITION}, "required": ["composition", "input"], "maxProperties": 2},
    "compose.verdict@1": closed("valid", valid={"type": "boolean"}, code=TEXT, message=TEXT, step=TEXT),
    "compose.value@1": {"type": "object", "description": "In its place comes a value of the outputType of the composition, which resultType names"},
}

Find = Callable[[Any, str], Binding | None]
Visible = Callable[..., list[Binding]]  # of a context, and maybe only of some names
Schema = Callable[[str], dict[str, Any]]
Check = Callable[[Any, Mapping[str, Any]], Wrong | None]
LIST = {"compositionVersion": 1, "inputType": "reflect.query@1", "outputType": "reflect.catalog@1", "output": "list",
        "steps": [{"id": "list", "capability": "reflect.list@1", "from": "$input"}], "limits": {"maxCalls": 1, "timeoutMs": 1000}}


def own(find: Find, visible: Visible, schema: Schema, check: Check, run: Callable[..., Any]) -> Provider:
    def shown(binding: Binding, seen: Container[str]) -> dict[str, Any]:
        """The descriptor, without the name of a replacement that is not among the ones that the caller sees."""
        told = dict(binding.descriptor)
        old = told.get("deprecated", {})
        if "replacement" in old and old["replacement"] not in seen:
            told["deprecated"] = {"message": old["message"]}
        return told

    def alone(binding: Binding, call: Call) -> dict[str, Any]:
        """The same, when nothing else was looked at yet."""
        other = binding.descriptor.get("deprecated", {}).get("replacement")
        return shown(binding, [one.descriptor["id"] for one in visible(call.context, (other,))] if other else ())

    def types(told: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
        names = {key: told[f"{key}Type"] for key in ("input", "output", "details") if f"{key}Type" in told}
        return {key: {"id": name, "digest": digest(schema(name)), "schema": schema(name)} for key, name in names.items()}

    def composition(binding: Binding) -> dict[str, Any]:
        return {} if binding.definition is None else {"composition": binding.definition}

    def of_catalog(told: Mapping[str, Any], binding: Binding) -> dict[str, Any]:
        """What the digest of a catalog says of a capability. Its examples can have fractions, and are not of the contract."""
        return {**{k: v for k, v in told.items() if k != "examples"}, "types": {k: t["digest"] for k, t in types(told).items()}, **composition(binding)}

    def listed(value: Mapping[str, Any], call: Call) -> Any:
        found = {binding.descriptor["id"]: binding for binding in visible(call.context)}  # each is asked for once
        seen = [shown(binding, found) for binding in found.values()]
        inside = f"{value['namespace'].removesuffix('.')}." if "namespace" in value else ""
        return {"digest": digest([of_catalog(told, binding) for told, binding in zip(seen, found.values())]), "capabilities": [
            {"id": told["id"], "description": told["description"], "class": told["effects"]["class"], "deprecated": "deprecated" in told}
            for told in seen if told["id"].startswith(inside) and value.get("class", told["effects"]["class"]) == told["effects"]["class"]]}

    def of_visible(tell: Callable[[Binding, Mapping[str, Any], Call], Any]) -> Callable[[Mapping[str, Any], Call], Any]:
        def run(value: Mapping[str, Any], call: Call) -> Any:
            binding = find(call.context, value["capability"])
            return UNKNOWN if binding is None else tell(binding, value, call)
        return run

    def described(binding: Binding, value: Mapping[str, Any], call: Call) -> Any:
        told = alone(binding, call)
        return {"capability": told, **types(told), **composition(binding)}

    def validated(binding: Binding, value: Mapping[str, Any], call: Call) -> Any:
        found = problem(value["input"], schema(binding.descriptor["inputType"]))
        return {"valid": found is None, **({} if found is None else {k: v for k, v in found._asdict().items() if v is not None})}

    def helped(binding: Binding, value: Mapping[str, Any], call: Call) -> Any:
        return {"text": _help(alone(binding, call), schema, binding.definition)}

    def checked(value: Mapping[str, Any], call: Call) -> Any:
        found = check(call.context, value)
        return {"valid": found is None, **({} if found is None else {k: v for k, v in found._asdict().items() if v is not None})}

    def one(name: str, takes: str, gives: str, run: Callable[..., Any | Outcome], description: str, example: Mapping[str, Any]) -> Binding:
        return Binding({"id": name, "descriptorVersion": 1, "description": description, "inputType": takes, "outputType": gives,
                        "effects": {"class": QUERY}, "examples": [example]}, QUERY, run, neutral=True)
    return Provider("ctk", TYPES, (
        one("reflect.list@1", "reflect.query@1", "reflect.catalog@1", listed, "The capabilities that you can see.", {"namespace": "reflect"}),
        one("reflect.describe@1", "reflect.name@1", "reflect.described@1", of_visible(described), "One capability, with its types.",
            {"capability": "reflect.list@1"}),
        one("reflect.validate@1", "reflect.attempt@1", "reflect.verdict@1", of_visible(validated),
            "Whether an input is of the type of a capability. Nothing is run.", {"capability": "reflect.list@1", "input": {}}),
        one("reflect.help@1", "reflect.name@1", "reflect.text@1", of_visible(helped), "Help for a person, made from the contract.",
            {"capability": "reflect.list@1"}),
        one("compose.check@1", "compose.definition@1", "compose.verdict@1", checked, "Whether you could run a composition. Nothing is run.", LIST),
        one(RUN, "compose.request@1", "compose.value@1", run, "Run a sequence of queries. The result is of the type that the composition says.",
            {"composition": LIST, "input": {"namespace": "compose"}})))


def _help(told: Mapping[str, Any], schema: Schema, definition: Mapping[str, Any] | None) -> str:
    lines = [f"{told['id']} ({told['effects']['class']})", told["description"]]
    if old := told.get("deprecated"):
        lines.append(f"Deprecated: {old['message']}{' Use ' + old['replacement'] + '.' if 'replacement' in old else ''}")
    if "timeoutMs" in told.get("limits", {}):
        lines.append(f"Time limit: {told['limits']['timeoutMs']} ms")
    if definition is not None:
        lines.append(f"Steps: {', '.join(step['capability'] for step in definition['steps'])}")
    for title, key in (("Input", "inputType"), ("Output", "outputType"), ("Details, when there is no result", "detailsType")):
        if key in told:
            lines += [f"{title}: {told[key]}", *_fields(schema(told[key]))]
    # The quotes are the ones of a shell, so that a line can be copied
    lines += [f"Example: {told['id']} {shlex.quote(json.dumps(one, ensure_ascii=False))}" for one in told.get("examples", ())]
    return "\n".join(lines)


def _fields(schema: Mapping[str, Any]) -> list[str]:
    """One line for each property; or the kind, of what is not an object or is one of some values."""
    kinds = schema.get("type", ())
    if "enum" in schema or "const" in schema or "object" not in ([kinds] if isinstance(kinds, str) else kinds):
        return [f"  {_kind(schema)}"]
    known, required = schema.get("properties", {}), schema.get("required", ())
    lines = [f"  {name}: {_kind(inner)}{'' if name in required else ', optional'}{'. ' + inner['description'] if 'description' in inner else ''}"
             for name, inner in known.items()] + [f"  {name}: any value" for name in required if name not in known]
    if schema.get("additionalProperties", True) and schema.get("maxProperties", len(required) + 1) > len(required):
        lines.append("  any other property" if lines else "  any property")
    return (lines or ["  nothing"]) + (["  or null, in place of the object"] if "null" in kinds else [])


def _kind(schema: Mapping[str, Any]) -> str:
    if "enum" in schema or "const" in schema:
        return "one of " + ", ".join(json.dumps(one, ensure_ascii=False) for one in schema.get("enum", [schema.get("const")]))
    kinds = schema["type"]
    return " or ".join(kinds) if isinstance(kinds, list) else kinds
