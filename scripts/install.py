"""Create a project-local installation without pip or a network."""

import argparse
import os
import sys
from pathlib import Path


def main():
    if sys.version_info < (3, 11):  # noqa: UP036
        raise SystemExit("Python 3.11 or newer is required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--prefix", type=Path, default=Path(".build"))
    args = parser.parse_args()
    target = args.prefix.resolve() / "bin" / "repair-loop"
    if target.exists() or target.is_symlink():
        raise SystemExit("Target exists. Choose a fresh --prefix.")
    target.parent.mkdir(parents=True, exist_ok=True)
    src = Path(__file__).resolve().parents[1] / "repair_loop"
    # Worker subprocesses run with -I -S and need actual module files.
    import shutil

    mod = target.parent.parent / "lib" / "repair_loop"
    if mod.exists():
        raise SystemExit("Module directory exists. Choose a fresh --prefix.")
    mod.mkdir(parents=True)
    for path in sorted(src.glob("*.py")):
        shutil.copyfile(path, mod / path.name)
    if (src / "static").is_dir():
        shutil.copytree(src / "static", mod / "static")
    with target.open("x") as f:
        f.write("#!/bin/sh\nset -eu\n")
        f.write('lib=$(CDPATH= cd -- "$(dirname -- "$0")/../lib" && pwd)\n')
        import shlex

        f.write(
            "exec "
            + shlex.quote(sys.executable)
            + " -I -S -B -c "
            + shlex.quote(
                "import sys;sys.path.insert(0,sys.argv.pop(1));from repair_loop.cli import main;sys.exit(main())"
            )
            + ' "$lib" "$@"\n'
        )
    os.chmod(target, 0o755)
    print(target)


if __name__ == "__main__":
    main()
