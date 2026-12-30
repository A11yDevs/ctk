"""A second domain: a small library, whose texts are read only with a yes of the host. Nothing of ``ctk`` changed for it.

    python examples/documents.py documents.size@1 '{"name": "poem"}'

``documents.size@1`` is a composition: it goes from a document to a text, through the provider of texts, and back.
"""
import sys

from ctk import QUERY, Binding, Outcome, Provider, Service, compose, step
from ctk.cli import main
from ctk.schema import closed
from ctk.text import TEXT

LIBRARY = {"poem": "  Roses are red \n", "diary": "Nobody reads this."}
NAME, SIZE = closed("name", name={"type": "string"}), closed("words", words={"type": "integer", "minimum": 0})


def read(value, call):
    text = LIBRARY.get(value["name"])
    return Outcome("error", reasons=({"code": "NO_DOCUMENT"},)) if text is None else {"text": text}


def count(value, call):
    return {"words": len(value["text"].split())}


def shown(name, takes, gives, description, example):
    return {"id": name, "descriptorVersion": 1, "description": description, "inputType": takes, "outputType": gives,
            "effects": {"class": QUERY}, "examples": [example]}


SIZED = compose(step("read", "documents.read@1"), step("clean", "text.clean@1"), step("count", "documents.count@1"),
                input_type="documents.name@1", output_type="documents.size@1", limits={"maxCalls": 5, "timeoutMs": 2000})

DOCUMENTS = Provider("documents", {"documents.name@1": NAME, "documents.size@1": SIZE}, (
    Binding(shown("documents.read@1", "documents.name@1", "text.value@1", "The text of a document.", {"name": "poem"}), QUERY, read),
    Binding(shown("documents.count@1", "text.value@1", "documents.size@1", "How many words a text has.", {"text": "one two"}), QUERY, count, neutral=True),
    Binding(shown("documents.size@1", "documents.name@1", "documents.size@1", "How many words a document has.", {"name": "poem"}), QUERY,
            definition=SIZED.to_definition())))


class Reader:
    """The mediation of this host: the diary is of nobody else."""

    def visible(self, context, descriptor):
        return True

    def decide(self, context, descriptor, value):
        return ({"code": "PRIVATE"},) if value.get("name") == "diary" else ()


if __name__ == "__main__":
    sys.exit(main(Service([TEXT, DOCUMENTS], mediation=Reader(), context=lambda: "a visitor")))
