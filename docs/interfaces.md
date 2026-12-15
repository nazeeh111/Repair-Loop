# CLI, Python and local HTTP

Use `repair-loop --state DIR COMMAND` to choose a workspace. The default is `.repair-loop`. Subcommands provide `--help`. Commands output JSON except for the installer, HTTP service URL, binary OTLP export and text handoffs. Exit 0 means success, 2 means invalid input or a refused operation, 3 means a failed evaluation or a keep decision, and 4 means an unconfirmed export. A shell pipeline must inspect the actual command's status.

| Job | Arguments |
| --- | --- |
| Run both rehearsals | `demo [--out NEW_DIRECTORY] [--keep]` |
| Print sample material | `example KIND PART` |
| Start a workspace | `init --grant FILE [--config FILE] [--knowledge FILE]` |
| Lookup or record a minimal trace | `run INPUT` or `trace INPUT`, optionally `--config FILE` |
| Grade independently | `evaluate ACTUAL_JSON EXPECTED_JSON` |
| Reconstruct from recorded input and output | `bind FILE [--binary] [--span ID]` or `langfuse bind TRACE_ID [--span ID]` |
| Import and export | `import PATH [--binary] [--summary]`, `export PATH --format FORMAT` |
| Langfuse project operations | `langfuse pull TRACE_ID`, `langfuse push FILE`, `langfuse reconcile EFFECT_ID` |
| Ask a provider | `propose SUITE TRACE` or `codex SUITE TRACE` |
| Compare and check | `check SUITE TRACE [--reply FILE_OR_DASH]` |
| Inspect | `show ID`, `history`, `x-factor ID` |
| Make an approved local change | `promote SUITE TRACE ID` or `rollback HEAD` |
| Record an external observation | `record TRACE ACTUAL_JSON EXPECTED_JSON` or `observations` |
| Build a development prior | `learn ID [ID ...]` |
| Review interactively | `serve --demo` or `serve --suite SUITE --trace TRACE [--port 8731] [--allow-release]` |
| Export an offline review | `report --demo --out NEW_FILE` or `report --suite SUITE --trace TRACE --out NEW_FILE` |

KIND selects either retrieval or tool. PART selects suite, grant, trace, input or base. FORMAT selects otlp, langfuse or protobuf.

`demo --keep` requires `--out`. It leaves two local releases active. Inspect each with `--state NEW_DIRECTORY/retrieval history` or `--state NEW_DIRECTORY/tool history`. For a non-demo report the controller performs the checks against a baseline before exporting. Once promoted the review shows the active experiment.

## Python provider

The Python interface runs trusted code in the controller process. An in-process provider receives a copy of the public failure including raw application inputs and the visible incident answer. Use an external ranking envelope for less trusted models. Do not give another operator's code access to the process.

```python
from repair_loop.ledger import Ledger
from repair_loop.loop import investigate
from repair_loop.core import read

def propose(public):
    # The host validates every dictionary against the identical finite edit set.
    return sorted(public["actions"], key=lambda p: "code.argument" not in p)

store = Ledger(".repair-loop")
report = investigate(
    store, read("work/operator/suite.json"), read("work/operator/trace.json"),
    provider=propose,
)
print(report["verdict"], report.get("diff"))
```

The provider may rank a subset. Leaving out the only plausible rival can cause abstention. The separate `repair_loop.application.execute`, `observe` and `repair_loop.checks.grade` functions do not require a ledger.

## Serve a local workspace

For the disposable demo run `repair-loop serve --demo` and use the printed address. It serves only synthetic examples and accepts local replay changes. For your own data, set `REPAIR_LOOP_TOKEN` through your process manager to a random ASCII secret of at least 32 characters. Use the same secret in your local browser or an Authorization header. Keep tokens out of command history, URLs and public evidence.

```sh
repair-loop --state .repair-loop serve --suite work/operator/suite.json --trace work/operator/trace.json
```

The server binds only to `127.0.0.1`. It accepts the printed host, a matching browser origin, and JSON requests of at most 4 MiB. Release actions require both the service's `--allow-release` and an existing local grant. A client cannot select a file, change the objective, or change a grant. Use a single trusted operator per workspace. No CORS, public listener, TLS termination or external deployment is provided.

| Method and path | Body | Result |
| --- | --- | --- |
| `GET /api/projects` | None | Active heads, evidence, history and available actions |
| `POST /api/APP/check` | `{}` or `{"reply": RANKING}` | Freshly checked report with an experiment ID |
| `POST /api/APP/lookup` | `{"input": REQUEST}` | Answer from the current pointer |
| `POST /api/APP/promote` | `{"experiment": ID}` | Updated project and head |
| `POST /api/APP/rollback` | `{"head": HASH}` | Restored project and new history entry |
| `POST /v1/traces` | OTLP JSON or protobuf | Empty OTLP success response on a single-project server |

APP is the owner's application identifier. A valid input that conflicts with a grant or experiment returns HTTP 409. Read back the current head before retrying an interrupted write. The WSGI class `repair_loop.api.Server` takes a list of `Project` objects, the expected host including port, and the local token. [Its tests](../tests/test_api.py) include an actual request body, response headers and release readback without requiring a TCP listener.
