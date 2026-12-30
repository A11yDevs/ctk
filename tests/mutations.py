"""Change the code in one place at a time, and see that a test fails. The numbers are the ones of the specification of C1, 8."""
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
    ("7 the class of the descriptor is trusted", "registry.py", 'if shown["effects"]["class"] != binding.effect:', "if False:"),
    ("9 true is a number", "schema.py", 'and (kind == "boolean" or not isinstance(value, bool))', ""),
    ("9 true is 1 in enum and const", "schema.py", "    if type(a) is not type(b):\n        return False\n", ""),
    ("10 the last of two keys", "schema.py", "if len(found) != len(pairs):", "if False:"),
    ("11 an unknown word is ignored", "schema.py", "need(schema.keys() <= KEYS,", "need(True,"),
    ("11 a word of another type is ignored", "schema.py", "need(not others,", "need(True,"),
    ("16 a neutral binding with an effect", "registry.py", "or binding.neutral and binding.effect != QUERY", ""),
    ("18 a fraction in minimum", "schema.py", 'need(_is(schema[key], "integer"), f"{key} is an integer")', 'need(_is(schema[key], "number"), f"{key} is an integer")'),
    ("18 the digest tells 1.0 from 1", "schema.py", "        return int(number)\n", "        return float(number)\n"),
    ("20 minLength for a null", "schema.py", "if value is None or isinstance(value, bool):", 'if value is None and "minLength" not in schema or isinstance(value, bool):'),
    ("C1-01 the limits after the values", "schema.py", "        _measure(text)\n        value = ", "        value = "),
    ("C1-02 what JSON changes is taken", "schema.py", "    if not same:\n", "    if False:\n"),
    ("C1-04 a fraction is lost", "schema.py", "if float(text).is_integer():", "if False:"),
    ("C1-09 the registry gives what it holds", "registry.py", "descriptor=deepcopy(found.descriptor)", "descriptor=found.descriptor"),
    ("C1-02 a number of another type is taken", "schema.py", "if type(a) in (int, float) and type(b) in (int, float):", 'if _is(a, "number") and _is(b, "number"):'),
    ("C1-10 an effect that is pure", "registry.py", 'if binding.effect != QUERY and "purity" in shown["effects"]:', "if False:"),
    ("C1-10 a replacement is not checked", "registry.py", "if other is not None and other not in self._bindings:", "if False:"),
    ("C1-12 an example is not checked", "registry.py", 'enumerate(shown.get("examples", ()))', "enumerate(())"),
]


def tests(mutation: tuple[str, str, str, str] | None) -> tuple[int, str]:
    """The code that pytest ends with, on a copy of the repository, and its last line."""
    with tempfile.TemporaryDirectory() as place:
        for name in ("src", "tests"):
            shutil.copytree(ROOT / name, Path(place, name), ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))
        shutil.copy(ROOT / "pyproject.toml", place)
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
