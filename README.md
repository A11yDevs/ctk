# Capability Toolkit (CTK)

A domain-independent toolkit for building **reflective, typed, and composable capability toolboxes** for humans and AI agents.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

> **Project status:** Early design and prototyping. CTK is being developed incrementally. Version 0.3.0 registers, describes, validates, invokes and composes queries, from a command line and from Python, and invokes what has a local effect when the host offers it; [Use it now](#use-it-now) shows how. The other examples below illustrate the intended architecture and interfaces, not an implemented or stable API.

## Why CTK?

Software functionality is commonly exposed through independent command-line interfaces, APIs, SDKs, and integration layers. Each may describe the same operation differently, duplicate validation logic, and require users or agents to learn implementation-specific conventions.

CTK proposes a common foundation for describing, discovering, validating, invoking, and composing capabilities. A capability should be defined once and exposed through multiple interfaces without duplicating its semantic contract or bypassing the host's security policies.

The goal is to make software functionality easier to discover and reuse, regardless of whether it is invoked by a person, an AI agent, or another program.

## Use it now

`python -m pip install` the wheel of the [release](https://github.com/A11yDevs/ctk/releases). It needs Python 3.11 or later, and nothing else. A host chooses the providers and gives the service to an interface; this is all of [examples/toolbox.py](examples/toolbox.py):

```python
import sys

from ctk import Service
from ctk.cli import main
from ctk.text import TEXT

sys.exit(main(Service([TEXT])))
```

```bash
python examples/toolbox.py --help
python examples/toolbox.py text.trim@1 --help
python examples/toolbox.py text.trim@1 '{"text": "  hello  "}'
echo '{"text": "  hello  "}' | python examples/toolbox.py text.trim@1 --value
```

A provider brings a type once, and a descriptor and a function for each capability. Reflection, help, validation and both interfaces come from them:

```python
from ctk import QUERY, Binding, Provider, Service
from ctk.sdk import Client

words = Provider("words", {
    "words.text@1": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"], "additionalProperties": False},
    "words.count@1": {"type": "object", "properties": {"count": {"type": "integer"}}, "required": ["count"], "additionalProperties": False},
}, (Binding({
    "id": "words.count@1", "descriptorVersion": 1, "description": "How many words a text has.",
    "inputType": "words.text@1", "outputType": "words.count@1", "effects": {"class": QUERY},
}, QUERY, lambda value, call: {"count": len(value["text"].split())}, neutral=True),))

client = Client(Service([words]))
client.invoke("words.count@1", {"text": "one two"})["result"]  # {'count': 2}
```

- **An answer is an envelope with a `status`.** Only `ok` has a `result`. The command ends with 0 for `ok` and `observed`, 2 for `denied` and `refused`, 3 for `pending`, and 1 for the rest. With `--value` the output has the bare result, and only `ok` ends with 0.
- **The JSON is given once,** as an argument or on the input. If both have something the command is refused. The input is not waited for, so what another program writes there later is not noticed; inside a loop that reads a file, add `</dev/null`.
- **A capability that is not `neutral` needs a host.** Without a `context` and a `mediation`, given to `Service`, it is not there: not to be invoked, listed or described.
- **A time limit is not enforced here.** The implementation gets `timeout_ms` in its second argument, and has to keep to it.
- **Only queries are invoked, unless the host offers more.** See [below](#invoke-what-has-a-local-effect). One with another effect can be registered and described, and is refused.

### Invoke what has a local effect

A capability of class `local` records something of the host itself. It is done only if all of these are there, and none of them replaces another:

1. **The host offers the class:** `Service([...], offers=(QUERY, LOCAL))`. The default is only queries, and `sensitive` cannot be offered.
2. **The caller asks for the execution, in each call:** `client.invoke(name, value, execute=True)`, or `main(service, execute=True)`, where the host decides how its command line says it. Without it the answer is `refused`, with `EXECUTE_REQUIRED`. It is an intention, and no authority.
3. **The mediation of the host has nothing against it.**

- **A failure after it ran is `uncertain`,** with `IMPLEMENTATION_FAILED`, and not an `error`: it may have been done. Look before asking again. An implementation that knows more says it, with an `Outcome` of its own and the `operation` to observe.
- **It is called once.** Nothing is repeated, cancelled or undone here, and one that took long is still what it said.
- **It is never a step of a composition,** and does not go with `--value`.

### Compose

There are two ways to chain capabilities, and they are not the same thing:

| | In the shell, with `--value` | In the CTK, with a composition |
| --- | --- | --- |
| What goes from one to the next | A bare JSON value. The name of its type is lost | A value of a declared type |
| When a mismatch is seen | When the next command reads the value, and only if its form is wrong | Before anything runs, and by the name of the type, even if the form is the same |
| Who sees the whole | Nobody: each command is a call of its own | `compose.check@1`, which looks at every step before the first |
| Limits of calls and time | None for the whole | Declared, for the whole |
| Good for | Trying things, and using other programs in between | What is reviewed, repeated or installed |

In the shell, a command that fails writes no value, and the next one refuses the empty input. Use `pipefail` to get its code:

```bash
set -o pipefail
python examples/toolbox.py text.normalize@1 --value '{"text": "  hello  "}' | python examples/toolbox.py text.trim@1 --value
```

A composition is data: a sequence of queries, each taking the whole result of the one before.

```json
{
  "compositionVersion": 1,
  "inputType": "text.value@1",
  "outputType": "text.value@1",
  "steps": [
    {"id": "normalize", "capability": "text.normalize@1", "from": "$input"},
    {"id": "trim", "capability": "text.trim@1", "from": "normalize"}
  ],
  "output": "trim",
  "limits": {"maxCalls": 2, "timeoutMs": 2000}
}
```

`compose.check@1` takes this and says if you could run it, running nothing. `compose.run@1` takes `{"composition": ..., "input": ...}`, and checks it all again. From Python, a builder gives the same data:

```python
from ctk import Service, compose, step
from ctk.sdk import Client
from ctk.text import TEXT

client = Client(Service([TEXT]))
clean = compose(step("normalize", "text.normalize@1"), step("trim", "text.trim@1"),
                input_type="text.value@1", output_type="text.value@1", limits={"maxCalls": 2, "timeoutMs": 2000}).to_definition()

client.check(clean)["result"]                       # {'valid': True}
client.run(clean, {"text": "  hello  "})["result"]  # {'text': 'hello'}
```

A host can install one as a capability of its own, with `Binding(descriptor, QUERY, definition=clean)`: `text.clean@1` is this one. [examples/documents.py](examples/documents.py) has another, over two domains.

- **Only queries are composed,** at every level. Each step is a whole call: the host is asked about each one, and each value is validated.
- **The first answer that is not `ok` ends it.** It becomes the answer of the composition, with `step`, the way to the step that gave it. An error of the composition as a whole has no `step`. A step that is not the last and only observed gives `blocked`, with `NO_RESULT` before its own reasons.
- **`maxCalls` counts the calls of every level,** up to 64, with up to 16 steps in each. **`timeoutMs` is seen between steps:** each one is told the time that is left, nobody is interrupted, and a result that comes after the limit is not given: the answer is `unknown`. Any other answer of a late step is kept.
- **An installed composition is seen only by who sees all of its steps.** It is not a way to give access to them.

## What is a capability?

A **function** maps inputs to a result. A **capability** is a named, versioned semantic operation with an explicit contract: inputs, outputs, possible outcomes, effects, and execution conditions. It may be implemented by a function, a service, an adapter, or a composition of other capabilities.

A capability can describe what it does without requiring the caller to know how it is implemented.

| Concept | Role |
| --- | --- |
| **CTK** | Reusable infrastructure for building and operating capability toolboxes. |
| **Capability toolbox** | A configured instance containing a catalog of capabilities, trusted providers, and host policies. |
| **Provider** | A trusted extension that contributes capability definitions, types, bindings, and implementations. |
| **Capability contract** | The canonical, versioned description shared across interfaces. |

CTK is a toolkit, not a toolbox tied to a particular domain. Different projects can build their own toolboxes using the same foundation.

## Design principles

- **Reflection and self-discovery:** list, describe, validate, and obtain help for capabilities from their registered contracts.
- **Explicit types and versions:** validate structured data and use semantic types to prevent accidental composition of incompatible capabilities.
- **Functional composition:** build and inspect declarative compositions as data; prefer explicit inputs, immutable values, and controlled effects.
- **One contract, multiple interfaces:** provide a machine-friendly and human-friendly CLI, a programmatic SDK, and optional transport adapters such as MCP.
- **Extensibility by providers:** add capabilities without modifying the generic core.
- **Contextual mediation:** keep identity, authority, and policy decisions with the host. Discovery is not authorization.
- **Portability and economy of development:** reuse generic infrastructure across domains and measure the marginal cost of exposing new capabilities.

## Intended experience

The following examples use a hypothetical CTK-based CLI named `toolbox`. The syntax and capabilities are illustrative and subject to qualification.

### Discover and invoke

```bash
toolbox reflect.list@1 '{"namespace":"text"}'
toolbox reflect.describe@1 '{"capability":"text.trim@1"}'
toolbox reflect.validate@1 '{"capability":"text.trim@1","input":{"text":"  hello  "}}'
toolbox text.trim@1 '{"text":"  hello  "}'
```

The same registered contract is intended to drive machine-readable discovery, validation, human-readable help, and invocation. JSON is the value format. A batch of framed requests in JSON Lines (JSONL) is left for later, and waits for a concrete use.

## Architecture

CTK follows a functional, hexagonal architecture (**ports and adapters**). The generic core depends on contracts and abstractions, not on concrete providers, hosts, or transport implementations.

```mermaid
flowchart TD
    H["Host / composition root"] --> A["CLI · SDK · transport adapters"]
    H --> P["Trusted providers"]
    H --> M["Context and policy adapters"]
    A --> C["CTK core and ports"]
    P --> C
    M --> C
    C --> T["Generic types and contracts"]
```

Arrows indicate dependency direction, not runtime call order.

The host constructs the toolbox by registering trusted providers and connecting the context, mediation, and execution ports. CTK's core is intended to provide registry, reflection, contract validation, invocation, and bounded composition. Domain logic, external engines, persistence, and authorization policies remain outside the generic core.

This separation enables new toolboxes and adapters to reuse the same infrastructure without introducing circular dependencies or requiring a particular deployment topology.

## Security and trust boundaries

CTK is not a sandbox, an identity provider, or an authorization authority. A capability identifier is not a grant of permission.

Protected operations must be mediated using the host's verified execution context. Capability discovery respects visibility restrictions. Untrusted payloads must not install executable providers, select arbitrary imports or commands, or grant authority to themselves. Validation of a contract is not authorization to execute it.

The initial public composition model does not orchestrate effects. Any future support for effectful composition, asynchronous execution semantics, or recovery must be explicitly specified and qualified. Hosts and providers retain responsibility for their operation state, isolation, policy, and durable execution.

## Project direction

1. Validate the architectural boundary through small prototypes and more than one domain.
2. Establish the core registry, nominal types, contracts, reflection, validation, CLI, and SDK.
3. Support bounded, typed, declarative composition and a programmatic builder: sequences of queries are there since 0.2.0.
4. Qualify incremental adoption in real host applications and assess reusable protocol conventions.
5. Explore optional transport adapters and cross-project interoperability when supported by concrete use cases.

The scope, package interfaces, and compatibility commitments will be refined through implementation and qualification. CTK does not claim an established interoperability standard or production readiness.

## Related projects

CTK originated from the capability architecture proposed in the [SAWE SEP-0005](https://github.com/A11yDevs/sawe/blob/main/docs/architecture/sep/sep-0005-reflective-composable-capabilities.md).

- [SAWE — Symbolic Agentic Workflow Engine](https://github.com/A11yDevs/sawe): the first intended consumer, with agentic workflow coordination and symbolic reasoning.
- [Acessilia Toolbox](https://github.com/A11yDevs/acessilia-toolbox): a potential future consumer, providing document and accessibility-related computational capabilities.

The toolkit is intended to remain independent of both projects. Adoption and protocol compatibility must be demonstrated rather than assumed.

## Contributing

Design discussions, focused prototypes, reproducible examples, and issues describing real capability integration needs are welcome. Proposed changes should preserve the generic core's independence, the common contract boundary, and the host's authority over execution.

## License

CTK is distributed under the [MIT License](LICENSE).
