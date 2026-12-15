# Release checks

## Verify the release files

The [versioned directory](https://github.com/nazeeh111/Repair-Loop/tree/v0.1.0/downloads/v0.1.0) holds six files and a SHA-256 manifest. They are included in the Git tag, so a single checkout supports offline verification. On macOS use `(cd downloads/v0.1.0 && shasum -a 256 -c SHA256SUMS)`. On Linux use `(cd downloads/v0.1.0 && sha256sum -c SHA256SUMS)`. Open the two HTML files locally. They require no running server.

## From the source checkout

Run from the repository root with CPython 3.11 or newer and SQLite FTS5.

```sh
mkdir -p work
python3 -m unittest discover -v
python3 scripts/reproduce.py --recorded --output work/verified.json
cmp work/verified.json evidence/rehearsals.json
```

The acceptance script installs into a new temporary prefix, invokes the executable from a different directory and checks both diagnoses, the failed alternatives, independent checks, the active lookup and the readback after rollback. A pass requires all three repetitions and the two additional SDK examples. Machine paths and random journal identifiers are excluded from the stable evidence.

Run `python3 scripts/check_release.py` in a clean Git checkout. The check reads the tracked file list, inspects local links and compressed records, and compares each archived LaTeX member with the checked-in source and the data-derived tables. It also checks correspondence between the bibliography and citations across all fragments. For the paper build see the [compilation notes](../paper/README.md).

## Installed controller versus the study

The in-process study can be checked against the product's separate interpreter workers. Install the wheel in a dedicated Python environment. Run the command below at the repository root with the interpreter of that environment.

```sh
python -I scripts/check_controller.py --work work/controller
cmp work/controller/controller.json evidence/controller.json
```

The default sample selects a durable retrieval and tool case per application using a fixed digest order, then adds a protected regression, two competing rescues and a two-change miss. This outcome-stratified conformance sample checks agreement. It must never be interpreted as an estimate of repair rate. The checker compares interventions, answer digests and call counts. It grants only temporary local pointer changes, reads the result and restores the base. On a refusal it requires an unchanged head. Use `--all` to check every case or `--checkout` to use local sources instead of an installed wheel. The work directory contains resumable private journals.

The [recorded sample](../evidence/controller.json) covers 58 probes and 200 pairs of original and patched responses. All 24 verified changes were read back and rolled back. The three refusals retained the original release.

The [full run](../evidence/controller-all.json) adds every remaining case instead of selecting by outcome. It matched 356 probes and 1,080 pairs of original and patched responses across the six-trial weighted method. The checker activated and rolled back 128 durable repairs. It retained the original pointer for the other 28 cases, including seven with a protected regression.

```sh
python -I scripts/check_controller.py --all --work work/controller-all
cmp work/controller-all/controller.json evidence/controller-all.json
```

After interruption, repeat the command with the same directory and interpreter. The checker compares each saved experiment with the current input, runtime, bank and initial grant. It reads an active change back and restores it if that step was interrupted. It leaves completed rollbacks in place. Select a fresh directory to rerun every worker from scratch. The recorded checks used CPython 3.13.2 on macOS. They establish agreement with the benchmark under that configuration.

## Exchange and replay

Use the [SDK verification command](recorded-inputs.md#exercise-the-real-sdk-offline) for binary traces from the actual SDK. The [WSGI tests](../tests/test_api.py) exercise the controller's request and response path without network access. For a local test with a browser use `repair-loop serve --demo`. For a self-contained review use `repair-loop report --demo --out work/review.html` followed by `node scripts/check_report.mjs work/review.html`. These checks cover the embedded data, assets, arithmetic and presentation functions. They do not validate pixel layout or a network listener.

Use `python3 scripts/check_interactions.py --out work/review-actions.json` and `cmp work/review-actions.json evidence/review-actions.json` to check the complete JavaScript action sequence with real WSGI responses. One successful release reply is discarded. The client must reread the active version, show the rollback action and restore the previous lookup. In this scripted journey the two projects are already checked. The 11 actions include six tab selections, one project selection, two releases and two rollbacks. The six client requests include the initial read and the recovery read. Separate test assertions look up each departure before, during and after the change. This measures a prescribed sequence of controls. It excludes installation, test preparation, deliberation and human timing.

## Verify the study

Run `python3 -m research.verify` to check the published evidence with the standard library. The [reproduction guide](../research/README.md) covers the primary run, both public library reports, the native dataset experiments and the local model supplement with its post hoc check of menu order. The [evidence index](../evidence/README.md) describes the records. To test the offline study explorer against all published counts, follow the [source build and check](../research/README.md#check-the-published-results-first).
