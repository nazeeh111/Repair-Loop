"""Regenerate the tables and compile the six-file arXiv source bundle."""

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
            f"Of 20 responses, {data['valid_choices']} supplied a parseable edit. "
            f"The first intervention worked in {data['first_hit']} of 20 cases. "
            f"The hybrid, unassisted planner and weighted method respectively retained {q}, {a} and {w} repairs. "
            f"Inference processed {data['prefill_tokens']:,} prompt tokens and generated {data['decode_tokens']} tokens "
            f"in {data['inference_seconds']:,.1f} seconds, excluding startup. "
            "The same trial cap applies, with extra inference cost. "
            "It measures one small model on a subset.\\par\n"
        )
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
