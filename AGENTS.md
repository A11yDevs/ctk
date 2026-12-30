# CTK development

The CTK is a library: it registers, describes, validates and invokes capabilities for a host. It was proposed in [SEP-0005](https://github.com/A11yDevs/sawe/blob/main/docs/architecture/sep/sep-0005-reflective-composable-capabilities.md) of the SAWE. What is being built is in the specifications of slices [C1](https://github.com/A11yDevs/sawe/blob/main/docs/specs/sep-0005/especificacao-c1.md), [C2](https://github.com/A11yDevs/sawe/blob/main/docs/specs/sep-0005/especificacao-c2.md) and [C3a, first part](https://github.com/A11yDevs/sawe/blob/main/docs/specs/sep-0005/especificacao-c3a-1.md) (7.3), in Portuguese; their requirements (`C1-nn`, `C2-nn`) are cited in the tests. If the specification and the code cannot agree, stop and report.

## Code rules

- The core uses only the standard library. It imports no provider, host, engine or transport, and names no domain.
- A new capability is a new provider. It must not need a change in `src/ctk`.
- Functions, immutable values and `Protocol`. No class hierarchy, automatic injection or option without a use.
- The class of effect and the neutrality of a capability are said in code, by its binding, and never by a descriptor or a payload.
- What cannot be decided is refused. An unknown never becomes a yes, and an effect that may have started is never an error.
- What has a local effect needs the offer of the host, the intention of the caller and the mediation. A failure after it ran is uncertain, and nothing is repeated.
- A composition is data, and only of queries. It gives nobody more than its steps give.
- What a caller cannot see is told exactly as what does not exist.
- Code, messages and documentation are in English.

## Gates

```sh
python -m pip install -e '.[dev]'
python -m pytest -q
python tests/mutations.py
git diff --check
```

`tests/mutations.py` runs the tests without a mutation first. A mutation counts as found only when a test fails, and not when the tests could not be collected. The CI must be green in every version of Python that it runs, and stay under 3 minutes.

## Contributing

One pull request at a time, on a new branch, with the requirements it meets and the test that proves each one. Only the maintainer merges, tags and releases. This repository is public: no paths, account data or tokens of anyone's machine.
