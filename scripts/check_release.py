"""Local archive, link and provenance checks for a release candidate."""

import gzip
import hashlib
import json
import re
import subprocess
import sys
import tarfile
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]


def fail(reason):
    raise SystemExit(reason)


def git(*cmd):
    return subprocess.run(["git", *cmd], cwd=ROOT, check=True, capture_output=True).stdout


def check_text(file, raw):
    for pattern in (
        rb"/Users/[A-Za-z0-9]",
        rb"/private/var/[a-z]",
        rb"https?://(?!user@example\.org\b)[\w.:+-]+@",
        rb"-----BEGIN [A-Z ]*PRIVATE KEY",
        rb"(?i)\b(?:sk-lf-|gh[pousr]_|github_pat_)[a-z0-9_-]{15,}",
    ):
        if re.search(pattern, raw):
            fail("Review private-looking material in " + file)


def check_downloads(files):
    """Verify each tracked distribution against its own immutable version manifest."""
    paths = [ROOT / name for name in files if name.startswith("downloads/")]
    for directory in sorted({p.parent for p in paths}):
        items = sorted(p for p in paths if p.parent == directory)
        manifest = directory / "SHA256SUMS"
        if manifest not in items or len(items) < 2:
            fail("Missing distribution checksums")
        expected = "".join(
            f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
            for p in items
            if p != manifest
        )
        if expected != manifest.read_text():
            fail("Distribution checksum mismatch in " + directory.name)
        print(f"Checked {len(items) - 1} downloads in {directory.name}")


def main():
    files = set(git("ls-files", "--cached", "-z").decode().rstrip("\0").split("\0"))
    for file in sorted(files):
        path = ROOT / file
        if (
            path.is_symlink()
            or not path.is_file()
            or file.startswith(("work/", ".venv", ".stackplus-review/", ".repair-loop/"))
            or any(x.startswith(".env") for x in Path(file).parts)
            or path.suffix in (".key", ".pem", ".sqlite3", ".db", ".pyc", ".log")
        ):
            fail("Unexpected tracked path " + file)
        raw = path.read_bytes()
        if file.endswith(".jsonl.gz"):
            raw = gzip.decompress(raw)
            for line in raw.splitlines():
                json.loads(line)
        if file.endswith(".json"):
            json.loads(raw)
        check_text(file, raw)
        if file.endswith(".md"):
            for ref in re.findall(r"\]\(([^)]+)\)", raw.decode()):
                if "://" in ref or ref.startswith("#"):
                    continue
                local = unquote(ref.split("#")[0])
                target = (path.parent / local).resolve().relative_to(ROOT).as_posix()
                if target not in files:
                    fail("Missing local link " + file + " -> " + ref)
    check_downloads(files)
    paper = ROOT / "output/pdf"
    archive = paper / "controlled-replay-source.tar.gz"
    sys.path.insert(0, str(ROOT))
    from paper.build import components

    generated = components()
    with tarfile.open(archive) as source:
        expected = sorted(p.name for p in (ROOT / "paper").glob("*.tex"))
        if sorted(source.getnames()) != expected or sorted(generated) != expected:
            fail("Unexpected manuscript archive members")
        for name in expected:
            printed = (ROOT / "paper" / name).read_bytes()
            if source.extractfile(name).read() != printed or generated[name].encode() != printed:
                fail("Stale manuscript component " + name)
    refs = "\n".join((ROOT / "paper" / name).read_text() for name in expected)
    if set(re.findall(r"\\cite\{([^}]+)\}", refs)) != set(
        re.findall(r"\\bibitem\{([^}]+)\}", refs)
    ):
        fail("Citation mismatch")
    if not (paper / "controlled-replay.pdf").read_bytes().startswith(b"%PDF-"):
        fail("Invalid paper")
    if git("diff", "--name-only"):
        fail("Stage the intended files before checking them")
    print(
        f"Checked {len(files)} tracked files, all relative Markdown links, data streams and the paper bundle."
    )
    for file in sorted(paper.iterdir()):
        print(hashlib.sha256(file.read_bytes()).hexdigest(), file.name)


if __name__ == "__main__":
    main()
