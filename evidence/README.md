# Evidence index

These records contain constructed cases, public examples and local measurements. There are no private user traces. Compressed JSON Lines files hold one object per line. Read them with `gzip -dc` or Python's `gzip.open`. The [reproduction guide](../research/README.md) gives clean run and audit commands.

| File | What to inspect |
| --- | --- |
| [rehearsals.json](rehearsals.json) | Three runs of both incidents through an installed command. Each has a contrast, locked checks, configuration hashes, a new lookup and restoration |
| [sdk/retrieval.json](sdk/retrieval.json) and [sdk/tool.json](sdk/tool.json) | Minimized, replayable Langfuse SDK input/output spans in OTLP JSON. Identifiers are replaced and host fields omitted |
| [review-actions.json](review-actions.json) | Scripted review, release, lost-response recovery and rollback. Counts interface actions on prepared data, without user timing |
| [controller-all.json](controller-all.json) | All 156 six-trial cases through installed isolated workers. Checked interventions, response pairs and the final pointer after either refusal or restoration |
| [controller.json](controller.json) | Installed worker checks for a selected durable case per application and family plus three refusals. The sample checks implementation agreement only |
| [primary/manifest.json](primary/manifest.json) | Source binding, sample size, SDK fingerprint and development work |
| [primary/cases.jsonl.gz](primary/cases.jsonl.gz) | 156 incident records with full inputs, public rows, hidden groups, source and cause labels |
| [primary/bank.jsonl.gz](primary/bank.jsonl.gz) | 952 day-one attempts, successful and failed |
| [development-bank.json](development-bank.json) | A text-free projection of the bank for the operator's optional weighted provider |
| [primary/trials.jsonl.gz](primary/trials.jsonl.gz) | 3,432 trials including unsuccessful candidates and abstentions |
| [analysis/repeat-times.jsonl.gz](analysis/repeat-times.jsonl.gz) | One elapsed time per case, method and cap from the independent repeat |
| [analysis/replication.json](analysis/replication.json) | Counts and timing-independent hashes from the second full run, with both median timings |
| [analysis/summary.json](analysis/summary.json) | Study digest, attainable count, overall outcomes and paired estimates |
| [analysis/groups.csv](analysis/groups.csv) | Outcome and cost by cap, family, partition and application |
| [analysis/work-limits.csv](analysis/work-limits.csv) | Post hoc results at every per-incident work limit from 0 to 74, including exhausted runs and failed work |
| [analysis/paired.csv](analysis/paired.csv) | Within-incident differences and descriptive whole-application bootstrap intervals |
| [analysis/enumeration.jsonl.gz](analysis/enumeration.jsonl.gz) | Independent post-selection enumeration of successful fields and durable edits |
| [model/trials.jsonl.gz](model/trials.jsonl.gz) | Local model's full-trace preferences, usage and follow-up agent actions on 20 cases |
| [analysis/model-summary.json](analysis/model-summary.json) | Matched results on precisely those 20 cases |
| [order/reversed.jsonl.gz](order/reversed.jsonl.gz) | The same 20 requests with the edit menu reversed after observing the original choices |
| [analysis/order.json](analysis/order.json) | First-choice successes, stable letters, stable edits and inference cost in the order check |
| [public-issues.json](public-issues.json) | Real library reports, controls, wrapper checks and reversions, kept out of the synthetic totals |

## Read a trial

Join a trial to a case by `id` and check the entire case against `binding`. The trial's `attempts` list contains each public intervention and its outcome. Item zero is the failed request, item one the second public example. `rank=0` denotes a reused ranking. `calls` counts page lookups. `checks` contains full re-executions on both releases, even when a proposed change failed the first check. When no edit was submitted, `checks` is empty and durability is false.

`pre_followup` requires the incident, all fresh requests and every protected request to pass. `durable` also requires all follow-ups to pass. `unsupported` records a missing local contrast. `contradicted` records a wrong field for a labeled injection. Unknown causes remain unknown. `regressions` counts newly failed protected requests. `human_edits` is zero by design in this automated comparison. `review_candidates` counts proposals that would need review, even when a subsequent check failed.

`elapsed_ns` uses the host monotonic clock. The supplement includes timed model inference and separately records worker startup. The 6-trial arm contains 156 rows each for the full-recomputation and direct-sweep controls. These are additional controls and never extra incidents.
