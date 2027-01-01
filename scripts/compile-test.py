#!/usr/bin/env python3
"""Require the exact compiler diagnostic on the marked line, or a nonempty IR file."""

import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent.parent


def compile_case(path, output, refuse):
    expected = None
    if refuse:
        lines = path.read_text().splitlines()
        code = re.fullmatch(r"// (NITPICK-[A-Z]+-\d{3})", lines[0] if lines else "")
        marked = [i for i, line in enumerate(lines, 1) if line.endswith("// refused")]
        if not code or len(marked) != 1:
            sys.exit(f"{path}: put the diagnostic first and mark one line with // refused")
        expected = f"{code[1]} {path.name}:{marked[0]}:"
        diagnostic = re.escape(expected) + r"\d+: [^\n]+"
        # A hidden member also names its declaration. Require this
        # exact note when the test calls for it, and no other output.
        if len(lines) > 1 and lines[1].startswith("// note "):
            note = f"note {code[1]} {lines[1][8:]}:"
            diagnostic += r"\n" + re.escape(note) + r"\d+:\d+: [^\n]+"

    run = subprocess.run(
        [".tools/npk/npkc", str(path.relative_to(ROOT)), "--extra-picky=no-wildx", "-o", output],
        cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=30,
    )
    if refuse:
        # A different error in an import, a crash or an unrelated second
        # diagnostic cannot serve as evidence that the borrow was rejected.
        if run.returncode != 1 or not re.fullmatch(diagnostic + r"\n?", run.stdout):
            sys.exit(f"{path}: expected only {expected} got exit {run.returncode}\n{run.stdout}")
    elif run.returncode or not output.is_file() or not output.stat().st_size:
        sys.exit(f"{path}: expected successful compilation, got exit {run.returncode}\n{run.stdout}")
    print(f"ok  {path.relative_to(ROOT)}  {expected or 'accepted'}")


def main():
    (ROOT / "build").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=ROOT / "build") as directory:
        for group in ("accept", "refuse"):
            cases = sorted((ROOT / "tests" / group).glob("*.npk"))
            if not cases:
                sys.exit(f"no tests in tests/{group}/")
            for path in cases:
                output = Path(directory) / f"{group}-{path.stem}.ll"
                compile_case(path, output, group == "refuse")


if __name__ == "__main__":
    main()
