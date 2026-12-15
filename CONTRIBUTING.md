# Contributing

Start with `python3 -m unittest discover -v` and `python3 scripts/reproduce.py`. Use Python 3.11 or newer with SQLite FTS5. For the optional binary transport tests, install the `otlp` extra in a virtual environment. Generate a fresh HTML report and run `node scripts/check_report.mjs PATH` for data and view-logic checks. Follow the [verification guide](docs/verification.md) for the installer, controller and scripted UI sequence.

Changes to a proposal, edit or adapter need an unchanged control, a competing intervention and at least one case where the change must be refused. Show which evidence becomes stale. Storage changes should open an old journal first and retain its history. Keep demo data synthetic and never include credentials, personal paths, raw service logs or unpublished runs.

The [study](research/README.md) binds its inputs and decision code. Preserve old evidence with its original revision. If a change affects study behavior, run a new panel or label it separately. Include failures, inconclusive results and actual resource usage. Do not modify the grading objective to make a failing test pass.

For builds use a virtual environment with `build`, `setuptools>=77` and `wheel`. Run `python scripts/wheel.py`. The source installer is independent of these packages. For a documentation change verify linked commands, examples and [paper compilation](paper/README.md) as applicable.

The implementation is MIT licensed. The bundled IBM Plex Latin subsets remain under their [SIL Open Font License](repair_loop/static/PLEX-LICENSE.txt).
