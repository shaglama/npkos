#!/usr/bin/env python3
"""Check the stack frames of the kernel and its code in every test image."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib

ROOT = Path(__file__).resolve().parents[1]
LLVM = Path(os.environ.get("LLVM_BIN", "/usr/lib/llvm-20/bin")).resolve()
LIMITS = {"O0": 3072, "O2": 1024}
KERNEL = Path("src/npkos.npk")


def read_sizes(data):
    # A dynamic frame has no size entry. Refuse to give a partial report.
    functions = set()
    for item in data["Symbols"]:
        symbol = item["Symbol"]
        if symbol["Type"]["Name"] == "Function" and symbol["Section"]["Name"] != "Undefined":
            functions.add(symbol["Name"]["Name"])
    sizes = {}
    for row in data["StackSizes"]:
        entry = row["Entry"]
        size = entry["Size"]
        if type(size) is not int or size < 0 or not entry["Functions"]:
            raise ValueError(f"invalid frame {entry}")
        # Several names can share one address, for example memcmp and bcmp.
        for name in entry["Functions"]:
            if name in sizes:
                raise ValueError(f"duplicate frame for {name}")
            sizes[name] = size
    if not functions or functions != sizes.keys():
        raise ValueError(f"frame records disagree with function symbols: {sorted(functions ^ sizes.keys())}")
    return sizes


def measure(tree, root, level):
    path = tree / "build" / level / (root.stem + ".stack.o")
    result = subprocess.run([LLVM / "llvm-readobj", "--elf-output-style=JSON", "--symbols",
                             "--stack-sizes", path], capture_output=True, text=True)
    if result.returncode or result.stderr:
        raise ValueError(f"{path}: {result.stderr.strip() or 'llvm-readobj failed'}")
    try:
        data, = json.loads(result.stdout)
        return {frame_name(root, name): size for name, size in read_sizes(data).items()}
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"{path}: {error}") from error


def frame_name(root, name):
    # Even test entry points can contain inlined kernel code. Each root
    # defines its own main and failsafe, without a module in the symbol.
    if root != KERNEL and name in ("main", "npk_failsafe"):
        return f"{root.stem}::{name}"
    return name


def collect():
    roots = [KERNEL] + sorted(p.relative_to(ROOT) for p in (ROOT / "tests/kernel").glob("*.npk")
                              if p.name != "check.npk")
    if len({root.stem for root in roots}) != len(roots):
        raise ValueError("two kernel roots share an output name")
    frames = {level: {} for level in LIMITS}
    for root in roots:
        for level, largest in frames.items():
            for name, size in measure(ROOT, root, level).items():
                if name not in largest or size > largest[name][0]:
                    largest[name] = (size, root)
    print(f"Checked frame records for {len(roots)} kernels at both levels")
    return frames


def check_limits(frames, exceptions):
    errors = []
    allowed = {}
    for name, rule in exceptions.items():
        if (not isinstance(rule, dict) or not isinstance(rule.get("reason"), str)
                or not rule["reason"].strip() or len(rule) < 2):
            errors.append(f"{name}: supply a limit and a reason")
            continue
        for level, size in rule.items():
            if level == "reason":
                continue
            if level not in LIMITS or type(size) is not int or size <= LIMITS[level]:
                errors.append(f"{name}: invalid exception {level} = {size}")
            elif name not in frames[level] or frames[level][name][0] <= LIMITS[level]:
                errors.append(f"{name}: remove unused {level} exception")
            else:
                allowed[level, name] = size
    for level, group in frames.items():
        for name, (size, root) in group.items():
            limit = allowed.get((level, name), LIMITS[level])
            if size > limit:
                errors.append(f"{root} -{level}: {name} takes {size} bytes, limit {limit}")
    return errors


def main_commit():
    ref = os.environ.get("NPKOS_STACK_BASE")
    for candidate in ([ref] if ref else ["origin/main", "main"]):
        result = subprocess.run(["git", "rev-parse", "--verify", "--quiet", "--end-of-options",
                                 candidate + "^{commit}"], cwd=ROOT, text=True, stdout=subprocess.PIPE)
        if not result.returncode:
            return result.stdout.strip()
    raise ValueError(f"cannot find {ref or 'main'} for frame comparison")


def baseline(commit, images):
    # Compile only the images in the report. Keep the current pinned tools
    # and flags on both sides. No files from the base go into the live build.
    with TemporaryDirectory(dir=ROOT / "build") as tmp:
        tree = Path(tmp)
        archive = subprocess.check_output(["git", "archive", commit, "src", "tests"], cwd=ROOT)
        subprocess.run(["tar", "-xf", "-"], input=archive, cwd=tree, check=True)
        for file in ("scripts/build.sh", "scripts/assemble.sh", "scripts/common.sh",
                     "scripts/failsafe.py", ".github/ci/pins.env"):
            (tree / file).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / file, tree / file)
        (tree / ".tools").symlink_to(ROOT / ".tools", target_is_directory=True)

        def build(image):
            root, level = image
            if not (tree / root).is_file():
                return {}
            subprocess.run(["scripts/build.sh", "--stack-only", "-" + level, root], cwd=tree,
                           env=dict(os.environ, LLVM_BIN=str(LLVM), NPKOS_TOOLS_VERIFIED="1"), check=True)
            return measure(tree, root, level)

        with ThreadPoolExecutor(max_workers=4) as pool:
            return dict(zip(images, pool.map(build, images), strict=True))


def change(size, old):
    return "new" if old is None else f"{size - old:+d}"


def report(frames):
    top = {level: sorted(group.items(), key=lambda item: (-item[1][0], item[0]))[:10]
           for level, group in frames.items()}
    images = sorted({(root, level) for level, rows in top.items() for _, (_, root) in rows})
    commit = main_commit()
    before = baseline(commit, images)
    for level, rows in top.items():
        print(f"-{level} largest kernel frames in bytes, change from main {commit[:10]} in the same image")
        for name, (size, root) in rows:
            previous = before[root, level].get(name)
            print(f"{size:6} {change(size, previous):>6}  {root.stem:20} {name}")


def main():
    if not os.environ.get("NPKOS_TOOLS_VERIFIED"):
        subprocess.run(["scripts/toolchain.sh"], cwd=ROOT, check=True)
    with (ROOT / "tests/stack-sizes.toml").open("rb") as file:
        exceptions = tomllib.load(file)
    frames = collect()
    errors = check_limits(frames, exceptions)
    for error in errors:
        print(error, file=sys.stderr)
    report(frames)
    if errors:
        sys.exit("kernel stack frame checks failed")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
