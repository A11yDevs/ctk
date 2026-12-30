# Changes

## 0.1.0

The first release: slice C1 of [SEP-0005](https://github.com/A11yDevs/sawe/blob/main/docs/architecture/sep/sep-0005-reflective-composable-capabilities.md). Protocol 1 and schema profile 1.

- Strict JSON, a closed profile of JSON Schema 2020-12, and digests.
- A registry of providers, checked whole and never changed.
- One service that invokes queries, with the context and the mediation of the host.
- `reflect.list@1`, `reflect.describe@1`, `reflect.validate@1` and `reflect.help@1`.
- `ctk.cli`, a command line for any toolbox; `ctk.sdk`, a client for programs; and `ctk.text`, a provider that serves as an example.

There is no composition, batch or effect yet. The interfaces can change until 1.0: pin the exact version.
