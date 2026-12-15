# Repair Loop

**Find which change recovers a failed lookup. Check it on new requests before releasing it.**

Repair Loop is a self-hosted workbench for retrieval and tool failures. An operator supplies a trace, replayable inputs, protected checks and a grant. The workbench tests competing explanations, shows a one-field diff and retains a reversible release history.

[Install](#try-both-failures) · [Use your own inputs](docs/operations.md) · [CLI and HTTP API](docs/interfaces.md) · [Tracing and providers](docs/integrations.md) · [Benchmarks](research/README.md) · [Paper](output/pdf/controlled-replay.pdf) · [LaTeX source](output/pdf/controlled-replay-source.tar.gz)

## Try both failures

On macOS or Linux with Python 3.11 or newer, run this from a terminal. All checks in the demo run locally without a model, network service or package download.

```sh
git clone https://github.com/nazeeh111/Repair-Loop.git
cd Repair-Loop
./install.sh
.build/bin/repair-loop demo
```

Two departure boards return **No record** for the same North Pier question. Repair Loop tests each change against the original request.

| Controlled replay | Board A | Board B |
| --- | --- | --- |
| Keep the original configuration | No record | No record |
| Read a second search result | **07:40** | No record |
| Decode the tool argument | No record | **07:40** |

**Board A** put an archived listing first. **Board B** sent `NP%2F12` to a tool that expected `NP/12`. Each patch must recover the incident and pass two fresh requests, two protected requests and a follow-up. The demo then reads **21:35** on a new request through the local release pointer, rolls back and confirms that the lookup fails again. Look for `"rolled_back": true` twice. [Three runs with individual checks](evidence/rehearsals.json)

[Start from an existing Langfuse or OTLP failure](docs/recorded-inputs.md)

## Inspect and decide

```sh
.build/bin/repair-loop serve --demo
```

Open [the local workbench](http://127.0.0.1:8731) after startup. Select either incident, compare the two outcomes and inspect the unified diff. **Release locally** switches the temporary workspace. **Roll back** restores the previous configuration. To review the evidence without running a server, generate one standalone HTML file.

```sh
.build/bin/repair-loop report --demo --out review.html
```

[Release files](https://github.com/nazeeh111/Repair-Loop/releases/tag/v0.1.0) include the wheel, a standalone report, the paper and the source archive.

### What the first version covers

- Replay a document lookup, a SQLite FTS5 ticket search or a fuzzy archive lookup with paged records. The [input contract](docs/operations.md) is finite. Other applications need an adapter that can reproduce their observed behavior.
- Trace and evaluate independently. Exchange OTLP and Langfuse observations, use a Python provider or send a bounded proposal request to Codex. Optionally export a research note for X Factor.
- Version a search instruction, skill, ranking, tokenization, retrieval depth, pagination or a typed key transformation. Proposed edits are data. The controller owns the grader, allowed operations and hidden requests.
- Keep incomplete runs resumable. Invalidate evidence when its inputs or release epoch change. Require matching readback for uncertain Langfuse exports.
- Release only to the workspace's local replay pointer. Staging and production records remain separate observations. External deployment, unrestricted code execution and multi-tenant hosting are outside this release. [Trust model](SECURITY.md)

## Did controlled testing help?

At a cap of six public request trials per incident, the weighted method passed every check on **128 of 156** constructed incidents. The strongest full-trace agent passed **132**. The methods tied on the single retrieval and tool families. All four additional agent successes came from mixed cases.

| Policy | Durable repairs | Work per durable repair |
| --- | ---: | ---: |
| Full-trace planning agent | 132 | 60.91 |
| Native Langfuse dataset sweep | 131 | 64.80 |
| Repair Loop with development history | 128 | 61.35 |
| Nearest example with probes | 123 | 62.80 |
| Scripted fixes | 122 | 66.35 |
| GEPA-style search | 116 | 73.11 |

Work sums requests, computed rankings and page lookups, including unsuccessful attempts. Charging the entire development bank to Repair Loop raises its cost to **97.24** per success on this panel. Reusing a ranking saved 223 ranking computations at identical outcomes. No production cost or reliability claim follows from this replay study.

[Read the methods and limitations](research/README.md) · [Inspect individual events](evidence/README.md) · [Reproduce two public library reports](research/README.md#public-issue-reproductions) · [Contribute](CONTRIBUTING.md) · [Release history](CHANGELOG.md) · [MIT license](LICENSE) · [Third-party materials](THIRD_PARTY.md)
