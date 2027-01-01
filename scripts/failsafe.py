#!/usr/bin/env python3
"""Generate a Nitpick root's error arm or verify it during compilation."""

import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import textwrap

ROOT = Path(__file__).resolve().parents[1]
COMPILER = ROOT / ".tools/npk/npkc"
START = re.compile(r"^        // failsafe\.py exit ([0-9]+)\n", re.M)
STOP = re.compile(r"^        // until here\n", re.M)
NAME = r"[A-Za-z_][A-Za-z_0-9]*"
ARM = re.compile(r"^        \(([^)\n]+)\) \{", re.M)
IMPORT = re.compile(r'^((?:pub )?use )"([^"\n]+)"', re.M)


def region(text):
    starts = list(START.finditer(text))
    stops = list(STOP.finditer(text))
    if len(starts) != 1 or len(stops) != 1 or starts[0].end() > stops[0].start():
        raise ValueError("expected one pair of failsafe marks")
    start, stop = starts[0], stops[0]
    before = text[:start.start()]
    _, handler, body = before.rpartition("\nfunc:failsafe = int32(Error:e) {")
    _, pick, arms = body.partition("\n    pick (e) {\n")
    after = text[stop.end():]
    if not handler or not pick or "\n    }" in arms or not after.startswith("        (*) {"):
        raise ValueError("put the marks inside failsafe, immediately before the wildcard")
    manual = set()
    for labels in ARM.findall(arms):
        for label in labels.split(", "):
            if not re.fullmatch(rf"(?:{NAME}\.)?{NAME}", label):
                raise ValueError(f"unsupported manual error label {label!r}")
            manual.add(label)
    return start.end(), stop.start(), start[1], manual


def identities(report):
    first, *rows = report.splitlines() or [""]
    if not first.startswith("the identities `failsafe` must name (D-179)") or not rows:
        raise ValueError("missing reachability report or unexpected header")
    names = set()
    for row in rows:
        module, _, errors = row.partition(": ")
        if not re.fullmatch(NAME, module) or not errors.strip():
            raise ValueError(f"unexpected reachability row {row!r}")
        for name in errors.split():
            if not re.fullmatch(NAME, name):
                raise ValueError(f"unexpected error name {name!r}")
            names.add(name if module == "bare" else f"{module}.{name}")
    return names


def render(names, status):
    if not names:
        return ""
    labels = ", ".join(sorted(names))
    lines = textwrap.fill(f"({labels})", width=84, initial_indent="        ",
                          subsequent_indent="         ", break_long_words=False)
    return lines + f" {{ exit {status}i32; }},\n"


def compile_root(path, directory, *, incomplete, building=False):
    report = directory / "report"
    report.unlink(missing_ok=True)
    result = subprocess.run([COMPILER, path, "--extra-picky=no-wildx", "--reach", report,
                             "-o", directory / "program.ll"], cwd=ROOT, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            timeout=None if building else 60)
    if result.returncode:
        # With the arm removed, the only acceptable failure is that some
        # identities are missing. npkc still writes their complete list.
        if (not incomplete or result.returncode != 1 or not result.stdout
                or any(not line.startswith("NITPICK-REACH-002 ") for line in result.stdout.splitlines())):
            raise ValueError(result.stdout.strip() or f"npkc exited {result.returncode}")
    if building and result.stdout:
        print(result.stdout, end="")
    return identities(report.read_text())


def build(path, text, directory, output):
    # Compile the real source once. Publish only IR checked against the
    # report from that same invocation, even in parallel -O0/-O2 builds.
    start, stop, status, manual = region(text)
    names = compile_root(path.relative_to(ROOT), directory, incomplete=False, building=True)
    if text[start:stop] != render(names - manual, status):
        raise ValueError(f"failsafe out of date, run scripts/failsafe.py {path.relative_to(ROOT)}")
    (directory / "program.ll").replace(output)


def generate(path, text, directory):
    start, stop, status, manual = region(text)
    # Compile a copy without stale names. A removed declaration would
    # otherwise fail resolution before the compiler can write the report.
    copy = directory / path.name

    def relocate(match):
        relative = os.path.relpath(path.parent / match[2], directory)
        if not relative.startswith("."):
            relative = "./" + relative
        return f'{match[1]}"{relative}"'

    copy.write_text(IMPORT.sub(relocate, text[:start] + text[stop:]))
    names = compile_root(copy, directory, incomplete=True)
    result = text[:start] + render(names - manual, status) + text[stop:]
    if result != text:
        copy.write_text(IMPORT.sub(relocate, result))
        if compile_root(copy, directory, incomplete=False) != names:
            raise ValueError("the generated arm changed the reachability report")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="report stale arms without writing")
    mode.add_argument("--build", type=Path, metavar="IR", help="compile one root and check its arm")
    parser.add_argument("roots", type=Path, nargs="+")
    args = parser.parse_args()
    if args.build and (len(args.roots) != 1 or args.build.suffix != ".ll"
                       or not args.build.resolve().is_relative_to(ROOT / "build")):
        parser.error("--build requires one root and a .ll destination under build/")
    (ROOT / "build").mkdir(exist_ok=True)
    changes = {}
    for root in args.roots:
        try:
            path = root.resolve()
            path.relative_to(ROOT)
            text = path.read_bytes().decode("utf-8")
            with tempfile.TemporaryDirectory(dir=ROOT / "build") as temp:
                if args.build:
                    build(path, text, Path(temp), args.build)
                    return
                generated = generate(path, text, Path(temp))
            if generated != text:
                changes[root] = generated
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            sys.exit(f"{root}: {error}")
    if args.check and changes:
        sys.exit("\n".join(f"{root}: failsafe out of date" for root in changes))
    for root, generated in changes.items():
        root.write_text(generated)
        print(f"updated {root}")


if __name__ == "__main__":
    main()
