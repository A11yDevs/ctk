# Capability Toolkit (CTK)

A domain-independent toolkit for building **reflective, typed, and composable capability toolboxes** for humans and AI agents.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

> **Project status:** Early design and prototyping. CTK is being developed incrementally. The examples below illustrate the intended architecture and interfaces, not an implemented or stable API. What exists so far is the core: data, types, the registry, the service that invokes queries, and reflection. There is no command line and no release yet.

## Why CTK?

Software functionality is commonly exposed through independent command-line interfaces, APIs, SDKs, and integration layers. Each may describe the same operation differently, duplicate validation logic, and require users or agents to learn implementation-specific conventions.

CTK proposes a common foundation for describing, discovering, validating, invoking, and composing capabilities. A capability should be defined once and exposed through multiple interfaces without duplicating its semantic contract or bypassing the host's security policies.

The goal is to make software functionality easier to discover and reuse, regardless of whether it is invoked by a person, an AI agent, or another program.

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

The same registered contract is intended to drive machine-readable discovery, validation, human-readable help, and invocation. JSON is the proposed value format, with JSON Lines (JSONL) for framed requests.

### Compose

A host can register a typed sequence of existing capabilities as a new capability. For example, the following conceptual composition could be exposed as `text.clean@1`:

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

The intended SDK builds the same serializable representation that can be written by hand, checked without executing capabilities, and submitted through the same invocation service. The initial public composition model is deliberately limited to query capabilities, including pure computations, with no mutation of managed state.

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
3. Support bounded, typed, declarative composition and a programmatic builder.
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
