#!/usr/bin/env python3
"""Replay all planted faults, or one by name, in disposable source trees."""

import argparse
from dataclasses import dataclass, replace
import os
from pathlib import Path
import re
from runpy import run_path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib

ROOT = Path(__file__).resolve().parents[1]
LLVM = Path(os.environ.get("LLVM_BIN", "/usr/lib/llvm-20/bin")).resolve()
DIRECTORIES = ("src", "scripts", "tests")


@dataclass(frozen=True)
class Fault:
    name: str
    file: str
    old: str
    new: str
    test: str
    expect: str
    case: str = ""


def patch(text, old, new):
    start = text.find(old)
    if not old or start == -1 or text.find(old, start + 1) != -1:
        raise ValueError("expected exactly one occurrence of the original text")
    return text.replace(old, new, 1)


def boot_case(tree, name):
    with (tree / "tests/boot/cases.toml").open("rb") as file:
        cases = [case for case in tomllib.load(file)["case"] if case["name"] == name]
    if len(cases) != 1:
        raise ValueError(f"expected exactly one boot named {name!r}")
    return cases[0]


def boot_diagnostic(tree, fault):
    case = boot_case(tree, fault.case)
    if "{at:" not in fault.expect:
        return fault
    harness = run_path(str(tree / "scripts/boot-test.py"))
    root = harness["source"](case["kernel"])
    expected = harness["source_lines"](root, fault.expect)
    if "{at:" in expected:
        raise ValueError(f"invalid line marker in {fault.expect!r}")
    return replace(fault, expect=expected)


def load(path):
    with path.open("rb") as file:
        row = tomllib.load(file)
    if any(not isinstance(value, str) for value in row.values()):
        raise ValueError("fault fields must be strings")
    fault = Fault(**row)
    if not re.fullmatch(r"[a-z][a-z0-9-]*", fault.name) or not fault.expect.strip():
        raise ValueError("supply a fault name and a diagnostic")
    relative = Path(fault.file)
    if not relative.parts or relative.parts[0] not in DIRECTORIES or ".." in relative.parts:
        raise ValueError("fault file must be under src, scripts or tests")
    if fault.test == "boot":
        boot_diagnostic(ROOT, fault)
    elif fault.test == "host":
        if (not re.fullmatch(r"[a-z0-9_]+", fault.case)
                or not (ROOT / "tests/host" / (fault.case + ".npk")).is_file()):
            raise ValueError(f"expected one host test named {fault.case!r}")
    elif fault.test == "efi":
        if fault.case not in ("", "initrd", "exit", "entry", "managers", "compare"):
            raise ValueError("unknown EFI boot selection")
    elif fault.test not in ("layout", "registers", "failsafe", "setup") or fault.case:
        raise ValueError("expected boot, host, layout, registers, failsafe, efi or setup")
    patch((ROOT / relative).read_text(), fault.old, fault.new)
    return fault


def faults():
    names = set()
    for path in sorted((ROOT / "tests/faults").glob("*.toml")):
        try:
            fault = load(path)
        except (OSError, TypeError, ValueError) as error:
            raise ValueError(f"{path.name}: {error}") from error
        if fault.name in names:
            raise ValueError(f"duplicate fault name {fault.name}")
        names.add(fault.name)
        yield fault
    if not names:
        raise ValueError("no fault definitions")


def run(tree, *args):
    result = subprocess.run(args, cwd=tree, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=180,
                            env=dict(os.environ, LLVM_BIN=str(LLVM), NPKOS_TOOLS_VERIFIED="1"))
    if result.returncode == 0:
        return None
    if result.returncode != 1 or not result.stdout.strip():
        raise RuntimeError(f"{args[0]} exited {result.returncode}\n{result.stdout}")
    return result.stdout.strip()


def check(tree, fault, level):
    if fault.test == "layout":
        return run(tree, "scripts/layout.py", "--check")
    if fault.test == "failsafe":
        return run(tree, "scripts/test-failsafe.py")
    if fault.test == "host":
        return run(tree, "scripts/host-test.sh", "-" + level, f"tests/host/{fault.case}.npk")
    if fault.test in ("efi", "setup"):
        failure = run(tree, "scripts/build.sh", "--" + fault.test, "-" + level, "src/npkos.npk")
        if failure:
            what = "EFI application" if fault.test == "efi" else "setup image"
            raise RuntimeError(f"could not build the {what} at -{level}\n{failure}")
        if fault.test == "setup":
            return run(tree, "scripts/make-image.py", "-" + level, "--setup", "--boot")
        return run(tree, "scripts/make-image.py", "-" + level,
                   "--boot-" + fault.case if fault.case else "--boot")

    # Use the boot harness's exact case, including its guest timeout and
    # serial comparison. A failed build never counts as a detected fault.
    harness = run_path(str(tree / "scripts/boot-test.py"))
    if fault.test == "boot":
        case = boot_case(tree, fault.case)
        harness["validate"](case)
        kernel = case["kernel"]
    else:
        kernel = "machine"
    source = harness["source"](kernel).relative_to(tree)
    failure = run(tree, "scripts/build.sh", "-" + level, source)
    if failure:
        raise RuntimeError(f"could not build {kernel} at -{level}\n{failure}")
    if fault.test == "registers":
        return run(tree, "scripts/check-registers.py", LLVM / "llvm-objdump", "build/O2/machine.elf")
    return harness["boot"](level, case, False, "max")


def verify(fault, problem, level=""):
    if problem is None:
        raise RuntimeError("test passed with the fault in place")
    if fault.test == "boot":
        # A serial mismatch includes the expected output too. Match a
        # single diagnostic line or the entire report up to that point.
        actual = problem.partition("\ninstead of\n")[0]
        matched = fault.expect == actual or fault.expect in actual.splitlines()
    elif fault.test == "host":
        matched = fault.expect.replace("{level}", level) == problem
    elif fault.test in ("efi", "setup"):
        matched = fault.expect in problem.splitlines()
    else:
        matched = fault.expect in problem
    if not matched:
        raise RuntimeError(f"expected {fault.expect!r}, got\n{problem}")


def replay(fault):
    levels = {"boot": ("O0", "O2"), "host": ("O0", "O2"), "efi": ("O0", "O2"),
              "setup": ("O0", "O2"), "registers": ("O2",)}.get(fault.test, ("",))
    (ROOT / "build").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=ROOT / "build") as tmp:
        tree = Path(tmp)
        for folder in DIRECTORIES:
            shutil.copytree(ROOT / folder, tree / folder, ignore=shutil.ignore_patterns("__pycache__"))
        (tree / ".github/ci").mkdir(parents=True)
        shutil.copy(ROOT / ".github/ci/pins.env", tree / ".github/ci")
        (tree / ".tools").symlink_to(ROOT / ".tools", target_is_directory=True)
        for level in levels:
            problem = check(tree, fault, level)
            if problem is not None:
                raise RuntimeError(f"clean test failed at {level or fault.test}\n{problem}")
        target = tree / fault.file
        target.write_text(patch(target.read_text(), fault.old, fault.new))
        if fault.test == "boot" and "{at:" in fault.expect:
            # The planted edit can move the assertion to a different line.
            fault = boot_diagnostic(tree, fault)
        for level in levels:
            try:
                verify(fault, check(tree, fault, level), level)
            except RuntimeError as error:
                raise RuntimeError(f"{level or fault.test}  {error}") from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", nargs="?")
    parser.add_argument("--check", action="store_true", help="check definitions and edit sites only")
    args = parser.parse_args()
    selected = [f for f in faults() if args.name is None or f.name == args.name]
    if not selected:
        parser.error(f"unknown fault {args.name!r}")
    if args.check:
        print(f"{len(selected)} planted fault definitions checked")
        return
    if any(f.test != "layout" for f in selected):
        subprocess.run(["scripts/toolchain.sh"], cwd=ROOT, check=True)
    failed = 0
    for fault in selected:
        print(f"plant  {fault.name}  {fault.case or fault.test}", flush=True)
        try:
            replay(fault)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            print(f"FAIL  {fault.name}  {error}", file=sys.stderr)
            failed += 1
        else:
            print(f"caught  {fault.name}", flush=True)
    print(f"{len(selected) - failed} of {len(selected)} faults caught")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
