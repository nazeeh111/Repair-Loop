# Start with an existing recorded failure

Use this path when a tracing system captured the complete input and output of a lookup, before you installed Repair Loop. When a span already contains a `repair.loop` or `repair_loop_v1` binding, use [import](integrations.md) directly.

## Try two recorded failures offline

The release includes [an incomplete search](../evidence/sdk/retrieval.json) and [a tool-argument mismatch](../evidence/sdk/tool.json) as OTLP JSON examples. They preserve the two input and output attributes produced from synthetic requests by the Langfuse Python SDK and decoded from its binary spans. Resource fields and timing are omitted. The identifiers are deterministic replacements.

Run `python3 scripts/reproduce.py --recorded` from the checkout. The script installs a local copy in a temporary directory and runs the standard rehearsals. It then builds two separate operator workspaces, binds each captured request and answer, compares all independent checks and diffs with the rehearsal, reads the corrected answer and rolls back. This path needs neither SDK dependencies nor service credentials. To inspect just one example with the [operator workspace](operations.md#follow-one-repair-by-hand) initialized for the tool failure, run the following before promotion.

```sh
python3 -m repair_loop bind evidence/sdk/tool.json > work/operator/bound.json
python3 -m repair_loop check work/operator/suite.json work/operator/bound.json
```

## What must match

The span's input must have the [request fields](operations.md#bring-a-failing-request) of a supported adapter, including the authorized document snapshot and tool pages. The output must be a string, explicit JSON null or an object containing only `answer`. A missing output is different from a recorded null. If a tool reports null as text, encode the answer in an object to remove ambiguity. For a different upstream schema, adapt the request and response under the application owner's control first.

Accepted file forms are a Langfuse observation, a v2 observations page, a trace with an observations list, or an OTLP collection. OTLP spans may use `langfuse.observation.input` and `langfuse.observation.output`, or `input.value` and `output.value`. If an OTLP attribute called `repair.release` or a Langfuse metadata field called `repair_release` supplies a version, it must match the current configuration digest.

## Reproduce the original output

Create the [example workspace](operations.md#follow-one-repair-by-hand) before a release, or use a private workspace with your own configuration. For a complete local example, package just the visible request from the walkthrough.

```sh
python3 - <<'PY'
import json
from pathlib import Path
root = Path("work/operator")
record = {
    "traceId": "departure-observation", "id": "lookup",
    "input": json.loads((root / "request.json").read_text()),
    "output": {"answer": None}
}
(root / "observation.json").write_text(json.dumps(record))
PY
python3 -m repair_loop bind work/operator/observation.json --span lookup >work/operator/recording.json
python3 -m repair_loop check work/operator/suite.json work/operator/recording.json
```

For binary OTLP add `--binary`. For direct project reads, `langfuse bind TRACE_ID --span OBSERVATION_ID` explicitly requests I/O from the configured Langfuse project. Ordinary `langfuse pull` excludes the I/O group. Data minimization is preferable when the bound receipt is available.

When two spans have the required input and output, select one. The controller reruns the local adapter on the recorded request and refuses a different answer. It preserves digests of the source document, trace ID and observation ID. It also records whether the source specified a release. It never copies the input text into the journal. Supply this same bound file during approval. Changing the source invalidates the experiment, even if a new observation had an identical output.

**Interpretation.** Matching the observed input and answer supports a replay. The intermediate rank and tool calls are reconstructed. They can differ from the original process. The environment comes from the operator's workspace and carries no proof that an external deployment ran. Exporting the minimized local lookup strips the external provenance wrapper.

## Exercise the real SDK offline

In the study environment, `env -i PATH=/usr/bin:/bin .venv-study/bin/python scripts/sdk_roundtrip.py` sends synthetic examples through the Langfuse SDK with an in-memory exporter and an outbound connection guard. The script checks object and pre-encoded metadata, then binds an I/O span and performs a local verification, release readback and rollback. Add `--examples work/regenerated-sdk` to write the minimized examples to a new directory. Compare both files with the [published examples](../evidence/README.md). Other SDK versions can serialize identical application data differently.
