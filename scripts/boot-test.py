#!/usr/bin/env python3
"""Boot the kernels of build/ in QEMU and compare what they do with tests/boot/cases.toml.

    scripts/boot-test.py [-O0|-O2] [--kvm] [--cpu MODEL] [--repeat N] [WORD ...]

Without a level, both are tested. Words select the cases whose names contain one of them.
"""

import argparse
import os
import re
import subprocess
import sys
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from itertools import islice
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECONDS = 30
REQUIRED = {"name", "kernel", "command", "status"}
OPTIONAL = {"serial", "checks", "cpus", "memory", "machine", "options"}

# TCG makes the processor the same on every host. A guest that resets itself, as after a
# triple fault, ends QEMU with status 0; the exit device always gives an odd one.
QEMU = """qemu-system-x86_64 -nodefaults -no-user-config
    -display none -serial stdio -no-reboot -device isa-debug-exit,iobase=0x501,iosize=4""".split()


def validate(case):
    def invalid(message):
        sys.exit(f"boot-test: {message} in {case!r}")

    if not isinstance(case, dict):
        invalid("a case must be a table")
    if not REQUIRED <= case.keys() <= REQUIRED | OPTIONAL:
        invalid(f"expected {sorted(REQUIRED)} and only options from {sorted(OPTIONAL)}")
    if ("serial" in case) == ("checks" in case):
        invalid("give exactly one of serial and checks")
    for key in ("name", "kernel", "command", "serial", "machine", "memory"):
        if key in case and not isinstance(case[key], str):
            invalid(f"{key} needs a string")
    if not re.fullmatch(r"[a-zA-Z0-9_]+", case["kernel"]):
        invalid("expected a kernel name")
    if type(case["status"]) is not int or not 0 <= case["status"] <= 127:
        invalid("status must fit in the seven bits of isa-debug-exit")
    if type(case.get("cpus", 1)) is not int or case.get("cpus", 1) < 1:
        invalid("cpus must be a positive integer")
    for key in ("checks", "options"):
        items = case.get(key, [])
        if not isinstance(items, list) or not all(isinstance(item, str) for item in items):
            invalid(f"{key} needs a list of strings")
    if "checks" in case:
        if case["status"] != 0 or not case["checks"]:
            invalid("a list of checks needs names and a successful exit")
        if any(not name.strip() or "\n" in name or "\r" in name for name in case["checks"]):
            invalid("each check needs a name on one line")


def command(case, image, kvm, cpu):
    options = case.get("options", [])
    return [
        *QEMU,
        "-machine", case.get("machine", "q35"),
        "-accel", "kvm" if kvm else "tcg,thread=multi",
        *([] if "-cpu" in options else ["-cpu", cpu]),
        "-smp", str(case.get("cpus", 1)),
        "-m", case.get("memory", "128M"),
        *options,
        "-kernel", str(image), "-append", case["command"],
    ]


def source(kernel):
    for folder in ("src", "tests/kernel"):
        path = ROOT / folder / f"{kernel}.npk"
        if path.is_file():
            return path
    sys.exit(f"boot-test: no source for the kernel {kernel}")


@cache
def symbols(image):
    tool = Path(os.environ.get("LLVM_BIN", "/usr/lib/llvm-20/bin")) / "llvm-nm"
    listing = subprocess.check_output([tool, "--defined-only", image], text=True)
    return {name: address for address, name in re.findall(
        r"^([0-9a-f]{16}) [tT] (\w+)$", listing, re.M
    )}


def expected(case, image):
    root = source(case["kernel"])
    if "checks" in case:
        # Match every byte, including order, duplicate names and the final marker.
        return ("".join(f"ok {name}\r\n" for name in case["checks"]) + "fine\r\n").encode()

    def number(match):
        path = ROOT / match[1] if match[1] else root
        if not path.resolve().is_relative_to(ROOT) or not path.is_file():
            sys.exit(f"boot-test: invalid source for a line number: {path}")
        lines = path.read_text().splitlines()
        mark = f"at: {match[2]}"
        found = [i for i, line in enumerate(lines, 1) if line.endswith(mark)]
        if len(found) != 1:
            sys.exit(f"boot-test: {len(found)} lines of {path} end with '{mark}'")
        return str(found[0])

    def symbol(match):
        address = symbols(image).get(match[1])
        if address is None:
            sys.exit(f"boot-test: no text symbol {match[1]} in {image}")
        return address

    text = re.sub(r"\{at: (?:([\w./-]+\.npk)#)?(\w+)\}", number, case["serial"].removeprefix("\n"))
    text = re.sub(r"\{symbol: (\w+)\}", symbol, text)
    return text.replace("\n", "\r\n").encode()


def matches(case, wanted, output):
    # No regular expressions in the manifest. Every literal byte still has to match.
    if "serial" not in case or b"{" not in wanted:
        return output == wanted
    pattern = re.escape(wanted).replace(rb"\{hex64\}", rb"[0-9a-f]{16}")
    # TCG and KVM can differ in the resume flag pushed for a fault.
    pattern = pattern.replace(rb"\{rf\}", rb"[01]")
    return re.fullmatch(pattern, output) is not None


def shown(serial):
    """Bytes from the serial port for a person to read, with a mark for a bare newline."""
    text = re.sub(rb"(?<!\r)\n", rb"<no carriage return>\n", serial).replace(b"\r\n", b"\n")
    return text.decode(errors="backslashreplace") or "nothing\n"


def boot(level, case, kvm, cpu):
    """Return None, or what was wrong."""
    image = ROOT / "build" / level / f"{case['kernel']}.elf"
    if not image.is_file():
        return f"{image} is missing"
    wanted = expected(case, image)
    try:
        run = subprocess.run(
            command(case, image, kvm, cpu), stdin=subprocess.DEVNULL, capture_output=True,
            timeout=SECONDS, check=False,
        )
    except subprocess.TimeoutExpired as late:
        output = late.stdout or b""
        last = shown(output).splitlines()[-1] if output else "nothing"
        return f"still running after {SECONDS} seconds, last serial line: {last}"
    problems = []
    if run.returncode == 0:
        problems.append("the machine reset itself")
    elif run.returncode % 2 == 0 or run.returncode < 0:
        problems.append(f"QEMU failed with status {run.returncode}")
    elif run.returncode >> 1 != case["status"]:
        problems.append(f"status {run.returncode >> 1}, not {case['status']}")
    if not matches(case, wanted, run.stdout):
        problems.append(f"it wrote\n{shown(run.stdout)}instead of\n{shown(wanted)}")
    if problems and run.stderr:
        problems.append(f"QEMU says\n{run.stderr.decode(errors='backslashreplace')}")
    return "\n".join(problems) or None


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("-O", choices=("0", "2"), action="append", dest="levels")
    parser.add_argument("--kvm", action="store_true", help="use KVM with the host CPU")
    parser.add_argument("--cpu", metavar="MODEL", help="default CPU for cases without -cpu")
    parser.add_argument("--repeat", type=int, default=1, metavar="N", help="run each boot N times")
    parser.add_argument("words", nargs="*", metavar="WORD")
    args = parser.parse_intermixed_args()
    cpu = args.cpu or ("host" if args.kvm else "max")
    if args.repeat < 1:
        parser.error("--repeat needs a positive count")
    cases = tomllib.loads((ROOT / "tests/boot/cases.toml").read_text()).get("case")
    if not isinstance(cases, list) or not cases:
        sys.exit("boot-test: expected [[case]] tables")
    for case in cases:
        validate(case)
    jobs = [
        (f"O{level}", case)
        for level in args.levels or ("0", "2")
        for case in cases
        if not args.words or any(word in case["name"] for word in args.words)
    ]
    if not jobs:
        sys.exit("boot-test: no case has such a name")

    def run(item):
        attempt, (level, case) = item
        start = time.monotonic()
        problem = boot(level, case, args.kvm, cpu)
        seconds = time.monotonic() - start
        repeat = f" [{attempt}/{args.repeat}]" if args.repeat > 1 else ""
        duration = f" ({seconds:.1f}s)" if seconds > 5 else ""
        return f"{level}  {case['name']}{repeat}{duration}", problem

    failed = 0
    workers = min(8, len(os.sched_getaffinity(0)))
    attempts = ((i, job) for i in range(1, args.repeat + 1) for job in jobs)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        # Keep the queue bounded even when repeating one case thousands of times.
        while batch := list(islice(attempts, 4 * workers)):
            for name, problem in pool.map(run, batch):
                print(f"{'FAIL' if problem else 'ok'}  {name}")
                if problem:
                    print("      " + problem.rstrip().replace("\n", "\n      "))
                    failed += 1
    total = len(jobs) * args.repeat
    print(f"{total - failed} of {total} boots passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
