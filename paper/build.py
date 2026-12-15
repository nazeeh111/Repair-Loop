"""Regenerate the tables and compile the arXiv source bundle."""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = ROOT / "evidence" / "analysis"
MAIN = ("repair", "agent", "langfuse", "script", "gepa", "nearest-probe")
ABLATE = ("direct", "cold", "nearest", "nearest-probe", "bank-only", "repair", "no-cache")
LABELS = {
    "repair": "Weighted + probes",
    "agent": "Full-trace agent",
    "langfuse": "Native sweep",
    "script": "Scripted fixes",
    "gepa": "GEPA-style",
    "nearest-probe": "Nearest + probes",
    "direct": "Direct choice",
    "cold": "Probes alone",
    "nearest": "Nearest only",
    "bank-only": "Weighted only",
    "no-cache": "Without reuse",
}
FILES = (
    "main.tex",
    "mainrows.tex",
    "splitrows.tex",
    "ablationrows.tex",
    "costrows.tex",
    "modelresult.tex",
    "limitrows.tex",
    "familyrows.tex",
)


def components():
    with (DATA / "groups.csv").open() as f:
        entries = list(csv.DictReader(f))
    rows = {(int(r["budget"]), r["method"], r["group"]): r for r in entries}

    def line(name, values):
        return " & ".join([LABELS[name], *map(str, values)]) + r" \\" + "\n"

    result = {n: "" for n in FILES}
    result["main.tex"] = (HERE / "main.tex").read_text()
    for m in MAIN:
        r = rows[6, m, "all"]
        result["mainrows.tex"] += line(
            m,
            [
                rows[2, m, "all"]["durable"],
                r["verified"],
                r["durable"],
                r["abstained"],
                r["regressed_incidents"],
                r["trials"],
                f"{float(r['work_per_durable']):.2f}",
            ],
        )
        result["splitrows.tex"] += line(
            m,
            [
                rows[6, m, g]["durable"]
                for g in ("retrieval", "tool", "mixed", "later", "unseen", "transfer")
            ],
        )
        result["costrows.tex"] += line(
            m,
            [
                r["claims"],
                r["unsupported"],
                r["ambiguous_claims"],
                r["review_candidates"],
                f"{float(r['median_ms']):.2f}",
                f"{float(r['p95_ms']):.1f}",
            ],
        )
    for m in ABLATE:
        r = rows[6, m, "all"]
        result["ablationrows.tex"] += line(
            m,
            [
                r["verified"],
                r["durable"],
                r["late_failures"],
                r["work"],
                f"{float(r['work_per_durable']):.2f}",
            ],
        )
    with (DATA / "work-limits.csv").open() as f:
        within = {
            (r["method"], int(r["limit"])): int(r["durable"])
            for r in csv.DictReader(f)
            if r["budget"] == "6" and r["group"] == "all"
        }
    for m in (*MAIN, "bank-only"):
        goals = (48, 51, 54, 57, 60, 63, 66, 69, 72, 74)
        if within[m, goals[-1]] != int(rows[6, m, "all"]["durable"]):
            raise ValueError("Stale work-limit analysis")
        result["limitrows.tex"] += line(m, [within[m, b] for b in goals])
        fields = []
        for family in ("retrieval", "tool"):
            detail = rows[6, m, family]
            fields.extend(
                [detail["durable"], detail["work"], f"{float(detail['work_per_durable']):.2f}"]
            )
        result["familyrows.tex"] += line(m, fields)
    sample = DATA / "model-summary.json"
    result["modelresult.tex"] = (
        r"A fixed subset contains one retrieval and one tool case per original application. "
        r"A local Qwen3-0.6B model~\cite{qwen} sees the full failed trace, fixtures and second public request. "
        r"Its initial preference precedes the same adaptive planner. "
    )
    if sample.exists():
        data = json.loads(sample.read_text())
        q, a, w = [data["totals"][m]["durable"] for m in ("qwen-agent", "agent", "repair")]
        result["modelresult.tex"] += (
            f"First-choice successes numbered {data['first_hit']} of 20. "
            f"The hybrid, unassisted agent and weighted policy retained {q}, {a} and {w} repairs respectively. "
            f"Inference consumed {data['prefill_tokens']:,} prompt and {data['decode_tokens']} generated tokens "
            f"in {data['inference_seconds']:,.1f} seconds beyond the matched trial cap, excluding startup. "
        )
        reverse = DATA / "order.json"
        if reverse.exists():
            recorded = json.loads(reverse.read_text())
            counts = recorded["counts"]
            if counts["reverse_first_hit"] != 0 or recorded["letters"] != {"A": 20}:
                raise ValueError("Revisit the menu-order interpretation for these measurements")
            result["modelresult.tex"] += (
                "After we reversed the menu in a post hoc check, the model chose the first option "
                f"on all 20 cases. The selected letter stayed the same {counts['same_letter']} times, "
                f"but the edit changed {recorded['n'] - counts['same_edit']} times. None of the revised "
                f"choices worked. This check took a further {recorded['elapsed_s']:,.1f} seconds. "
            )
        result["modelresult.tex"] += "\\par\n"
    else:
        result["modelresult.tex"] += "The model record is pending.\\par\n"
    return result


def archive(path, sources):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w", format=tarfile.USTAR_FORMAT) as output:
        for name, text in sources.items():
            info = tarfile.TarInfo(name)
            content = text.encode("utf-8")
            info.size = len(content)
            info.mode = 0o644
            output.addfile(info, io.BytesIO(content))
    path.write_bytes(gzip.compress(stream.getvalue(), mtime=0))


def build(args):
    sources = components()
    if not args.draft and "pending" in sources["modelresult.tex"]:
        raise SystemExit("Generate the model summary before building the final bundle")
    out = args.out.resolve()
    out.mkdir(exist_ok=True, parents=True)
    source = out / "controlled-replay-source.tar.gz"
    archive(source, sources)
    env = os.environ.copy()
    env["SOURCE_DATE_EPOCH"] = "1797292800"
    env["FORCE_SOURCE_DATE"] = "1"
    with tempfile.TemporaryDirectory(prefix="latex-") as td:
        local = Path(td)
        with tarfile.open(source, "r:gz") as tar:
            if tuple(tar.getnames()) != FILES or any(not i.isfile() for i in tar.getmembers()):
                raise SystemExit("Unexpected archive member")
            for n in FILES:
                content = tar.extractfile(n).read()
                if content != sources[n].encode():
                    raise SystemExit("Archive changed")
                (local / n).write_bytes(content)
        if args.engine == "pdflatex":
            cmd = [
                "pdflatex",
                "-interaction=nonstopmode",
                "-halt-on-error",
                "-no-shell-escape",
                "main.tex",
            ]
            passes = 3
        else:
            cmd = [
                "tectonic",
                "--untrusted",
                *(
                    ["-b", str(Path(env["TECTONIC_BUNDLE"]).resolve())]
                    if env.get("TECTONIC_BUNDLE")
                    else []
                ),
                "--keep-logs",
                *(["--only-cached"] if args.cached else []),
                "main.tex",
            ]
            passes = 1
        for _ in range(passes):
            res = subprocess.run(
                cmd,
                cwd=local,
                env=env,
                capture_output=True,
                text=True,
                errors="replace",
                check=False,
            )
            if res.returncode:
                raise SystemExit((res.stdout + res.stderr)[-1800:])
        report = (local / "main.log").read_text(errors="replace")
        for line in report.splitlines():
            if re.search(
                r"Overfull|Missing character|undefined references|multiply defined|Warning: (Citation|Reference|Label\(s\))",
                line,
            ):
                print(line)
                if not args.draft:
                    raise SystemExit("Typesetting failed")
        pdf = (local / "main.pdf").read_bytes()
        if not pdf.startswith(b"%PDF-") or b"/Users/" in pdf:
            raise SystemExit("Invalid or nonportable PDF")
        (out / "controlled-replay.pdf").write_bytes(pdf)
        if args.draft:
            (out / "build.log").write_text(report)
        if args.tables:
            for n in FILES[1:]:
                (HERE / n).write_text(sources[n])
        print("Compiled", len(pdf), "PDF bytes from", len(FILES), "archived source files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "work" / "paper")
    parser.add_argument(
        "--engine",
        choices=("pdflatex", "tectonic"),
        default="pdflatex" if shutil.which("pdflatex") else "tectonic",
    )
    parser.add_argument("--cached", action="store_true")
    parser.add_argument("--draft", action="store_true")
    parser.add_argument(
        "--tables", action="store_true", help="write the generated tables beside main.tex"
    )
    build(parser.parse_args())
