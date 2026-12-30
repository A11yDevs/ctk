"""What has a local effect (SEP-0005, first part of C3a, 7.3). The table of that section is the oracle; the lines of C1 that it keeps
are in ``test_service.py``. The host here records in a list, and nothing of it is of any application."""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

from ctk import LOCAL, QUERY, SENSITIVE, Binding, NotData, Outcome, Provider, RegistryError, Service
from ctk.cli import main
from ctk.sdk import Client

TYPES = {"notes.text@1": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"], "additionalProperties": False}}
GOOD, SECRET = {"text": "a"}, "the password is 1234"
ASK = {"owner": "notes", "id": "1", "observe": "notes.read@1"}
BOTH = (QUERY, LOCAL)


class Notes:
    """A host that writes notes down. ``how`` is what its implementation does with ``write``, and what was asked of it is counted."""

    def __init__(self, how=lambda value, write: write(value) or value, offers=BOTH, sees=True, against=(), **more):
        self.written, self.ran, self.decided, self.told = [], [], [], []
        self._how, self._sees, self._against = how, sees, against
        bindings = (self._made("notes.add@1", LOCAL), self._made("notes.send@1", SENSITIVE), self._made("notes.read@1", QUERY), *more.get("bindings", ()))
        self.service = Service([Provider("notes", TYPES, bindings)], mediation=more.get("mediation", self), context=lambda: "someone",
                               diagnose=lambda *all: self.told.append(all), **({} if offers is None else {"offers": offers}))

    def _made(self, name, effect):
        def run(value, call):
            self.ran.append(name)
            return value if effect == QUERY else self._how(value, self.written.append)
        return Binding({"id": name, "descriptorVersion": 1, "description": "A note.", "inputType": "notes.text@1", "outputType": "notes.text@1",
                        "effects": {"class": effect}}, effect, run)

    def visible(self, context, descriptor):
        return self._sees

    def decide(self, context, descriptor, value):
        self.decided.append(descriptor["id"])
        if isinstance(self._against, Exception):
            raise self._against
        return self._against


def first(answer):
    return answer["status"], (answer.get("error") or (answer.get("reasons") or [{"code": None}])[0])["code"]


# Nothing runs before the line that decides: given, name, value, execute, answer, how many times the mediation decided

LINES = {
    "1 hidden": ({"sees": False}, "notes.add@1", GOOD, True, ("error", "UNKNOWN_CAPABILITY"), 0),
    "1 no mediation": ({"mediation": None}, "notes.add@1", GOOD, True, ("error", "UNKNOWN_CAPABILITY"), 0),
    "2 before 4 and 5": ({}, "notes.add@1", len, False, ("error", "NOT_DATA"), 0),
    "3 before 5": ({}, "notes.add@1", {}, False, ("error", "INVALID_INPUT"), 0),
    "3 before 4": ({"offers": None}, "notes.add@1", {}, True, ("error", "INVALID_INPUT"), 0),
    "4 no offer": ({"offers": None}, "notes.add@1", GOOD, True, ("refused", "NOT_OFFERED"), 0),
    "4 only queries": ({"offers": (QUERY,)}, "notes.add@1", GOOD, True, ("refused", "NOT_OFFERED"), 0),
    "4 before 5": ({"offers": None}, "notes.add@1", GOOD, False, ("refused", "NOT_OFFERED"), 0),
    "4 sensitive": ({}, "notes.send@1", GOOD, True, ("refused", "NOT_OFFERED"), 0),
    "5 no intention": ({}, "notes.add@1", GOOD, False, ("refused", "EXECUTE_REQUIRED"), 0),
    "5 before 7": ({"against": ({"code": "NO"},)}, "notes.add@1", GOOD, False, ("refused", "EXECUTE_REQUIRED"), 0),
    "6 fails": ({"against": RuntimeError(SECRET)}, "notes.add@1", GOOD, True, ("denied", "MEDIATION_UNAVAILABLE"), 1),
    "6 not a tuple": ({"against": None}, "notes.add@1", GOOD, True, ("denied", "MEDIATION_UNAVAILABLE"), 1),
    "7": ({"against": ({"code": "NO"},)}, "notes.add@1", GOOD, True, ("denied", "NO"), 1)}


@pytest.mark.parametrize("given, name, value, execute, answer, decided", LINES.values(), ids=LINES)
def test_a_refusal_runs_and_changes_nothing(given, name, value, execute, answer, decided):
    host = Notes(**given)
    assert first(host.service.invoke(name, value, execute=execute)) == answer
    assert (host.ran, host.written, len(host.decided)) == ([], [], decided)


def test_with_the_offer_the_intention_and_the_mediation_it_is_done_once():
    host = Notes()
    assert host.service.invoke("notes.add@1", GOOD, execute=True) == {
        "protocol": 1, "capability": "notes.add@1", "status": "ok", "resultType": "notes.text@1", "result": GOOD}
    assert (host.ran, host.written, host.decided) == (["notes.add@1"], [GOOD], ["notes.add@1"])


@pytest.mark.parametrize("almost", [1, "yes", "execute", None, {}, [True]], ids=repr)
def test_only_true_is_an_intention(almost):
    host = Notes()
    assert first(host.service.invoke("notes.add@1", GOOD, execute=almost)) == ("refused", "EXECUTE_REQUIRED") and not host.ran


def test_a_payload_says_no_intention():
    host = Notes()
    assert first(host.service.invoke("notes.add@1", {**GOOD, "execute": True})) == ("error", "INVALID_INPUT") and not host.ran


def test_an_intention_changes_nothing_of_a_query():
    host = Notes()
    asked = [host.service.invoke("notes.read@1", GOOD, execute=execute) for execute in (False, True)]
    assert asked[0] == asked[1] and asked[0]["status"] == "ok" and not host.written


@pytest.mark.parametrize("offers", [(QUERY, SENSITIVE), (QUERY, LOCAL, SENSITIVE), (LOCAL,), (), "query", (QUERY, "write")], ids=repr)
def test_a_host_cannot_offer_anything_else(offers):
    with pytest.raises(ValueError):
        Notes(offers=offers)


# A failure once it ran. Of a query it is an error, as before; of what may have had its effect it is not known

def raises(value, write):
    raise RuntimeError(SECRET)


def writes_and_raises(value, write):
    write(value)
    raise RuntimeError(SECRET)


def writes_and_leaves(value, write):
    write(value)
    sys.exit(SECRET)


FAILURES = {"before the effect": (raises, 0), "after the effect": (writes_and_raises, 1), "it leaves after the effect": (writes_and_leaves, 1),
            "another type": (lambda value, write: write(value) or {"text": 1}, 1), "not data": (lambda value, write: write(value) or len, 1),
            "nothing": (lambda value, write: write(value), 1), "an answer of another form": (lambda value, write: write(value) or Outcome("done"), 1),
            "an error with an operation": (lambda value, write: write(value) or Outcome("error", reasons=({"code": "A"},), operation=ASK), 1)}


@pytest.mark.parametrize("how, written", FAILURES.values(), ids=FAILURES)
def test_a_failure_of_what_ran_is_uncertain_and_is_not_repeated(how, written):
    host = Notes(how)
    answer = host.service.invoke("notes.add@1", GOOD, execute=True)
    assert answer == {"protocol": 1, "capability": "notes.add@1", "status": "uncertain", "reasons": [
        {"code": "IMPLEMENTATION_FAILED", "message": "It gave no valid answer, and it may have had its effect"}]}
    assert (len(host.ran), len(host.written)) == (1, written) and SECRET not in json.dumps(answer)
    assert [what for _, what, _ in host.told] == ["the implementation gave no valid answer"]


@pytest.mark.parametrize("said, status", [
    (Outcome("uncertain", reasons=({"code": "SEEN"},), operation=ASK), "uncertain"), (Outcome("pending", operation=ASK), "pending"),
    (Outcome("error", reasons=({"code": "NOTHING_DONE"},)), "error"), (Outcome("refused", reasons=({"code": "NO"},)), "refused")])
def test_what_the_host_knows_is_what_is_told(said, status):
    host = Notes(lambda *_: said)
    answer = host.service.invoke("notes.add@1", GOOD, execute=True)
    assert answer["status"] == status and answer.get("operation") == said.operation and len(host.ran) == 1


def test_a_record_that_took_long_is_still_what_it_said():
    late = Binding({"id": "notes.late@1", "descriptorVersion": 1, "description": "", "inputType": "notes.text@1", "outputType": "notes.text@1",
                    "effects": {"class": LOCAL}, "limits": {"timeoutMs": 1}}, LOCAL, lambda value, call: __import__("time").sleep(0.01) or value)
    assert Notes(bindings=(late,)).service.invoke("notes.late@1", GOOD, execute=True)["status"] == "ok"


# A composition has only queries, whatever is offered or asked for

def sequence(*names):
    ids = ["$input", *(f"s{n}" for n in range(len(names)))]
    return {"compositionVersion": 1, "inputType": "notes.text@1", "outputType": "notes.text@1", "output": ids[-1],
            "limits": {"maxCalls": 9, "timeoutMs": 60_000},
            "steps": [{"id": at, "capability": name, "from": origin} for at, name, origin in zip(ids[1:], names, ids)]}


def installed(*names):
    return Binding({"id": "notes.both@1", "descriptorVersion": 1, "description": "", "inputType": "notes.text@1", "outputType": "notes.text@1",
                    "effects": {"class": QUERY}}, QUERY, definition=sequence(*names))


@pytest.mark.parametrize("names", [("notes.add@1",), ("notes.read@1", "notes.add@1"), ("notes.add@1", "notes.read@1"), ("notes.both@1", "notes.add@1")])
def test_an_effect_is_refused_before_the_first_step(names):
    host = Notes(bindings=(installed("notes.read@1"),))
    assert Client(host.service).check(sequence(*names))["result"]["code"] == "HAS_EFFECT"
    answer = Client(host.service).invoke("compose.run@1", {"composition": sequence(*names), "input": GOOD}, execute=True)
    assert first(answer) == ("refused", "HAS_EFFECT") and (host.ran, host.written) == ([], [])


def test_a_composition_with_an_effect_is_not_installed():
    with pytest.raises(RegistryError, match="only queries are composed"):
        Notes(bindings=(installed("notes.read@1", "notes.add@1"),))


# The interfaces, and who only has queries

def ran(host, *argv, execute=True):
    out, err = io.StringIO(), io.StringIO()
    code = main(host.service, argv, stdin=io.StringIO(""), stdout=out, stderr=err, prog="notes", execute=execute)
    return code, out.getvalue(), err.getvalue()


@pytest.mark.parametrize("execute, code", [(True, 0), (False, 2)])
def test_the_client_and_the_command_line_give_the_same_envelope(execute, code):
    by_line, by_client = Notes(), Notes()
    ended, out, err = ran(by_line, "notes.add@1", json.dumps(GOOD), execute=execute)
    assert (ended, json.loads(out), err) == (code, Client(by_client.service).invoke("notes.add@1", GOOD, execute=execute), "")
    assert by_line.written == by_client.written == ([GOOD] if execute else [])


def test_an_uncertain_answer_does_not_end_with_0():
    code, out, err = ran(Notes(writes_and_raises), "notes.add@1", "--format", "human", json.dumps(GOOD))
    assert code == 1 and "uncertain" in out and "IMPLEMENTATION_FAILED" in out and SECRET not in out + err


@pytest.mark.parametrize("name", ["notes.add@1", "notes.read@1"])
def test_an_execution_feeds_no_pipe(name):
    host = Notes()
    code, out, err = ran(host, name, "--value", json.dumps(GOOD))
    assert (code, out, host.ran) == (1, "", []) and "--value is for queries" in err


def test_who_only_has_queries_sees_no_change():
    """The vectors of 0.2.0 run in ``test_interfaces.py`` and are the same; here, that an offer changes neither them nor the catalog."""
    sys.path.insert(0, str(Path(__file__).parent))
    from test_interfaces import SERVICE, TEST, VECTORS, Host
    from ctk.text import TEXT
    offering = Service([TEXT, TEST], mediation=Host(), context=lambda: "someone", offers=BOTH)
    assert offering.invoke("reflect.list@1", {}) == SERVICE.invoke("reflect.list@1", {})
    for one in VECTORS:
        if one["capability"] != "test.local@1":
            assert offering.invoke(one["capability"], one["input"]) == SERVICE.invoke(one["capability"], one["input"])
    for execute in (False, True):
        assert first(SERVICE.invoke("test.local@1", {}, execute=execute)) == ("refused", "NOT_OFFERED")


def test_what_is_not_data_is_said_of_what_is_there_only():
    assert first(Notes(sees=False).service.invoke("notes.add@1", NotData("x"), execute=True)) == ("error", "UNKNOWN_CAPABILITY")
