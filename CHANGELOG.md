# Changes

## 0.3.0

For the first part of slice C3a of the SEP-0005: a host can offer capabilities with a `local` effect. Protocol 1 and schema profile 1.

- `Service(..., offers=(QUERY, LOCAL))`. The default is only queries. Offering `sensitive` is an error.
- `Service.invoke(..., execute=True)`, `Client.invoke(..., execute=True)` and `ctk.cli.main(..., execute=True)`: the caller asks for the execution. Without it, `refused` with the new code `EXECUTE_REQUIRED`.
- **A `local` capability that fails after it ran is `uncertain`,** with `IMPLEMENTATION_FAILED`. A query that fails is still an `error`.
- With an execution, the command line refuses `--value`.
- A host that offers only queries gets the same answers, messages and digests as in 0.2.0. Compositions still have only queries.

## 0.2.0

Slice C2 of the SEP-0005: composition of queries. Protocol 1 and schema profile 1.

- `compose.check@1` and `compose.run@1`, for a declared sequence of up to 16 queries, checked whole before the first one runs.
- `ctk.compose` and `ctk.step`, a builder that gives the same data; `Client.check` and `Client.run`.
- A host can install a composition as a capability, with `Binding(..., definition=...)`. `text.clean@1` is an example, and `examples/documents.py` a second domain.
- **The envelope has a new field, `step`,** only in the answer of a composition that did not end `ok`, when a step was the cause. `reflect.described@1` has a new optional property, `composition`, which the digest of the catalog covers.
- Values already went through a pipe with `--value` in 0.1.0. That is now documented and tested, apart from composition.

There is no batch, no effect, and no operator besides the sequence.

## 0.1.0

The first release: slice C1 of [SEP-0005](https://github.com/A11yDevs/sawe/blob/main/docs/architecture/sep/sep-0005-reflective-composable-capabilities.md). Protocol 1 and schema profile 1.

- Strict JSON, a closed profile of JSON Schema 2020-12, and digests.
- A registry of providers, checked whole and never changed.
- One service that invokes queries, with the context and the mediation of the host.
- `reflect.list@1`, `reflect.describe@1`, `reflect.validate@1` and `reflect.help@1`.
- `ctk.cli`, a command line for any toolbox; `ctk.sdk`, a client for programs; and `ctk.text`, a provider that serves as an example.

There is no composition, batch or effect yet. The interfaces can change until 1.0: pin the exact version.
