"""The command line and the client (C1-27 to 34; RC-09, 11 and 15): two ways to one service, with the same answers."""
from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from ctk import LOCAL, QUERY, Binding, Outcome, Provider, Service
from ctk.cli import human, main
from ctk.schema import MAX_BYTES
from ctk.sdk import Client
from ctk.text import TEXT

ROOT = Path(__file__).resolve().parents[1]
VECTORS = json.loads((ROOT / "tests/vectors.json").read_text(encoding="utf-8"))
NAMES = [f"{one['capability']} {json.dumps(one['input'])}" for one in VECTORS]


def made(name, run=lambda value, call: value, effect=QUERY, neutral=False, **more):
    return Binding({"id": name, "descriptorVersion": 1, "description": f"About {name}.", "inputType": "test.any@1", "outputType": "test.any@1",
                    "effects": {"class": effect}, **more}, effect, run, neutral)


def says(value, call):
    ask = {"owner": "test", "id": "7", "observe": "test.show@1"} if value["status"] == "pending" else None
    return Outcome(value["status"], reasons=({"code": "TOLD"},), operation=ask)


TEST = Provider("test", {"test.any@1": {"type": "object"}}, (
    made("test.hidden@1"), made("test.closed@1"), made("test.local@1", effect=LOCAL), made("test.says@1", says), made("test.same@1", neutral=True)))


class Host:
    def visible(self, context, descriptor):
        return descriptor["id"] != "test.hidden@1"

    def decide(self, context, descriptor, value):
        return ({"code": "NOT_YOURS"},) if descriptor["id"] == "test.closed@1" else ()


SERVICE = Service([TEXT, TEST], mediation=Host(), context=lambda: "someone")
USAGE = "usage: toolbox NAME@VERSION [--value] [--format json|human] [JSON]"


class Terminal(io.StringIO):
    def isatty(self):
        return True

    def read(self, *_):
        pytest.fail("a terminal was read")


def ran(*argv, given="", service=SERVICE):
    out, err = io.StringIO(), io.StringIO()
    code = main(service, argv, stdin=given if isinstance(given, io.IOBase) else io.StringIO(given), stdout=out, stderr=err, prog="toolbox")
    return code, out.getvalue(), err.getvalue()


# C1-32 (RC-09), 28 and 29

@pytest.mark.parametrize("one", VECTORS, ids=NAMES)
def test_c1_32_the_client_and_the_command_line_give_the_same_envelope(one):
    whole = {"protocol": 1, "capability": one["capability"], **one["answer"]}
    text = json.dumps(one["input"])
    assert Client(SERVICE).invoke(one["capability"], one["input"]) == whole
    for code, out, err in (ran(one["capability"], text), ran(one["capability"], given=text), ran(one["capability"], "--format", "json", text)):
        assert (code, json.loads(out), err) == (one["code"], whole, "")
        assert out.count("\n") == 1


@pytest.mark.parametrize("one", VECTORS, ids=NAMES)
def test_c1_28_only_an_ok_writes_a_value(one):
    code, out, err = ran(one["capability"], "--value", json.dumps(one["input"]))
    if one["answer"]["status"] == "ok":
        assert (code, json.loads(out), err) == (0, one["answer"]["result"], "")
    else:
        assert code == (one["code"] or 1) and out == ""
        assert json.loads(err) == {"protocol": 1, "capability": one["capability"], **one["answer"]}


def test_c1_29_every_result_has_its_code():
    codes = {one["answer"]["status"]: one["code"] for one in VECTORS}
    assert codes == {"ok": 0, "observed": 0, "denied": 2, "refused": 2, "pending": 3, "unknown": 1, "blocked": 1, "uncertain": 1, "error": 1}


def test_c1_32_the_client_asks_the_reflection():
    client = Client(SERVICE)
    assert client.list(namespace="text") == SERVICE.invoke("reflect.list@1", {"namespace": "text"})
    assert client.list(**{"class": LOCAL})["result"]["capabilities"][0]["id"] == "test.local@1"
    assert client.describe("text.trim@1") == SERVICE.invoke("reflect.describe@1", {"capability": "text.trim@1"})
    assert client.validate("text.trim@1", {}) == SERVICE.invoke("reflect.validate@1", {"capability": "text.trim@1", "input": {}})
    assert client.help("text.trim@1") == SERVICE.invoke("reflect.help@1", {"capability": "text.trim@1"})


# C1-27

@pytest.mark.parametrize("argv, why", [
    ((), "comes first"), (("--value", "text.trim@1"), "comes first"), (("--help", "text.trim@1"), "comes first"),
    (("text.trim@1", "--mode", "execute", "{}"), "--mode is not an option"), (("text.trim@1", "--format=human", "{}"), "--format=human is not an option"),
    (("text.trim@1", "--value", "--value", "{}"), "--value is repeated"), (("text.trim@1", "--format", "json", "--format", "json"), "--format is repeated"),
    (("text.trim@1", "--format", "yaml", "{}"), "--format is json or human"), (("text.trim@1", "--format"), "--format is json or human"),
    *((("text.trim@1", short), f"{short} is not an option") for short in ("-h", "-v", "-", "-Infinity")), (("text.trim@1", "--value", "-f", "json"), "-f is not"),
    (("text.trim@1", "--a\nusage: b", "{}"), "--a\\nusage: b is not an option"),
    (("text.trim@1", "{}", "{}"), "one JSON"), (("text.trim@1", "{}", "--value"), "one JSON"),
    (("text.trim@1", "--value", "--format", "human", "{}"), "no human format"), (("text.trim@1", "--format", "human", "--value", "{}"), "no human format")])
def test_c1_27_another_grammar_invokes_nothing(argv, why):
    class Never:
        def invoke(self, *_):
            pytest.fail("it was invoked")
    code, out, err = ran(*argv, service=Never())
    assert (code, out) == (1, "") and why in err and USAGE in err


def test_c1_27_the_options_go_in_any_order():
    value = '{"text": " a "}'
    assert ran("text.trim@1", "--value", "--format", "json", value) == ran("text.trim@1", "--format", "json", "--value", value) == (0, '{"text": "a"}\n', "")


def test_c1_27_a_terminal_with_nothing_given_shows_the_usage():
    code, out, err = ran("text.trim@1", given=Terminal())
    assert (code, out) == (1, "") and USAGE in err


A = '{"text": "a"}'


def test_c1_27_a_value_given_twice_is_refused(tmp_path):
    file = tmp_path / "payload.json"
    file.write_text(A)
    code, out, err = ran("text.trim@1", A, given=A)
    assert (code, out) == (1, "") and "not both" in err
    with open(file) as given:
        assert ran("text.trim@1", A, given=given)[0] == 1
        given.seek(0, 2)
        assert ran("text.trim@1", A, given=given)[0] == 0  # it was all read before
    piped = run("text.trim@1", A, given=A.encode())
    assert piped.returncode == 1 and piped.stdout == b"" and b"not both" in piped.stderr


def test_c1_27_an_input_with_nothing_is_not_a_second_value():
    assert ran("text.trim@1", A, given=Terminal())[0] == 0
    assert run("text.trim@1", A, given=b"").returncode == 0  # a pipe that ended
    with open(os.devnull) as nothing:
        assert ran("text.trim@1", A, given=nothing)[0] == 0
    reads, writes = os.pipe()  # one that stays open, as a program leaves it
    try:
        with open(reads) as idle:
            assert ran("text.trim@1", A, given=idle)[0] == 0
    finally:
        os.close(writes)


def test_c1_27_a_negative_number_is_json():
    assert ran("text.trim@1", "-1") == ran("text.trim@1", given="-1")
    assert json.loads(ran("text.trim@1", "-1")[1])["error"]["code"] == "INVALID_INPUT"


@pytest.mark.parametrize("text, message", [("", "not JSON"), ("{", "not JSON"), ('{"text": "a", "text": "b"}', "a key is repeated"), ('{"text": NaN}', "NaN is not a number of JSON")])
def test_c1_27_what_is_not_json_is_an_envelope_too(text, message):
    for code, out, _ in (ran("text.trim@1", given=text), ran("text.trim@1", text)):
        assert code == 1 and json.loads(out) == {"protocol": 1, "capability": "text.trim@1", "status": "error", "error": {"code": "NOT_DATA", "message": message}}


def test_c1_27_a_bad_json_does_not_tell_what_is_hidden():
    for name in ("test.hidden@1", "no.such@1"):
        assert json.loads(ran(name, "{")[1])["error"]["code"] == "UNKNOWN_CAPABILITY"


def test_c1_27_no_more_is_read_than_what_is_needed():
    class Endless(io.StringIO):
        def read(self, size=-1):
            assert 0 < size <= MAX_BYTES + 1
            return "a" * size
    assert json.loads(ran("text.trim@1", given=Endless())[1])["error"]["message"] == "too large"


# C1-30

def test_c1_30_help_is_the_list_of_what_is_seen():
    code, out, err = ran("--help")
    assert (code, err) == (0, "") and USAGE in out
    assert re.findall(r"^  (\S+@\d)  +(.+)$", out, re.M) == [(one["id"], one["description"]) for one in Client(SERVICE).list()["result"]["capabilities"]]
    assert "hidden" not in out


@pytest.mark.parametrize("more", [(), ("--value",)])
def test_c1_30_help_of_one_is_the_one_of_reflection(more):
    assert ran("text.trim@1", "--help", *more) == (0, Client(SERVICE).help("text.trim@1")["result"]["text"] + "\n", "")


@pytest.mark.parametrize("name", ["no.such@1", "test.hidden@1"])
def test_c1_30_help_of_what_is_not_there_says_so(name):
    assert ran(name, "--help") == (1, "", f"{name}: error\nerror:\n  code: UNKNOWN_CAPABILITY\n  message: No such capability here\n")


# C1-34

@pytest.mark.parametrize("one", VECTORS, ids=NAMES)
def test_c1_34_the_human_format_leaves_nothing_out(one):
    code, out, err = ran(one["capability"], "--format", "human", json.dumps(one["input"]))
    assert (code, err) == (one["code"], "") and out.startswith(f"{one['capability']}: {one['answer']['status']}\n")

    def leaves(value):
        inner = value.values() if isinstance(value, dict) else value if isinstance(value, list) else None
        return [value] if inner is None else [leaf for one in inner for leaf in leaves(one)]
    for leaf in leaves(one["answer"]):
        assert (json.dumps(leaf) if leaf == "" or not isinstance(leaf, str) else leaf) in out


def test_c1_34_the_values_are_told_apart():
    answer = {"protocol": 1, "capability": "a.b@1", "status": "ok", "result": {
        "a": [1, "1", None, "null", True, "true", "", " x", 0.5, [], {}, "a: b"], "b": {"c": "one\ntwo", "d": [{"e": 1}, [2]]}}}
    assert human(answer).split("\n") == [
        "a.b@1: ok", "result:", "  a:", "    - 1", '    - "1"', "    - null", '    - "null"', "    - true", '    - "true"', '    - ""', '    - " x"',
        "    - 0.5", "    - []", "    - {}", "    - a: b", "  b:", "    c:", "      one", "      two", "    d:", "      -", "        e: 1", "      -", "        - 2"]


def test_c1_34_a_terminal_obeys_nothing_of_a_value():
    bad = "\x1b[31mred\x07\x7f\x9b\u202e\r"
    shown = ran("test.same@1", "--format", "human", json.dumps({bad: bad, "more": f"{bad}\n{bad}"}))[1]
    assert all(c.isprintable() or c == "\n" for c in shown) and "\\u001b[31mred" in shown


def test_c1_34_a_new_line_does_not_make_a_field():
    answer = {"protocol": 1, "capability": "a.b@1\nstatus: ok", "status": "error", "error": {"k\n  more": "v", "message": "one\nerror: two"}}
    assert human(answer).split("\n") == ["a.b@1\\nstatus: ok: error", "error:", "  k\\n  more: v", "  message:", "    one", "    error: two"]
    split = Service([Provider("test", TEST.types, (Binding({**made("test.a@1").descriptor, "description": "One\n  test.b@1  Two"}, QUERY, len, True),))])
    assert "  test.a@1            One\\n  test.b@1  Two\n" in ran("--help", service=split)[1]


# C1-31 and 33; and a whole process, with its real streams

def run(*argv, given=b"", **env):
    return subprocess.run([sys.executable, str(ROOT / "examples/toolbox.py"), *argv], input=given, capture_output=True,
                          env={"PYTHONPATH": str(ROOT / "src"), **env})


def test_c1_31_a_host_makes_its_own_command():
    done = run("text.trim@1", "--value", given='{"text": " é "}'.encode(), PYTHONIOENCODING="ascii")
    assert (done.returncode, done.stdout.decode(), done.stderr) == (0, '{"text": "é"}\n', b"")
    assert b"usage: toolbox.py NAME@VERSION" in run("--help").stdout
    assert json.loads(run("text.trim@1", given=b'{"text": "\xff"}').stdout)["error"]["code"] == "NOT_DATA"
    assert "scripts" not in (ROOT / "pyproject.toml").read_text(encoding="utf-8")


def test_the_example_of_the_readme_runs():
    block = next(code for code in re.findall(r"```python\n(.*?)```", (ROOT / "README.md").read_text(encoding="utf-8"), re.S) if "words" in code)
    names: dict = {}
    exec(block, names)
    assert names["client"].invoke("words.count@1", {"text": "one two"})["result"] == {"count": 2}
