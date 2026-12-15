"""Optional, checkpointed full-trace preference from a local greedy Qwen3 worker.

Use the public SkillFoundry GGUF worker at 431a250a0852d962624dca1ba36635c0e1d711fa,
built against llama.cpp 1579b02545274244eb159d204218d8dfab37baf0. No network.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
import time
from pathlib import Path

from repair_loop.application import DEFAULT, execute
from repair_loop.core import canonical, digest, read, require
from repair_loop.planner import menu
from research.cases import cases

WEIGHT = "7f4030143c1c477224c5434f8272c662a8b042079a0a584f0a27a1684fe2e1fa"
WORKER = "431a250a0852d962624dca1ba36635c0e1d711fa"
ACTIONS = menu(DEFAULT, DEFAULT)
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"[: len(ACTIONS)]


def sample():
    # Fixed before inference. One case per app and single-fault family, independent of results.
    panel = [case for split in ("later", "unseen") for case in cases(split)]
    for app in sorted({c["app"] for c in panel}):
        for family in ("retrieval", "tool"):
            group = [c for c in panel if c["app"] == app and c["family"] == family]
            yield min(group, key=lambda c: digest(["pair-17", c["id"]]))


def prompt(case):
    options = "\n".join(
        k + " " + next(iter(p)) + "=" + str(next(iter(p.values())))
        for k, p in zip(LETTERS, ACTIONS)
    )
    header = (
        "You repair a document index followed by a paged record tool. Choose one edit. "
        "Use the ranking, document keys, tool pages and expected value. "
        "Prefer edits likely to work on other requests. Answer with one capital letter only.\n"
        "Current: " + canonical(DEFAULT) + "\nEdits:\n" + options
    )
    incident = case["suite"]["incident"][0]
    user = {
        "failure": incident,
        "trace": execute(incident["input"], DEFAULT),
        "additional_example": case["visible"],
    }
    return (
        "<|im_start|>system\n"
        + header
        + "<|im_end|>\n<|im_start|>user\n"
        + canonical(user)
        + "\nWhich edit solves this failure? /no_think<|im_end|>\n<|im_start|>assistant\n"
        "<think>\n\n</think>\n\nThe best edit is ("
    )


def checked(case, row):
    required = {
        "case",
        "prompt_sha256",
        "weights",
        "worker",
        "prompt_tokens",
        "sampled_tokens",
        "completion",
        "choice",
        "elapsed_s",
        "setup_s",
    }
    require(type(row) is dict and row.keys() == required, "missing or malformed preference")
    require(
        type(row["completion"]) is str
        and type(row["prompt_tokens"]) is int
        and 0 < row["prompt_tokens"] < 4096
        and type(row["sampled_tokens"]) is int
        and 0 < row["sampled_tokens"] <= 5
        and all(
            type(row[k]) in (int, float) and 0 < row[k] < 1e6 for k in ("elapsed_s", "setup_s")
        ),
        "invalid inference accounting",
    )
    require(
        row["case"] == case["id"]
        and row["prompt_sha256"] == digest(prompt(case))
        and row["weights"] == WEIGHT
        and row["worker"] == WORKER,
        "stale preference",
    )
    found = re.match("[" + LETTERS + "](?=[^A-Za-z]|$)", row["completion"].strip())
    require(row["choice"] == (found.group() if found else None), "unmatched completion")
    return ACTIONS[LETTERS.index(row["choice"])] if found else None


def infer(worker, weights, out, cap):
    out.mkdir(parents=True, exist_ok=True)
    with weights.open("rb") as file:
        require(hashlib.file_digest(file, "sha256").hexdigest() == WEIGHT, "weight digest mismatch")
    start = time.monotonic()
    args = [str(worker.resolve()), str(weights.resolve()), "4096", "3", "0", "system-cache"]
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env={}) as proc:
        try:
            require(proc.stdout.readline() == b"READY\n", "worker unavailable")
            setup = time.monotonic() - start
            for i, case in enumerate(sample()):
                if i >= cap:
                    break
                file = out / (case["id"] + ".json")
                if file.is_file():
                    checked(case, read(file))
                    continue
                data = prompt(case).encode()
                start = time.monotonic()
                proc.stdin.write(f"{len(data)} 5\n".encode() + data)
                proc.stdin.flush()
                stats = proc.stdout.readline().split()
                require(len(stats) == 3, "worker stopped or context exceeded")
                tokens, generated, size = map(int, stats)
                require(0 <= size < 8192)
                answer = proc.stdout.read(size)
                require(len(answer) == size)
                completion = answer.decode(errors="replace")
                found = re.match("[" + LETTERS + "](?=[^A-Za-z]|$)", completion.strip())
                row = {
                    "case": case["id"],
                    "worker": WORKER,
                    "weights": WEIGHT,
                    "prompt_sha256": digest(prompt(case)),
                    "prompt_tokens": tokens,
                    "sampled_tokens": generated,
                    "completion": completion,
                    "choice": found.group() if found else None,
                    "elapsed_s": round(time.monotonic() - start, 6),
                    "setup_s": round(setup, 6),
                }
                checked(case, row)
                temp = file.with_suffix(".part")
                temp.write_text(canonical(row) + "\n")
                os.replace(temp, file)
                print(i + 1, case["id"], row["choice"], tokens, row["elapsed_s"], flush=True)
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", type=Path, required=True)
    parser.add_argument("--weights", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("work/preferences"))
    parser.add_argument("--cap", type=int, default=20)
    args = parser.parse_args()
    infer(args.worker, args.weights, args.out, args.cap)
