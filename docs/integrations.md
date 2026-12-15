# Traces, evaluators and suggestion providers

The core can trace, grade and replay without a model, account or tracing service. The only network client in the workbench is the explicit Langfuse command. It connects to the operator's configured project. The local HTTP service accepts requests on loopback.

## OpenTelemetry and independent evaluation

Use a private workspace and the files from the [operator example](operations.md). The observation returned by `trace` records SHA-256 digests of the parsed request, response, release and execution trace, plus retrieval and call counts and a missing-output flag. It omits document and tool content. Hashes can still identify predictable data. Treat the journal and exports as private unless reviewed.

```sh
python3 -m repair_loop run work/operator/request.json > work/operator/actual.json
printf '"07:40"\n' > work/operator/expected.json
python3 -m repair_loop evaluate work/operator/actual.json work/operator/expected.json
```

The baseline returns `{"pass": false}` and status 3. The evaluator compares the supplied JSON values with no tracing dependency. To keep an observation under the grant's environment, use `record work/operator/trace.json work/operator/actual.json work/operator/expected.json`, then `observations`. That record is an operator assertion. It can never be used as a trial checkpoint or deployment ticket.

```sh
python3 -m repair_loop export work/operator/trace.json --format otlp > work/otlp.json
python3 -m repair_loop import work/otlp.json > work/bound.json
python3 -m repair_loop import work/otlp.json --summary
python3 -m repair_loop check work/operator/suite.json work/bound.json
```

The [OTLP/HTTP JSON](https://opentelemetry.io/docs/specs/otlp/) representation uses hexadecimal trace and span IDs and a string attribute called `repair.loop`. One exported span represents one local observation at export time. It has zero duration and must be excluded from latency measurement. For a Python OpenTelemetry span, set that attribute to the canonical JSON representation of `observe(request, configuration)` from `repair_loop.application`. The CLI also reads OTLP JSON envelopes with unrelated spans. Use `--summary` to import a generic trace as hashed identifiers, component groups and error flags. Only one complete bound observation plus a matching replay fixture can enter `check`. Generic traces do not yield fabricated answers or objective labels.

For OTLP/protobuf, install the wheel with the `otlp` extra or run `python -m pip install '.[otlp]'` from the repository in a dedicated virtual environment. Use `export TRACE --format protobuf >work/lookup.pb` and `import work/lookup.pb --binary`. The local service accepts JSON and binary OTLP at `/v1/traces` for a single configured project. The server retains at most 128 minimized summaries in memory. Request and test files remain operator-owned. There is no gRPC, collector fan-out or long-term raw span store.

Use [recorded I/O binding](recorded-inputs.md) if an existing observation includes a complete request and its answer but lacks a Repair Loop binding.

## Langfuse

For offline file interchange, run `export TRACE --format langfuse`. The result is a portable trace with an observation and a binding in `metadata.repair_loop_v1`. Import it with `import FILE`. A v2 observations page with a `data` list also works. Use `--summary` for ordinary observations without a binding.

For a live project, set `LANGFUSE_BASE_URL`, `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY` through the operator's environment. Use a dedicated pair for the intended project. The client accepts HTTPS origins or cleartext loopback for local development. It uses project-key Basic authentication as in the [Python SDK](https://github.com/langfuse/langfuse-python/blob/45e9ccecddb923287b04b00232552bbfbe4d02bd/langfuse/_client/span_processor.py). It does not follow redirects. A self-hosted endpoint must support [OTLP ingestion](https://langfuse.com/integrations/native/opentelemetry) and the [v2 observations API](https://langfuse.com/docs/api-and-data-platform/features/public-api).

- `langfuse pull TRACE_ID --summary` reads observation metadata, including up to ten cursor pages. Omit `--summary` to recover a bound replay observation.
- `langfuse push TRACE_FILE` is an explicit external write. The client reserves a content-addressed intent in the selected journal, posts one binary OTLP span and reads it back. Repeating the same push consults the original intent. The file export is a different representation and is never posted as an ingestion request.
- `langfuse reconcile EFFECT_ID` performs readback only. A missing or mismatched observation keeps the effect uncertain, including a process death before transmission. Inspect the destination before undertaking any manual recovery. A timeout cannot establish non-delivery.

The released tests decode the binary payload with the official OpenTelemetry bindings. They exercise simulated HTTP pages and a lost response, then require matching readback. Local native Langfuse experiments ran with tracing disabled. Neither test establishes connectivity or permissions for a deployed Langfuse instance.

## Codex and other providers

Run `codex SUITE TRACE` as a **Repair Loop subcommand** for a human-readable handoff, or `propose SUITE TRACE` for just the envelope. The included [Codex skill](../integrations/codex/repair-loop/SKILL.md) describes the contract. A different provider can consume the same envelope. No credentials, plugins or executors are installed. The host chooses where advice may be sent.

1. The envelope contains the current asset values, feature names, authorized action list, context digest and binding. It excludes raw requests, answers, feedback and hidden rows.
2. Ask for one JSON object with `binding` copied exactly and `order` set to distinct zero-based indices. For the bundled retrieval grant, the two useful indices are 0 and 5. Use the actual list for other inputs.
3. Feed the reply to `check SUITE TRACE --reply FILE` or via standard input with `--reply -`. A stale binding, extra key, duplicate or out-of-range index is rejected. The reply only ranks permitted changes.
4. Inspect the full local experiment before any release. The provider never receives an approval capability.

The [Python interface](interfaces.md#python-provider) is for trusted local code and receives the visible incident. The optional Qwen3 experiment is a separate, small full-trace study. It has no role in granting a release.

## X Factor

To investigate an unresolved causal question, export a content-minimal note. With an existing trusted X Factor checkout, pass it as context for a native run.

```sh
repair-loop x-factor "$experiment" >work/handoff.md
printf '%s\n' 'Which competing explanation survives the observed controls?' >work/question.md
python3 "$X_FACTOR/research" --native --goal-file work/question.md \
  --context-file work/handoff.md --run work/xf-run
```

This is an optional file exchange. The note refers to a real experiment, lists interventions and returns cohort counts. It grants no access to the suite. Use the [X Factor research controls](https://github.com/nazeeh111/X-Factor/blob/main/CLI.md) to continue. Changes to the source question or evidence require a new local check. A research note cannot be imported as approval.
