"""Package public files for a GitHub release. This script never publishes them."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def tracked(directory):
    raw = subprocess.check_output(["git", "ls-files", "-z", "--", directory], cwd=ROOT)
    return sorted(x.decode() for x in raw.split(b"\0") if x)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def bundle(output):
    data = io.BytesIO()
    with tarfile.open(mode="w", fileobj=data, format=tarfile.USTAR_FORMAT) as tar:
        for file in tracked("evidence"):
            content = (ROOT / file).read_bytes()
            info = tarfile.TarInfo(file)
            info.size = len(content)
            info.mode = 0o644
            tar.addfile(info, io.BytesIO(content))
    output.write_bytes(gzip.compress(data.getvalue(), mtime=0))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--report", type=Path, required=True)
    ap.add_argument("--wheel", type=Path, required=True)
    args = ap.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    subprocess.run([sys.executable, "scripts/check_release.py"], check=True, cwd=ROOT)
    version = re.search(
        r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(), re.MULTILINE
    )[1]
    stem = f"repair-loop-{version}"
    wheel = args.wheel
    require(wheel.name == f"repair_loop-{version}-py3-none-any.whl", "wrong wheel version")
    with zipfile.ZipFile(wheel) as source:
        members = set(source.namelist())
        require(
            {n for n in members if n.startswith("repair_loop/")} == set(tracked("repair_loop")),
            "package file set differs",
        )
        for name in tracked("repair_loop"):
            require(source.read(name) == (ROOT / name).read_bytes(), "stale wheel source")
        info = source.read(f"repair_loop-{version}.dist-info/METADATA")
        require((ROOT / "README.md").read_text().strip() in info.decode(), "stale package README")
    subprocess.run(
        ["node", "scripts/check_report.mjs", str(args.report.resolve())], check=True, cwd=ROOT
    )
    report = args.report.read_text()
    snapshot = json.loads(report.split("const snapshot=", 1)[1].split(";\n", 1)[0])
    require(
        [p["app"] for p in snapshot] == ["departures-retrieval", "departures-tool"],
        "only the public demo is distributable",
    )
    sys.path.insert(0, str(ROOT))
    from repair_loop.api import html
    from repair_loop.core import revision
    from research.explorer import render

    for p in snapshot:
        require(
            p["example"] and not p["observations"] and not p["source_observations"], "non-demo data"
        )
        require(p["report"]["context"]["runtime"] == revision(), "report code is stale")
    require(html(snapshot) == report, "report assets are stale")
    shutil.copyfile(args.report, out / (stem + "-review.html"))
    explorer = out / (stem + "-study.html")
    explorer.write_text(render(), encoding="utf8")
    subprocess.run(["node", "scripts/check_study.mjs", str(explorer)], check=True, cwd=ROOT)
    shutil.copyfile(wheel, out / wheel.name)
    for name in ("controlled-replay.pdf", "controlled-replay-source.tar.gz"):
        shutil.copyfile(ROOT / "output/pdf" / name, out / name)
    bundle(out / (stem + "-evidence.tar.gz"))
    sums = "".join(f"{sha(p)}  {p.name}\n" for p in sorted(out.iterdir()))
    (out / "SHA256SUMS").write_text(sums)
    print(sums)


if __name__ == "__main__":
    main()
