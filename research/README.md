# Reproduce the study

The [paper](../output/pdf/controlled-replay.pdf) reports a bounded repair problem. The main comparison has 156 constructed incidents. The two public library reports and a local model supplement are separate. No remote model service, Langfuse account or active deployment was used.

## Check the published results first

From the repository root, use CPython 3.11 or later with SQLite FTS5. Published runs used Python 3.13.2 on ARM64 macOS. The following commands use the standard library. The audit re-executes observed interventions from scratch. The analysis adds enumeration of all one-edit alternatives and paired uncertainty intervals. It can take several minutes.

```sh
python3 -m research.audit evidence/primary
python3 -m research.audit evidence/model
python3 -m research.analysis evidence/primary --model evidence/model --out work/rebuilt
cmp work/rebuilt/groups.csv evidence/analysis/groups.csv
cmp work/rebuilt/paired.csv evidence/analysis/paired.csv
cmp work/rebuilt/summary.json evidence/analysis/summary.json
cmp work/rebuilt/model-summary.json evidence/analysis/model-summary.json
```

The jobs must cover every incident, policy and budget exactly once. The checker rejects changes to bound source files, cases, development observations, intervention responses, locked checks and accounting. It verifies SDK decision equivalence with the matched direct controller. No network, model download or SDK installation is required for this path. Recorded times are observations. Recomputing the underlying workloads can yield different timing.

## Run new trials

Try an offline smoke run with `python3 -m research.bench --arm smoke --out work/smoke`. It exercises a small panel without the Langfuse arm. It has a different manifest from a complete study.

Use a new virtual environment for the full benchmark. The native comparison uses [Langfuse Python 5.3.0](https://github.com/langfuse/langfuse-python/tree/45e9ccecddb923287b04b00232552bbfbe4d02bd) with a local dataset, task and evaluator. The published environment imported that source revision directly, with [OpenTelemetry Python v1.45.3](https://github.com/open-telemetry/opentelemetry-python/tree/0d6a13758d15115f2768f981ee13cd52f1dc12bc). The runner checks the package version or the exact source fingerprint and records a Python source digest. A wheel can have a different source digest. Start a new output directory when an environment changes.

```sh
python3.13 -m venv .venv-study
.venv-study/bin/python -m pip install 'langfuse==5.3.0'
env -i PATH=/usr/bin:/bin .venv-study/bin/python -m research.bench --out work/new-study --limit 50
env -i PATH=/usr/bin:/bin .venv-study/bin/python -m research.bench --out work/new-study
python3 -m research.analysis work/new-study --out work/new-analysis
```

The first invocation deliberately stops after 50 new checkpoints. Repeat the second command after interruption. Each completed trial is written via a flushed temporary file and atomic rename. Keep one writer per output directory. A changed manifest or invalid checkpoint stops reuse. New trials change timing and compressed-file hashes. Compare decisions, outcomes and counts.

### Access and methods

Every policy receives the visible incident with full ranking and lookup attempts, the tool fixture, visible target, public example, base configuration, 17 permitted one-field edits and access to the day-one bank. One changed public request uses one trial. Both caps are applied across all main policies. A method can stop early. A two-row sweep spends two trials per tested proposal. The verifier scores the single locked proposal against the same original request, two fresh requests, three known-good checks and two follow-ups. Abstentions receive zero durability.

| Method ID | Decision rule |
| --- | --- |
| `repair` | Trace rules, weighted positive and negative development examples, contrasting probes and prefix reuse |
| `cold` | The same probes and local rules, with an empty bank |
| `bank-only` and `direct` | First choice without any probe, with or without weighted history |
| `nearest` and `nearest-probe` | Nearest successful examples by feature overlap with a question-similarity term, without or with probes |
| `agent` | Adaptive symbolic agent. Follow the goal back through keys and pages, propose an edit and reprioritize on failure |
| `langfuse` | Native `run_experiment` on both visible items, using the planning agent's initial order and exact-match evaluator |
| `script` | Fixed rule ordering conditioned on visible symptoms |
| `gepa` | Deterministic reflection, mutation priorities and a two-example Pareto frontier, adapted to the legal single-edit domain |
| `direct-sweep` and `no-cache` | At six trials, reproduce the SDK sweep directly or rerun the weighted method with full recomputation |

This measures these decision rules on the same fixture. The SDK supplies execution and evaluation. The sweep's policy makes the repair choice. The reflective adaptation differs from the full [GEPA optimizer](https://arxiv.org/abs/2507.19457). The primary planning agent uses symbolic rules. The small local language-model study below has a separate inference allowance.

### Splits, attribution and cost

Day 1 consists of 56 development incidents in four applications. The test set contains 56 later incidents in those applications, 84 in six new domains and 16 on two held-out application implementations. Days and follow-ups are constructed. The first ten domains share the main engine. The additional applications use a SQLite ticket database and a fuzzy archive reader. [Cases](cases.py) · [Transfer panel](transfer.py) · [Decision rules](strategies.py) · [Protocol](protocol.md)

A supported claim requires a successful test of the proposed edit and a failed alternative on a different field. A separate check compares the field to the injection label when defined. Several controls make no causal claim. The adaptive planner often stops at the first success. Its 144 claims without a negative control at the higher cap include no labeled wrong-field claims. An independent enumeration found 11 incidents with multiple rescuing fields, including one contrasted claim by the weighted method. The local contrast is insufficient to prove uniqueness.

The primary numerator counts all executed requests, rankings and page lookups once each. This is a transparent work model. The CSV also gives separate counts, the cost of failures, alternate rank-heavy and tool-heavy prices, timing, proposed regressions, claims and review volume. Training consumed 4,594 work units. For the main method, adding that preparation to a single test panel increases the cost per durable repair from 61.35 to 97.24. We measure no human review time, inference bill or production impact.

Intervals use 10,000 paired whole-application bootstrap draws with seed 1776. The number of clusters is small. Intervals are omitted below four clusters. Cases from different domains can still share a fault template. Negative differences in `paired.csv` favor the comparator on success. A negative work difference means the weighted method spent less in total.

## Local model supplement

The 20 cases were selected by digest before inference, one retrieval and one tool incident in each original test domain. The [local Qwen3 0.6B Q4_K_M weights](https://ollama.com/library/qwen3:0.6b) supplied an initial five-token greedy preference. The same adaptive full-trace agent handles follow-up attempts. All prompts are reconstructed from public fixtures, and the raw completions, bindings, latency and token counts are in the [model trial records](../evidence/model/trials.jsonl.gz). No weights are distributed.

The GGUF worker uses the unmodified [SkillFoundry C++ protocol](https://github.com/nazeeh111/SkillFoundry/blob/431a250a0852d962624dca1ba36635c0e1d711fa/integrations/gguf.cpp) and [llama.cpp](https://github.com/ggml-org/llama.cpp/tree/1579b02545274244eb159d204218d8dfab37baf0). To rebuild it, use a machine with Git, CMake and a C++17 compiler. Review the pinned build script, then run from the repository root.

```sh
mkdir -p work
git clone https://github.com/nazeeh111/SkillFoundry.git work/worker
git -C work/worker checkout --detach 431a250a0852d962624dca1ba36635c0e1d711fa
(cd work/worker && sh integrations/build-gguf.sh)
python3 -m research.model --worker work/worker/work/bin/sf-gguf --weights "$WEIGHTS" --out work/preferences
python3 -m research.bench --arm model --out work/new-model --preferences work/preferences
python3 -m research.analysis evidence/primary --model work/new-model --out work/rebuilt-model
```

`WEIGHTS` must point to a provisioned local GGUF file whose SHA-256 equals `7f4030143c1c477224c5434f8272c662a8b042079a0a584f0a27a1684fe2e1fa`. The worker runs with a 4,096-token context, three CPU threads, no GPU offload and system prompt prefix reuse. Each prompt is checkpointed independently. A missing preference or incorrect binding is an error. An unparseable completion is recorded and the planner uses its default order. Numerical and timing differences are possible across builds.

The original model selected A 17 times and B three times, with one immediate success. Its hybrid retained 17 durable repairs. The unassisted agent and the weighted method retained 18 each on the identical cases. Prefill and generation totaled 10,976 and 100 tokens respectively. The measured inference time alone was 6,837.25 seconds. [Build provenance](../evidence/model/provenance.json)

## Public issue reproductions

We separately reproduced [a rank_bm25 case-folding report](https://github.com/dorianbrown/rank_bm25/issues/50) and [CPython's relative URL join behavior](https://github.com/python/cpython/issues/84774). Both are reported library behaviors with application-specific acceptance contracts. No claim is made that these represent production AI incidents. No network is used by either test.

```sh
mkdir -p work
.venv-study/bin/python -m pip install 'numpy==2.5.5'
git clone https://github.com/dorianbrown/rank_bm25.git work/ranker
git -C work/ranker checkout --detach 47aa3ddf8dc1ebeb7ef4e65f2b4536af44594099
PYTHONPATH=work/ranker .venv-study/bin/python -m research.issues --out work/issue-replay.json
```

The runner checks the module hash. On the published CPython 3.13.2 build, both baseline behaviors reproduced, the negative controls failed, and the selected wrappers passed the fresh, protected and follow-up sets. Returning to each original implementation brought back the reported behavior. If an upstream version changes the baseline, investigate that first. The [individual records](../evidence/public-issues.json) include all scores, paths and answers.
