"""Post-hoc sensitivity to the edit menu. No new training, tuning or headline trials."""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import time
from collections import Counter
from pathlib import Path

from repair_loop.application import DEFAULT, execute
from repair_loop.core import canonical, digest, read, require
from research import audit, bench, model


def reverse(case):
    original = model.prompt(case)
    before, separator, rest = original.partition("Edits:\n")
    choices, end, after = rest.partition("<|im_end|>")
    lines = choices.splitlines()
    require(len(lines) == len(model.ACTIONS) and [x[0] for x in lines] == list(model.LETTERS))
    shown = "\n".join(letter + row[1:] for letter, row in zip(model.LETTERS, reversed(lines)))
    return before + separator + shown + end + after


def validate(case, row):
    require(
        row["id"] == case["id"]
        and row["prompt"] == digest(reverse(case))
        and row["weights"] == model.WEIGHT,
        "preference context changed",
    )
    require(
        0 < row["sampled_tokens"] <= 5 and row["prompt_tokens"] > 0 and row["seconds"] > 0,
        "incomplete timing",
    )
    parsed = re.match("[" + model.LETTERS + "](?=[^A-Za-z]|$)", row["completion"].strip())
    return parsed.group() if parsed else None


def infer(worker, weights, out):
    with weights.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == model.WEIGHT)
    binary = hashlib.sha256(worker.read_bytes()).hexdigest()
    schedule = list(model.sample())
    args = [str(worker.resolve()), str(weights.resolve()), "4096", "3", "0", "system-cache"]
    t0 = time.perf_counter()
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env={}) as proc:
        try:
            require(proc.stdout.readline() == b"READY\n")
            setup = round(time.perf_counter() - t0, 6)
            for n, case in enumerate(schedule, 1):
                file = out / "checkpoints" / (case["id"] + ".json")
                if file.exists():
                    row = read(file)
                    validate(case, row)
                    require(binary == row["worker_binary"], "worker changed")
                    continue
                prompt = reverse(case)
                raw = prompt.encode()
                start = time.perf_counter()
                proc.stdin.write(f"{len(raw)} 5\n".encode() + raw)
                proc.stdin.flush()
                tok, gen, length = map(int, proc.stdout.readline().split())
                require(0 <= length <= 8192)
                data = proc.stdout.read(length)
                require(len(data) == length)
                row = {
                    "id": case["id"],
                    "prompt": digest(prompt),
                    "weights": model.WEIGHT,
                    "worker_binary": binary,
                    "completion": data.decode(errors="replace"),
                    "prompt_tokens": tok,
                    "sampled_tokens": gen,
                    "seconds": round(time.perf_counter() - start, 6),
                    "setup_s": setup,
                }
                choice = validate(case, row)
                bench.atomic(file, (canonical(row) + "\n").encode())
                print(n, case["id"], choice, tok, row["seconds"], flush=True)
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
    bench.write_rows(
        out / "reversed.jsonl.gz",
        [read(out / "checkpoints" / (c["id"] + ".json")) for c in schedule],
    )


def summarize(primary, reversed_files):
    rows = list(audit.rows(reversed_files))
    prior = {r["id"]: r["model"] for r in audit.rows(primary / "trials.jsonl.gz")}
    schedule = list(model.sample())
    require(len(schedule) == len(rows) == len(prior) == 20, "incomplete order sample")
    counts = Counter()
    letters = Counter()
    for case, row in zip(schedule, rows, strict=True):
        first = prior[case["id"]]
        original = model.checked(case, first)
        choice = validate(case, row)
        patch = model.ACTIONS[::-1][model.LETTERS.index(choice)] if choice else None
        letters[choice or "invalid"] += 1
        counts["same_letter"] += int(bool(choice and choice == first["choice"]))
        counts["same_edit"] += int(bool(patch and patch == original))
        item = case["suite"]["incident"][0]
        for k, p in (("original_first_hit", original), ("reverse_first_hit", patch)):
            counts[k] += int(
                bool(p and execute(item["input"], DEFAULT | p)["output"] == item["expected"])
            )
        counts["prefill"] += row["prompt_tokens"]
        counts["decode"] += row["sampled_tokens"]
    return {
        "n": 20,
        "counts": dict(counts),
        "letters": dict(letters),
        "elapsed_s": round(sum(r["seconds"] for r in rows), 6),
        "sha256": digest(rows),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", type=Path)
    parser.add_argument("--weights", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--primary", type=Path, default=Path("evidence/model"))
    args = parser.parse_args()
    if args.worker and args.weights:
        infer(args.worker, args.weights, args.out)
    print(canonical(summarize(args.primary, args.out / "reversed.jsonl.gz")))
