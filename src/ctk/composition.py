"""A composition as data, and a builder of it. Nothing here runs or checks one: that is of the registry and of the service."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from .schema import checked_schema, closed, problem, snapshot

INPUT, RUN = "$input", "compose.run@1"
MAX_STEPS, MAX_CALLS = 16, 64
_NAME, _COUNT = {"type": "string", "minLength": 1}, {"type": "integer", "minimum": 1}
DEFINITION = checked_schema(closed(
    "compositionVersion inputType outputType steps output limits",
    compositionVersion={"const": 1}, inputType=_NAME, outputType=_NAME,
    steps={"type": "array", "minItems": 1, "maxItems": MAX_STEPS, "description": "In order; each takes the whole result of the one before",
           "items": closed("id capability from", id=_NAME, capability=_NAME, **{"from": _NAME})},
    output={**_NAME, "description": "The id of the last step"},
    limits=closed("maxCalls timeoutMs", maxCalls={**_COUNT, "maximum": MAX_CALLS}, timeoutMs=_COUNT)))


@dataclass(frozen=True)
class Step:
    id: str
    capability: str


@dataclass(frozen=True)
class Pipeline:
    steps: tuple[Step, ...]
    input_type: str
    output_type: str
    limits: Mapping[str, int]

    def to_definition(self) -> dict[str, Any]:
        """The same data that a person would write. Whether it can run is for ``compose.check@1`` to say."""
        origins = (INPUT, *(one.id for one in self.steps))
        return snapshot({"compositionVersion": 1, "inputType": self.input_type, "outputType": self.output_type,
                         "steps": [{"id": one.id, "capability": one.capability, "from": origin} for one, origin in zip(self.steps, origins)],
                         "output": origins[-1], "limits": dict(self.limits)})


def step(id: str, capability: str) -> Step:
    """A step names a registered capability. It takes no function, and turns none into a capability."""
    if type(id) is not str or type(capability) is not str:
        raise TypeError("a step is the text of an id and the text of a capability")
    return Step(id, capability)


def compose(*steps: Step, input_type: str, output_type: str, limits: Mapping[str, int]) -> Pipeline:
    """A sequence. It is only described: nothing is run, and nothing is looked for in a registry."""
    if not all(type(one) is Step for one in steps):
        raise TypeError("compose takes what step gives")
    if not isinstance(limits, Mapping):
        raise TypeError("limits are a mapping")
    made = Pipeline(steps, input_type, output_type, MappingProxyType(snapshot(dict(limits))))
    if found := problem(made.to_definition(), DEFINITION):  # refused here, where it was written
        raise ValueError(f"not a composition, at {found.path or 'the root'}: {found.message}")
    return made
