# Operator guide

## Install in a fresh prefix

From the repository root, `./install.sh` places the executable in `.build/bin/`. Use `./install.sh --prefix /path/to/new-directory` for another location. The script copies only the package and local assets. It keeps the absolute path of the selected interpreter. Choose it with `PYTHON=python3.13 ./install.sh`. To upgrade, install to a new prefix, copy a stopped workspace for testing and run the new version on the copy before switching. Existing target files are never overwritten by the installer.

The [release](https://github.com/nazeeh111/Repair-Loop/releases/tag/v0.1.0) includes a wheel in the checkout. In a clean virtual environment use `python -m pip install --no-index --no-deps downloads/v0.1.0/repair_loop-0.1.0-py3-none-any.whl`. The core includes no runtime package dependencies. Within a checkout `python3 -m repair_loop` works directly. Examples below use this last form.

## Follow one repair by hand

The example files are synthetic. The grant permits two edit fields and a local rollback. For a real application, decide those rights before exposing an incident to a proposer. Keep private data outside Git.

```sh
mkdir -p work/operator
python3 -m repair_loop example tool suite >work/operator/suite.json
python3 -m repair_loop example tool grant >work/operator/grant.json
python3 -m repair_loop example tool input >work/operator/request.json
python3 -m repair_loop init --grant work/operator/grant.json
python3 -m repair_loop run work/operator/request.json
python3 -m repair_loop trace work/operator/request.json >work/operator/trace.json
python3 -m repair_loop check work/operator/suite.json work/operator/trace.json >work/operator/check.json
cat work/operator/check.json
```

The unchanged lookup prints `null`. The diagnosis should show a successful `unquote(key)` and a failing change to `retrieval.depth`. Check the actual `diff` and each before/after result. The report identifies its grant, feedback, dataset, objective, controller version, provider, release epoch and asset versions by digest. Keep the suite and trace with the private workspace to reproduce or approve it.

If the evidence and the scope of the local change are acceptable, run the following. Each command consumes the previous receipt.

```sh
experiment=$(python3 -c 'import json; print(json.load(open("work/operator/check.json"))["id"])')
python3 -m repair_loop promote work/operator/suite.json work/operator/trace.json "$experiment" >work/operator/release.json
python3 -m repair_loop run work/operator/request.json
head_id=$(python3 -c 'import json; print(json.load(open("work/operator/release.json"))["hash"])')
python3 -m repair_loop rollback "$head_id"
python3 -m repair_loop run work/operator/request.json
python3 -m repair_loop history
```

The lookup returns `"07:40"` and then `null`. A rollback appends an event. A repeated call with the same head returns the existing receipt. For two consecutive releases, use the head from the first rollback for the second undo. An older experiment cannot be promoted merely because a rollback brought back the same configuration bytes.

## Bring a failing request

The controller uses one indexed dataset per incident. A single request includes the complete bounded snapshot required to replay the application. Here is a valid tool lookup.

```json
{
  "entity": "North Pier",
  "query": "North Pier ferry departure",
  "documents": [{"title": "North Pier ferry", "key": "NP%2F12", "ref": "NP%2F12"}],
  "pages": [{"NP/12": "07:40"}]
}
```

- `query` and `entity` are nonempty strings. Optional `synonyms` supplies an expansion. Optional `backend` selects `lookup` (default), `tickets` (requires SQLite FTS5) or `archive`.
- Supply 1 to 128 documents, each with a title and two possible key fields. Supply 1 to 4 pages containing at most 128 string-to-string entries each. Duplicate record keys are invalid. The archive adapter constructs its own in-memory volumes.
- In `lookup`, the baseline ranks word overlap, takes the first positive document and tries its key in page one. Ties preserve source order. The optional rankers use inverse frequency or Jaccard overlap. In `tickets`, SQLite FTS5 supplies matches and the records live in a separate table. In `archive`, character alignment selects candidate files at a 0.68 threshold. Different backends can assign different semantics to a ranking edit.
- The [replay application](../repair_loop/application.py) defines every authorized value. Use `example tool base` for a complete configuration and `init --config FILE --grant FILE` for a nondefault base. A prompt selects the complete question, the entity, or the question plus synonyms. A skill selects the document key or reference. One typed instruction transforms a key. No arbitrary source file is evaluated.

A suite has `app`, `dataset`, `feedback`, `objective` set to `exact-answer-v1`, and four arrays of `{"input": REQUEST, "expected": STRING_OR_NULL}`. Supply a single `incident`, at least two `fresh` requests, at least two `protected` requests and at least one `later` request. Each group has at most 64 tests. Use distinct questions and snapshots. The incident must fail and the protected examples must already pass. Fresh tests must expose at least one baseline miss. An import alone cannot supply an objective or a test oracle.

Protect the suite, grant, journal and installed code from proposal providers. The owner grants `app`, `environment`, `edit` keys, `budget` in 1–32 changed incident trials, and boolean `promote` and `rollback`. A replay promotion requires rollback permission. Initialize a separate directory for each application and environment. Set `promote` and `rollback` to false for observation-only environments.

## Stops, retries and evidence drift

Rerun the same command to resume completed trial slots. Each slot contains hashes and counts. Raw held answers remain with the owner. The controller runs a control, tests alternatives and locks the candidate ahead of the disjoint checks. It refuses a non-reproducing trace, a candidate without a separating contrast or a failed check. A different candidate needs unused fresh and later requests. A previously proposed input cannot become a fresh request in that journal. Separate journals do not share this protection.

The report's `id` identifies the complete experiment. The release `hash` identifies its event in an ordered, hash-linked history. Changing the grant, objectives, fixture bytes as parsed JSON, program sources, interpreter, knowledge, trace or head invalidates approval. Rerun after an authorized change. If a caller loses a response, inspect `history` first. An identical retry at the resulting head is idempotent. Rollback needs only the local history, head and current rollback grant.

## Use accumulated evidence

Build a prior from completed development experiments with `python3 -m repair_loop learn ID [ID ...] >work/prior.json`. Rejected tests contribute negative evidence. Unverified successes do not become positive examples. Keep development separate from test and production work.

Use `--knowledge work/prior.json` on `init` to install an operator-reviewed copy. For the published weighted ranking, use `--knowledge evidence/development-bank.json`. This file contains the public development features, patches and outcomes, stripped of text. Without a bank, the local provider uses trace rules alone. A prior changes the order of interventions. It never supplies a passing grade or release authority. If a bank goes stale, regenerate it under the current adapter and grader.
