# Repair Loop

Find out why a retrieval or tool call failed. Change one thing, check the result against fresh requests and protected examples, then inspect the diff and decide whether to release it.

This first version runs a local document lookup application with a paged tool. It needs Python 3.11 or newer on a POSIX system. No hosted service, model download or account is required.

```sh
git clone https://github.com/nazeeh111/Repair-Loop.git
cd Repair-Loop
./install.sh
.build/bin/repair-loop demo
```

Two departure boards show **NO_RECORD** for North Pier. One discarded the second search result. The other sent an escaped record key to the tool. The demo tests the alternatives, locks each change, checks two fresh requests, two protected ones and a later case, promotes locally and reads a new departure of **21:35**. Both runs end with `rolled_back: true`.

Use `demo --out work/rehearsal` to keep the two private SQLite journals. Read the first one with `python3 -m repair_loop --state work/rehearsal/retrieval history`. The release pointer controls local replay only.

## Inspect a change by hand

```sh
mkdir -p work
python3 -m repair_loop example tool grant > work/grant.json
python3 -m repair_loop example tool suite > work/suite.json
python3 -m repair_loop example tool trace > work/trace.json
python3 -m repair_loop init --grant work/grant.json
python3 -m repair_loop check work/suite.json work/trace.json
```

Read the returned `diff`, `diagnosis`, `checks` and `verdict`. If verified, pass the returned `id` to `python3 -m repair_loop promote work/suite.json work/trace.json ID`. Roll back with `python3 -m repair_loop rollback HASH` using the resulting history entry's `hash`.

A failed check leaves the active release alone. Rerunning an interrupted check reuses completed tests for the same inputs and release. The application accepts a finite edit catalog. The owner controls the grant and must protect the local files and grader. Use only authorized data.

[Evaluation plan](research/protocol.md) · [MIT license](LICENSE)
