"""Stage only public package files, build an offline wheel and check its contents."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    target = ROOT / "dist"
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="repair-wheel-") as tmp:
        base = Path(tmp)
        for f in ("README.md", "LICENSE", "pyproject.toml"):
            shutil.copyfile(ROOT / f, base / f)
        public = sorted((ROOT / "repair_loop").glob("*.py")) + sorted(
            (ROOT / "repair_loop/static").glob("*")
        )
        for f in public:
            if not f.is_file() or f.suffix not in (".py", ".txt", ".js", ".css", ".html", ".woff2"):
                raise ValueError("Unexpected package file")
            dest = base / f.relative_to(ROOT)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, dest)
        subprocess.run(
            [sys.executable, "-m", "build", "--wheel", "--no-isolation"],
            env=os.environ | {"SOURCE_DATE_EPOCH": "1797292800"},
            cwd=base,
            check=True,
        )
        (wheel,) = (base / "dist").glob("*.whl")
        with zipfile.ZipFile(wheel) as z:
            for f in public:
                if z.read(f.relative_to(ROOT).as_posix()) != f.read_bytes():
                    raise ValueError("Package content mismatch")
            if any(b"/Users/" in z.read(n) for n in z.namelist()):
                raise ValueError("Nonportable path in package")
        out = target / wheel.name
        shutil.copyfile(wheel, out)
        print(hashlib.sha256(out.read_bytes()).hexdigest(), out.name)


if __name__ == "__main__":
    main()
