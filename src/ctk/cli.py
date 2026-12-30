"""The command line of any toolbox: one exact name, one JSON value, one envelope. The host calls ``main`` with its service."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Sequence, TextIO

from .schema import MAX_BYTES, NotData, loads
from .service import Service

CODES = {"ok": 0, "observed": 0, "denied": 2, "refused": 2, "pending": 3}  # anything else ends with 1
FORMATS = ("json", "human")


class BadUse(ValueError):
    """The words are not of the grammar. Nothing is invoked."""


def main(service: Service, argv: Sequence[str] | None = None, *, stdin: TextIO | None = None, stdout: TextIO | None = None,
         stderr: TextIO | None = None, prog: str | None = None) -> int:
    """Answer one command, and return the code to exit with.

    The output has the envelope, or the bare result with ``--value``; everything that is not an answer goes to the error output.
    When the value is given as an argument, the input is not read: a program can leave it open, and reading it could wait forever.
    """
    argv = sys.argv[1:] if argv is None else argv
    stdin, stdout, stderr = stdin or sys.stdin, stdout or sys.stdout, stderr or sys.stderr
    usage = f"usage: {prog or Path(sys.argv[0]).name} NAME@VERSION [--value] [--format json|human] [JSON]"
    try:
        if list(argv) == ["--help"]:
            return _help(service, "reflect.list@1", {}, lambda found: _catalog(usage, found), stdout, stderr)
        name, options, given = _parse(argv)
        if "--help" in options:
            return _help(service, "reflect.help@1", {"capability": name}, lambda found: found["text"], stdout, stderr)
        if given is None and (stdin is None or stdin.isatty()):
            raise BadUse("give the JSON as an argument or on the input")
    except BadUse as exc:
        _write(stderr, f"{exc}\n{usage}\nTry --help, or NAME@VERSION --help")
        return 1
    try:
        value: Any = loads(_read(stdin) if given is None else given)
    except NotData as exc:
        value = exc  # the service says it, and only of a capability that is there
    answer = service.invoke(name, value)
    code = CODES.get(answer["status"], 1)
    if "--value" not in options:
        _write(stdout, human(answer) if options.get("--format") == "human" else _json(answer))
    elif answer["status"] == "ok":
        _write(stdout, _json(answer["result"]))
    else:  # whoever reads the output takes it for a result: nothing goes there, and the code is never 0
        _write(stderr, _json(answer))
        code = code or 1
    return code


def _parse(argv: Sequence[str]) -> tuple[str, dict[str, str], str | None]:
    words = list(argv)
    if not words or words[0].startswith("-"):
        raise BadUse("the name of a capability comes first")
    name, options = words.pop(0), {}
    while words and words[0].startswith("--"):
        option = words.pop(0)
        if option not in ("--value", "--format", "--help"):
            raise BadUse(f"{_plain(option)} is not an option")
        if option in options:
            raise BadUse(f"{option} is repeated")
        options[option] = ""
        if option == "--format":
            if not words or words[0] not in FORMATS:
                raise BadUse(f"--format is {' or '.join(FORMATS)}")
            options[option] = words.pop(0)
    if len(words) > 1:
        raise BadUse("one JSON, after the options")
    if "--value" in options and options.get("--format") == "human":
        raise BadUse("--value is for programs, and has no human format")
    return name, options, words[0] if words else None


def _help(service: Service, name: str, value: dict[str, Any], tell: Any, stdout: TextIO, stderr: TextIO) -> int:
    answer = service.invoke(name, value)
    if answer["status"] != "ok":
        _write(stderr, human({**answer, "capability": value.get("capability", name)}))  # of the name that the person gave
        return 1
    _write(stdout, _plain(tell(answer["result"])))
    return 0


def _catalog(usage: str, found: dict[str, Any]) -> str:
    listed = found["capabilities"]
    width = max(len(one["id"]) for one in listed)
    return "\n".join([usage, "", *(f"  {one['id']:{width}}  {'(deprecated) ' if one['deprecated'] else ''}{one['description']}" for one in listed),
                      "", "NAME@VERSION --help tells more of one."])


def human(answer: dict[str, Any]) -> str:
    """Any envelope, for a person. There is nothing here of any capability, and nothing of the envelope is left out."""
    rest = {key: value for key, value in answer.items() if key not in ("protocol", "capability", "status")}
    return "\n".join([f"{_plain(answer['capability'])}: {answer['status']}", *_tree(rest)])


def _tree(value: Any) -> list[str]:
    items = [(f"{_plain(k)}:", v) for k, v in value.items()] if isinstance(value, dict) else [("-", v) for v in value]
    lines = []
    for mark, inner in items:
        if isinstance(inner, (dict, list)) and inner:
            lines += [mark, *(f"  {line}" for line in _tree(inner))]
        elif isinstance(inner, str) and "\n" in inner:
            lines += [mark, *(f"  {line}" for line in _plain(inner).split("\n"))]
        else:
            lines.append(f"{mark} {_scalar(inner)}")
    return lines


def _scalar(value: Any) -> str:
    """A text goes without quotes, unless it would be read as another value: "1" is not 1, and "" is not nothing."""
    if isinstance(value, str) and value and value == value.strip():
        try:
            loads(value)
        except NotData:
            return _plain(value)
    return _plain(_json(value))


def _plain(text: str) -> str:
    """Without what a terminal would obey instead of showing."""
    return "".join(c if c.isprintable() or c == "\n" else json.dumps(c)[1:-1] if c != "\x7f" else "\\u007f" for c in text)


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _read(stream: TextIO) -> str | bytes:
    """No more than what is needed to know that it is too large. The bytes, if there are any: the text could hide a bad one."""
    return getattr(stream, "buffer", stream).read(MAX_BYTES + 1)


def _write(stream: TextIO, text: str) -> None:
    """Always in UTF-8, whatever the terminal says, because that is what JSON is."""
    if (raw := getattr(stream, "buffer", None)) is None:
        stream.write(f"{text}\n")
    else:
        stream.flush()
        raw.write(f"{text}\n".encode(errors="backslashreplace"))
        raw.flush()
