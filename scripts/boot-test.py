#!/usr/bin/env python3
"""Boot the kernels of build/ in QEMU and compare what they do with tests/boot/cases.toml.

    scripts/boot-test.py [-O0|-O2] [WORD ...]

Without a level, both are tested. Words select the cases whose names contain one of them.
"""

import re
import subprocess
import sys
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECONDS = 30
KEYS = {"name", "kernel", "command", "status", "serial"}

# TCG makes the processor the same on every host. A guest that resets itself, as after a
# triple fault, ends QEMU with status 0; the exit device always gives an odd one.
QEMU = """qemu-system-x86_64 -nodefaults -no-user-config -machine q35 -accel tcg -cpu max -m 128M
    -display none -serial stdio -no-reboot -device isa-debug-exit,iobase=0x501,iosize=4""".split()


def source(kernel):
    for folder in ("src", "tests/kernel"):
        path = ROOT / folder / f"{kernel}.npk"
        if path.is_file():
            return path
    sys.exit(f"boot-test: no source for the kernel {kernel}")


def expected(case):
    lines = source(case["kernel"]).read_text().splitlines()

    def number(match):
        mark = f"at: {match[1]}"
        found = [i for i, line in enumerate(lines, 1) if line.endswith(mark)]
        if len(found) != 1:
            sys.exit(f"boot-test: {len(found)} lines of {case['kernel']} end with '{mark}'")
        return str(found[0])

    text = re.sub(r"\{at: (\w+)\}", number, case["serial"].removeprefix("\n"))
    return text.replace("\n", "\r\n").encode()


def shown(serial):
    """Bytes from the serial port for a person to read, with a mark for a bare newline."""
    text = re.sub(rb"(?<!\r)\n", rb"<no carriage return>\n", serial).replace(b"\r\n", b"\n")
    return text.decode(errors="backslashreplace") or "nothing\n"


def boot(level, case):
    """Return None, or what was wrong."""
    image = ROOT / "build" / level / f"{case['kernel']}.elf"
    if not image.is_file():
        return f"{image} is missing"
    command = QEMU + ["-kernel", str(image), "-append", case["command"]]
    try:
        run = subprocess.run(
            command, stdin=subprocess.DEVNULL, capture_output=True, timeout=SECONDS, check=False
        )
    except subprocess.TimeoutExpired as late:
        return f"still running after {SECONDS} seconds; it wrote\n{shown(late.stdout or b'')}"
    problems = []
    if run.returncode == 0:
        problems.append("the machine reset itself")
    elif run.returncode % 2 == 0 or run.returncode < 0:
        problems.append(f"QEMU failed with status {run.returncode}")
    elif run.returncode >> 1 != case["status"]:
        problems.append(f"status {run.returncode >> 1}, not {case['status']}")
    if run.stdout != expected(case):
        problems.append(f"it wrote\n{shown(run.stdout)}instead of\n{shown(expected(case))}")
    if problems and run.stderr:
        problems.append(f"QEMU says\n{run.stderr.decode(errors='backslashreplace')}")
    return "\n".join(problems) or None


def main():
    arguments = sys.argv[1:]
    levels = [a[1:] for a in arguments if a in ("-O0", "-O2")] or ["O0", "O2"]
    words = [a for a in arguments if not a.startswith("-")]
    if len(words) + len([a for a in arguments if a in ("-O0", "-O2")]) != len(arguments):
        sys.exit(__doc__)
    cases = tomllib.loads((ROOT / "tests/boot/cases.toml").read_text())["case"]
    for case in cases:
        if set(case) != KEYS:
            sys.exit(f"boot-test: a case needs exactly {sorted(KEYS)}: {case}")
    jobs = [
        (level, case)
        for level in levels
        for case in cases
        if not words or any(word in case["name"] for word in words)
    ]
    if not jobs:
        sys.exit("boot-test: no case has such a name")
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda job: boot(*job), jobs))
    for (level, case), problem in zip(jobs, results):
        print(f"{'FAIL' if problem else 'ok'}  {level}  {case['name']}")
        if problem:
            print("      " + problem.rstrip().replace("\n", "\n      "))
    failed = sum(problem is not None for problem in results)
    print(f"{len(jobs) - failed} of {len(jobs)} boots passed")
    sys.exit(1 if failed else 0)


main()
