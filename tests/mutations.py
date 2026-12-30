"""Change the code in one place at a time, and see that a test fails. The numbers are the ones of the specifications: C1, 8, and C2, 9."""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MUTATIONS = [  # (name, file, was, becomes)
    ("1 the core imports a provider", "registry.py", "import re\n", "import re\nimport jsonschema\n"),
    ("2 a schema in the descriptor", "registry.py", "outputType=TEXT, detailsType", 'outputType=TEXT, schema={"type": "object"}, detailsType'),
    ("3 validate runs the capability", "reflection.py", "        found = problem(value[\"input\"]", "        binding.run(value[\"input\"], call)\n        found = problem(value[\"input\"]"),
    ("4 no context is a person", "service.py", "if context is None:", "if False:"),
    ("5 help shows what is hidden", "reflection.py", 'binding = find(call.context, value["capability"])', 'binding = find("someone", value["capability"])'),
    ("5 a list shows what is hidden", "service.py", "            if why is None:\n", "            if True:\n"),
    ("6 a yes when the mediation fails", "service.py", 'return end("denied", "MEDIATION_UNAVAILABLE", "Nobody could decide")', "pass"),
    ("6 None is a yes", "service.py", "if type(against) is not tuple:", "if False:"),
    ("7 the class of the descriptor is trusted", "registry.py", 'if shown["effects"]["class"] != binding.effect:', "if False:"),
    ("8 an invalid input is told before what is hidden", "service.py", "        if binding is None:\n", "        if (there := self._registry.binding(name)) and problem(value, self._registry.schema(there.descriptor[\"inputType\"])):\n            return self._envelope(name, None, Outcome(\"error\", reasons=({\"code\": \"INVALID_INPUT\"},)))\n        if binding is None:\n"),
    ("9 true is a number", "schema.py", 'and (kind == "boolean" or not isinstance(value, bool))', ""),
    ("9 true is 1 in enum and const", "schema.py", "    if type(a) is not type(b):\n        return False\n", ""),
    ("10 the last of two keys", "schema.py", "if len(found) != len(pairs):", "if False:"),
    ("11 an unknown word is ignored", "schema.py", "need(schema.keys() <= KEYS,", "need(True,"),
    ("11 a word of another type is ignored", "schema.py", "need(not others,", "need(True,"),
    ("12 pending without an operation", "service.py", 'if status == "pending":\n                raise', "pass"),
    ("13 the message of an exception", "service.py", '"It gave no valid answer")', "str(exc))"),
    ("14 an error on the output with --value", "cli.py", "        _write(stderr, _json(answer))\n", "        _write(stdout, _json(answer))\n"),
    ("15 what has no mediation is visible", "service.py", 'return "hidden: there is no mediation", None', "return None"),
    ("15 what failed is visible", "service.py", 'return "hidden: the mediation failed", exc', "return None"),
    ("15 what is almost True is visible", "service.py", "deepcopy(binding.descriptor)) is True else", "deepcopy(binding.descriptor)) else"),
    ("16 a neutral binding with an effect", "registry.py", "or binding.neutral and binding.effect != QUERY", ""),
    ("17 observed ends with 0 with --value", "cli.py", "code = code or 1", "pass"),
    ("18 a fraction in minimum", "schema.py", 'need(_is(schema[key], "integer"), f"{key} is an integer")', 'need(_is(schema[key], "number"), f"{key} is an integer")'),
    ("18 the digest tells 1.0 from 1", "schema.py", "        return int(number)\n", "        return float(number)\n"),
    ("19 a prefix is a namespace", "reflection.py", """removesuffix('.')}.\"""", """removesuffix('.')}\""""),
    ("20 minLength for a null", "schema.py", "if value is None or isinstance(value, bool):", 'if value is None and "minLength" not in schema or isinstance(value, bool):'),
    ("C1-01 the limits after the values", "schema.py", "        _measure(text)\n        value = ", "        value = "),
    ("C1-02 what JSON changes is taken", "schema.py", "    if not same:\n", "    if False:\n"),
    ("C1-04 a fraction is lost", "schema.py", "if float(text).is_integer():", "if False:"),
    ("C1-09 the registry gives what it holds", "registry.py", "descriptor=deepcopy(found.descriptor)", "descriptor=found.descriptor"),
    ("C1-02 a number of another type is taken", "schema.py", "if type(a) in (int, float) and type(b) in (int, float):", 'if _is(a, "number") and _is(b, "number"):'),
    ("C1-10 an effect that is pure", "registry.py", 'if binding.effect != QUERY and "purity" in shown["effects"]:', "if False:"),
    ("C1-10 a replacement is not checked", "registry.py", "if other is not None and other not in self._bindings:", "if False:"),
    ("C1-13 an effect is invoked", "service.py", "if binding.effect not in self._offers:", "if False:"),
    ("C3a an intention is not needed", "service.py", "if binding.effect != QUERY and execute is not True:", "if False:"),
    ("C3a any intention is taken", "service.py", "execute is not True:", "not execute:"),
    ("C3a an execution without an offer", "service.py", "if binding.effect not in self._offers:", "if binding.effect not in self._offers and not execute:"),
    ("C3a what is sensitive is offered", "service.py", "<= {QUERY, LOCAL}:", "<= {QUERY, LOCAL, 'sensitive'}:"),
    ("C3a a failure after an effect is an error", "service.py", "            if binding.effect != QUERY:  # it ran", "            if False:  # it ran"),
    ("C3a a query that failed is uncertain", "service.py", "            if binding.effect != QUERY:  # it ran", "            if True:  # it ran"),
    ("C3a it is run again", "service.py", "        except FAILURES as exc:\n            self._tell(name, \"the implementation", "        except FAILURES as exc:\n            binding.run and binding.run(value, call)\n            self._tell(name, \"the implementation"),
    ("C3a the client loses the intention", "sdk.py", "value, execute=execute)", "value)"),
    ("C3a the command line loses the intention", "cli.py", "value, execute=execute)", "value)"),
    ("C3a an execution feeds a pipe", "cli.py", 'if execute and "--value" in options:', "if False:"),
    ("C1-17 ok with reasons", "service.py", "if said.reasons or", "if"),
    ("C1-17 details of any type", "service.py", 'of_type(said.details, "detailsType")', "snapshot(said.details)"),
    ("C1-19 the mediation changes the value", "service.py", "deepcopy(value))", "value)"),
    ("C1-23 a hidden replacement is told", "reflection.py", 'if "replacement" in old and', "if False and"),
    ("C1-17 an empty text is no reasons", "service.py", "if type(said.reasons) not in (tuple, list):", "if False:"),
    ("C1-26 an open object takes nothing", "reflection.py", 'if schema.get("additionalProperties", True) and', "if False and"),
    ("C1-27 a value given twice", "cli.py", "if given is not None and _has_more(stdin):", "if False:"),
    ("C1-34 a new line makes a field", "cli.py", 'or lines and c == "\\n"', 'or c == "\\n"'),
    ("C1-27 a repeated option", "cli.py", "if option in options:", "if False:"),
    ("C1-27 a bad JSON tells what is hidden", "service.py", "            if isinstance(value, NotData):\n                raise value\n            value", "            value"),
    ("C1-34 a terminal obeys a value", "cli.py", "c if c.isprintable() or lines", "c if True or lines"),
    ("C1-33 the core loads the command line", "__init__.py", "from .outcome import", "from .cli import main\nfrom .outcome import"),
    ("C1-12 an example is not checked", "registry.py", 'enumerate(shown.get("examples", ()))', "enumerate(())"),
    ("C2 1 check runs", "service.py", "        return self._registry.wrong(definition, lambda", "        self._answer(context, definition[\"steps\"][0][\"capability\"], {\"text\": \"x\"})\n        return self._registry.wrong(definition, lambda"),
    ("C2 2 an effect is composed", "registry.py", "if binding.effect != QUERY:\n                return Wrong(", "if False:\n                return Wrong("),
    ("C2 3 types are not compared", "registry.py", """if binding.descriptor["inputType"] != carried:""", "if False:"),
    ("C2 3 types are compared by their form", "registry.py", """if binding.descriptor["inputType"] != carried:""", """if self._types[binding.descriptor["inputType"]] != self._types.get(carried):"""),
    ("C2 4 what is not ok feeds the next", "service.py", 'if answer["status"] != "ok":\n                return self._at', 'if answer["status"] == "error":\n                return self._at'),
    ("C2 5 observed in the middle looks done", "service.py", 'if answer["status"] == "observed" and', "if False and"),
    ("C2 6 a hidden step is told", "service.py", "lambda name: self._find(context, name, known))", "self._registry.binding)"),
    ("C2 7 an installed one shows more than its steps", "service.py", "if known[name] is None and binding.definition is not None else ()", "if False else ()"),
    ("C2 8 run trusts a check", "service.py", "if found := self._wrong(call.context, definition):", "if found := None:"),
    ("C2 9 the steps are not mediated", "service.py", "        if not binding.neutral:\n", "        if not binding.neutral and within is None:\n"),
    ("C2 10 calls of the first level only", "registry.py", "calls + 1 + self._calls.get(name, 0)", "calls + 1"),
    ("C2 10 calls of two levels only", "registry.py", "sum(1 + self._calls.get(used, 0) for", "sum(1 for"),
    ("C2 11 a composition runs what a value says", "registry.py", "if name == RUN:", "if False:"),
    ("C2 12 neutral over what is not", "registry.py", "if binding.neutral and not used.neutral:", "if False:"),
    ("C2 13 the time is not seen", "service.py", "if left <= 0:", "if False:"),
    ("C2 13 the time hides what a step said", "service.py", "            if answer[\"status\"] != \"ok\":\n                return self._at", "            if answer[\"status\"] != \"ok\" and (monotonic_ns() - start) // 1_000_000 < limit:\n                return self._at"),
    ("C2 13 a step gets the whole time", "service.py", '["capability"], value, left)', '["capability"], value, limit)'),
    ("C2 13 the time of the outer one is lost", "service.py", '.get("timeoutMs"), within))', '.get("timeoutMs")))'),
    ("C2 14 the input is not of the definition", "service.py", 'if bad := problem(value["input"], self._registry.schema(definition["inputType"]), "/input"):', "if bad := None:"),
    ("C2 15 the inner way is lost", "service.py", '[step, *answer.get("step", ())]', "[step]"),
    ("C2 16 a function is a step", "composition.py", "if type(id) is not str or type(capability) is not str:", "if False:"),
    ("C2 17 a cycle", "registry.py", "ready = [name for name in waiting if not any(used in waiting for used in uses(name))]", "ready = list(waiting)"),
    ("C2 18 purity is only a word", "registry.py", 'if "purity" in says and "purity" not in does or', "if"),
    ("C2 19 a step from anywhere", "registry.py", 'if at in seen or step["from"] != last:', "if at in seen:"),
    ("C2 19 an id twice", "registry.py", 'if at in seen or step["from"] != last:', 'if step["from"] != last:'),
    ("C2 13 the digest does not see a composition", "reflection.py", "for k, t in types(told).items()}, **composition(binding)}", "for k, t in types(told).items()}}"),
    ("C2 10 what the step said is lost", "service.py", '*answer["reasons"]]}', "]}"),
    ("C2 19 what was built changes", "composition.py", "MappingProxyType(snapshot(dict(limits)))", "snapshot(dict(limits))"),
    ("C2 20 the builder takes any form", "composition.py", "if found := problem(made.to_definition(), DEFINITION):", "if found := None:"),
    ("C2 20 the registry gives the composition that it holds", "registry.py", "definition=deepcopy(found.definition)", "definition=found.definition"),
]


def tests(mutation: tuple[str, str, str, str] | None) -> tuple[int, str]:
    """The code that pytest ends with, on a copy of the repository, and its last line."""
    with tempfile.TemporaryDirectory() as place:
        for name in ("src", "tests", "examples"):
            shutil.copytree(ROOT / name, Path(place, name), ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))
        for name in ("pyproject.toml", "README.md"):
            shutil.copy(ROOT / name, place)
        if mutation:
            _, file, was, becomes = mutation
            path = Path(place, "src/ctk", file)
            text = path.read_text(encoding="utf-8")
            if text.count(was) != 1:
                return -1, f"its text is there {text.count(was)} times"
            path.write_text(text.replace(was, becomes), encoding="utf-8")
        ran = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider"], cwd=place, capture_output=True, text=True)
        lines = [line for line in ran.stdout.splitlines() if line.startswith(("FAILED", "ERROR"))] or ran.stdout.splitlines()[-1:] or [ran.stderr[-300:]]
        return ran.returncode, lines[0][:160]


def main() -> int:
    code, line = tests(None)
    if code:
        print(f"the tests do not pass without a mutation: {line}")
        return 1
    missed = 0
    with ThreadPoolExecutor() as pool:
        for (name, *_), (code, line) in zip(MUTATIONS, pool.map(tests, MUTATIONS)):
            found = code == 1  # a test failed. Anything else (2 is a failed collection) proves nothing
            missed += not found
            print(f"{'found ' if found else 'MISSED'} {name}: {line}")
    print(f"{len(MUTATIONS) - missed} of {len(MUTATIONS)} found")
    return bool(missed)


if __name__ == "__main__":
    sys.exit(main())
