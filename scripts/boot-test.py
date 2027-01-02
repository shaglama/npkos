#!/usr/bin/env python3
"""Boot the kernels of build/ in QEMU and compare what they do with tests/boot/cases.toml.

    scripts/boot-test.py [-O0|-O2] [--kvm] [--cpu MODEL] [--repeat N] [WORD ...]

Without a level, both are tested. Words select the cases whose names contain one of them.
"""

import argparse
import os
import re
import struct
import subprocess
import sys
import tempfile
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from functools import cache
from itertools import groupby, islice
from pathlib import Path

from frames import BLOCK_KERNELS, verify_frames
from loader import BOOTS, DELTA, fixture as loader_fixture, verify_copy, verify_boot
from q35 import MODULE, memory_report
from tables import verify_tables

ROOT = Path(__file__).resolve().parent.parent
SECONDS = 30
DEFAULT_MEMORY = "128M"
FAULT_SAMPLE = struct.Struct("<QQQ")  # RSP before the fault, saved RFLAGS, CR2
REQUIRED = {"name", "kernel", "command", "status"}
OPTIONAL = {"serial", "checks", "cpus", "sockets", "memory", "machine", "options", "module", "full_sweep",
            "replay_guarded", "optimized_or_kvm", "acpi_table"}

# A guest that resets itself after a triple fault ends QEMU with status 0.
# The exit device always gives an odd one.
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
    if type(case.get("module", False)) is not bool:
        invalid("module must be a boolean")
    if case["kernel"] == "loader_test" and (
            case.get("module") or case.get("memory", DEFAULT_MEMORY) != "128M"):
        invalid("loader_test supplies its own module in a 128M guest")
    if type(case.get("replay_guarded", False)) is not bool:
        invalid("replay_guarded must be a boolean")
    if "optimized_or_kvm" in case and (case["optimized_or_kvm"] is not True
            or (case["kernel"], case["command"]) not in {
                ("wait_test", "guarded channel"), ("sleep_lock_test", "guarded handoff long")}):
        invalid("only the full channel and sleeping lock runs use optimized_or_kvm")
    if type(case.get("full_sweep", False)) is not bool:
        invalid("full_sweep must be a boolean")
    for key in ("name", "kernel", "command", "serial", "machine", "memory"):
        if key in case and not isinstance(case[key], str):
            invalid(f"{key} needs a string")
    if not re.fullmatch(r"[a-zA-Z0-9_]+", case["kernel"]):
        invalid("expected a kernel name")
    if type(case["status"]) is not int or not 0 <= case["status"] <= 127:
        invalid("status must fit in the seven bits of isa-debug-exit")
    if type(case.get("cpus", 1)) is not int or case.get("cpus", 1) < 1:
        invalid("cpus must be a positive integer")
    if "sockets" in case:
        sockets = case["sockets"]
        if type(sockets) is not int or sockets < 1 or case.get("cpus", 1) % sockets:
            invalid("sockets must be a positive divisor of cpus")
    for key in ("checks", "options"):
        items = case.get(key, [])
        if not isinstance(items, list) or not all(isinstance(item, str) for item in items):
            invalid(f"{key} needs a list of strings")
    if "acpi_table" in case:
        if not isinstance(case["acpi_table"], str):
            invalid("acpi_table needs a hex string")
        try:
            table = bytes.fromhex(case["acpi_table"])
        except ValueError:
            invalid("invalid hex in acpi_table")
        if len(table) < 36 or int.from_bytes(table[4:8], "little") != len(table) or sum(table) % 256:
            invalid("bad ACPI table length or checksum")
    if "checks" in case:
        if case["status"] != 0 or not case["checks"]:
            invalid("a list of checks needs names and a successful exit")
        if any(not name.strip() or "\n" in name or "\r" in name for name in case["checks"]):
            invalid("each check needs a name on one line")


def acpi_enabled(case):
    return "acpi=off" not in case.get("machine", "q35").split(",")[1:]


def command(case, image, kvm, cpu):
    options = case.get("options", [])
    if not acpi_enabled(case):
        rom = subprocess.check_output([ROOT / "scripts/acpi-bios.sh"], text=True).strip()
        options = [*options, "-bios", rom]
    topology = str(case.get("cpus", 1))
    if "sockets" in case:
        topology += f",sockets={case['sockets']}"
    return [
        *QEMU,
        "-machine", case.get("machine", "q35"),
        "-accel", "kvm" if kvm else "tcg,thread=multi",
        *([] if "-cpu" in options else ["-cpu", cpu]),
        "-smp", topology,
        "-m", case.get("memory", DEFAULT_MEMORY),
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
def symbols(image, kinds="tT"):
    tool = Path(os.environ.get("LLVM_BIN", "/usr/lib/llvm-20/bin")) / "llvm-nm"
    listing = subprocess.check_output([tool, "--defined-only", image], text=True)
    return {name: address for address, name in re.findall(
        rf"^([0-9a-f]{{16}}) [{kinds}] (\w+)$", listing, re.M
    )}


@cache
def call_sites(image):
    """Offsets of the last byte of each direct call, independent of the kernel table."""
    tool = Path(os.environ.get("LLVM_BIN", "/usr/lib/llvm-20/bin")) / "llvm-objdump"
    listing = subprocess.check_output([tool, "-d", "--no-show-raw-insn", image], text=True)
    calls = {}
    for line in listing.splitlines():
        label = re.match(r"([0-9a-f]+) <(.*)>:", line)
        if label:
            start, caller = int(label[1], 16), label[2]
        call = re.match(r"([0-9a-f]+):\s+callq\s+0x[0-9a-f]+ <(.*)>", line)
        if call:
            offset = int(call[1], 16) + 4 - start  # E8 rel32
            calls.setdefault((caller, call[2]), []).append(offset)
    return calls


def source_lines(root, text):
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

    return re.sub(r"\{at: (?:([\w./-]+\.npk)#)?(\w+)\}", number, text)


def expected(case, image, kvm):
    root = source(case["kernel"])
    if "checks" in case:
        # Match every byte, including order, duplicate names and the final marker.
        return ("".join(f"ok {name}\r\n" for name in case["checks"]) + "fine\r\n").encode()

    def symbol(match):
        address = symbols(image).get(match[1])
        if address is None:
            sys.exit(f"boot-test: no text symbol {match[1]} in {image}")
        return address

    def call(match):
        offsets = call_sites(image).get(match.groups(), [])
        if len(offsets) != 1:
            sys.exit(f"boot-test: expected one call from {match[1]} to {match[2]} in {image}")
        return f"{match[1]}+{offsets[0]:#x}"

    def target(match):
        address = int(symbols(image, "tTrRbB")[match[2]], 16)
        if match[1] == "window":
            address = 0xffff800000000000 + (address - 0xffffffff80000000)
            if case["kernel"] == "loader_test" and case["command"] in BOOTS - {"fixed"}:
                address += DELTA
        return f"{address:016x}"

    text = source_lines(root, case["serial"].removeprefix("\n"))
    text = re.sub(r"\{(linked|window): (\w+)\}", target, text)
    text = re.sub(r"\{call: ([\w.]+) to ([\w.]+)\}", call, text)
    text = re.sub(r"\{symbol: (\w+)\}", symbol, text)
    for tag in ("{memory}", "{totals}", "{memory64}"):
        if tag in text:
            text = text.replace(tag, memory_report(
                image, case.get("memory", DEFAULT_MEMORY), kvm, case.get("module", False),
                tag == "{memory64}", tag != "{totals}",
            ))
    return text.replace("\n", "\r\n").encode()


def with_clock(wanted, serial, kvm):
    """Fill only the rate and time fields. Preserve exact message and CRLF checks."""
    lines = serial.split(b"\r\n")
    rows = wanted.split(b"\r\n")
    if len(lines) != len(rows):
        raise ValueError("wrong number of timed records")
    zero = b"[    0.000000] "
    if not lines[0].startswith(zero + b"TSC "):
        raise ValueError("missing early calibration record")
    report = lines[0][len(zero) + 4:]
    pit = re.fullmatch(rb"8254 ([1-9]\d*)/59659 Hz (?:sampled|invariant) "
                       rb"batches ([1-9]|10) KVM absent or masked", report)
    guest = re.fullmatch(rb"KVM ([1-9]\d{0,19})/([1-9]\d{0,19}) Hz (?:sampled|invariant) "
                         rb"batches 0 KVM verified", report)
    if pit and len(pit[1]) <= 16:
        ticks, remainder = divmod(int(pit[1]), 1193182)
        if remainder or ticks >= 2_000_000_000:
            raise ValueError("invalid PIT median")
    elif not (kvm and guest and max(int(guest[1]), int(guest[2])) < 1 << 64):
        raise ValueError("unexpected calibration source or rate")
    rows[0] = lines[0]
    first = previous = 0
    for i in range(1, len(rows) - 1):
        stamp = re.match(rb"\[([ \d]{5})\.(\d{6})\] ", lines[i])
        if not stamp or not stamp[1].strip().isdigit() or not rows[i].startswith(zero):
            raise ValueError("missing timestamp")
        seconds = int(stamp[1])
        now = seconds * 1_000_000 + int(stamp[2])
        if stamp[1] != b"%5d" % seconds or now < previous or seconds > SECONDS:
            raise ValueError("invalid or decreasing timestamp")
        rows[i] = stamp[0] + rows[i][len(zero):]
        if i == 1:
            first = now
        previous = now
    if previous <= first:
        raise ValueError("no elapsed time between timed boot records")
    return b"\r\n".join(rows)


def from_frame(wanted, sample):
    """Read the fault probe's debug port independently of the serial report."""
    if len(sample) != FAULT_SAMPLE.size:
        raise ValueError("expected exactly one fault sample from the debug port")
    rsp, flags, cr2 = FAULT_SAMPLE.unpack(sample)
    # faults.asm sets only the fixed bit. A fault may also push RF (bit 16).
    if flags not in (0x2, 0x10002):
        raise ValueError(f"unexpected saved RFLAGS {flags:#x}")
    if b"{gp_cr2}" in wanted and cr2 not in (0, 0x0100000000000000):
        raise ValueError(f"unexpected CR2 after a non-canonical access: {cr2:#x}")
    wanted = wanted.replace(b"{fault_rsp}", f"{rsp:016x}".encode())
    wanted = wanted.replace(b"{fault_flags}", f"{flags:016x}".encode())
    return wanted.replace(b"{gp_cr2}", f"{cr2:016x}".encode())


def shown(serial):
    """Bytes from the serial port for a person to read, with a mark for a bare newline."""
    text = re.sub(rb"(?<!\r)\n", rb"<no carriage return>\n", serial).replace(b"\r\n", b"\n")
    return text.decode(errors="backslashreplace") or "nothing\n"


def boot(level, case, kvm, cpu):
    """Return None, or what was wrong."""
    image = ROOT / "build" / level / f"{case['kernel']}.elf"
    if not image.is_file():
        return f"{image} is missing"
    wanted = expected(case, image, kvm)
    args = command(case, image, kvm, cpu)
    faults = case["kernel"] == "faults" or b"{fault_flags}" in wanted
    # The opt-in sweep faults in 6 GiB before the read pass. The join
    # inventory maps and removes 110,000 pages with 60,000 debug traps.
    joins = case["kernel"] == "threads_test" and case.get("module", False)
    # 68,001 hardware deliveries take about 17 seconds at the nominal
    # PIT rate, before emulation and host scheduling delays.
    timer_switches = case["kernel"] == "preempt_test" and "poison" in case["command"].split()
    # The long channel run takes nearly two million context switches.
    channel = case["kernel"] == "wait_test" and "channel" in case["command"].split()
    handoff = case["kernel"] == "sleep_lock_test" and "long" in case["command"].split()
    long_run = case.get("full_sweep") or joins or timer_switches or channel or handoff
    timeout = 180 if long_run else SECONDS
    memory = case.get("memory", DEFAULT_MEMORY)
    tables = case["kernel"] == "tables_test" and memory == "6G"
    loader = case["kernel"] == "loader_test"
    frames = (case["kernel"] in ("frames_test", *BLOCK_KERNELS)
              and case.get("module", False))
    problems = []
    try:
        with ExitStack() as stack:
            if tables or frames or loader:
                # A sparse file keeps the guest's writes available after isa-debug-exit.
                ram = stack.enter_context(tempfile.NamedTemporaryFile(dir=image.parent))
                args[args.index("-machine") + 1] += ",memory-backend=guestmem"
                args.extend(["-object", f"memory-backend-file,id=guestmem,size={memory},"
                             f"share=on,mem-path={ram.name.replace(',', ',,')}"])
            if "acpi_table" in case:
                table = stack.enter_context(tempfile.NamedTemporaryFile(dir=image.parent))
                table.write(bytes.fromhex(case["acpi_table"]))
                table.flush()
                args.extend(["-acpitable", f"file={table.name.replace(',', ',,')}"])
            if loader or case.get("module"):
                module = stack.enter_context(tempfile.NamedTemporaryFile(dir=image.parent))
                if loader:
                    payload, loads, size = loader_fixture(image, case["command"], ram)
                    module.write(payload)
                else:
                    module.write(MODULE)
                module.flush()
                args.extend(["-initrd", module.name])
            if faults:
                port = stack.enter_context(tempfile.NamedTemporaryFile(dir=image.parent))
                args.extend(["-debugcon", f"file:{port.name}"])
            run = subprocess.run(
                args, cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout,
                check=False,
            )
            sample = port.read(FAULT_SAMPLE.size + 1) if faults else None
            if loader and run.returncode in (1, 3, 5):
                try:
                    if case["command"] in BOOTS:
                        verify_boot(image, ram, case["command"], payload, size)
                    else:
                        verify_copy(ram, case["command"], payload, loads, size)
                except ValueError as error:
                    problems.append(f"kernel copy: {error}")
            if tables and run.returncode in (1, 5):
                try:
                    verify_tables(image, ram, case["command"])
                except ValueError as error:
                    problems.append(f"page tables: {error}")
            if frames and run.returncode in (1, 5):
                try:
                    verify_frames(image, ram, memory, case["kernel"], acpi=acpi_enabled(case))
                except ValueError as error:
                    problems.append(f"frame inventory: {error}")
    except subprocess.TimeoutExpired as late:
        output = late.stdout or b""
        last = shown(output).splitlines()[-1] if output else "nothing"
        return f"still running after {timeout} seconds, last serial line: {last}"
    if run.returncode == 0:
        problems.append("the machine reset itself")
    elif run.returncode % 2 == 0 or run.returncode < 0:
        problems.append(f"QEMU failed with status {run.returncode}")
    elif run.returncode >> 1 != case["status"]:
        problems.append(f"status {run.returncode >> 1}, not {case['status']}")
    if sample is not None:
        try:
            wanted = from_frame(wanted, sample)
        except ValueError as problem:
            problems.append(str(problem))
    if wanted.startswith(b"{clock}\r\n"):
        try:
            wanted = with_clock(wanted, run.stdout, kvm)
        except ValueError as problem:
            problems.append(f"clock: {problem}")
    if run.stdout != wanted:
        problems.append(f"it wrote\n{shown(run.stdout)}instead of\n{shown(wanted)}")
    if problems and run.stderr:
        problems.append(f"QEMU says\n{run.stderr.decode(errors='backslashreplace')}")
    return "\n".join(problems) or None


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("-O", choices=("0", "2"), action="append", dest="levels")
    parser.add_argument("--kvm", action="store_true", help="use KVM with the host CPU")
    parser.add_argument("--full-sweep", action="store_true",
                        help="run only the full 6 GiB RAM sweep, one guest at a time")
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
    cases += [
        dict(case, command=("guarded " + case["command"]).rstrip(),
             name="guarded stacks: " + case["name"])
        for case in cases if case.get("replay_guarded")
    ]
    jobs = [
        (f"O{level}", case)
        for level in args.levels or ("0", "2")
        for case in cases
        if case.get("full_sweep", False) == args.full_sweep
        if level == "2" or args.kvm or not case.get("optimized_or_kvm")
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
    workers = 1 if args.full_sweep else min(8, len(os.sched_getaffinity(0)))
    attempts = ((i, job) for i in range(1, args.repeat + 1) for job in jobs)
    # Keep other guests off the host during calibration. A descheduled
    # emulator can miss the PIT edge by more than the 0.1% tolerance.
    def measuring(item):
        _, (_, case) = item
        return case["kernel"] in ("clock_test", "npkos") or (
            case["kernel"] == "apic_test" and "timer" in case["command"].split()
        ) or (
            case["kernel"] == "preempt_test" and "handoff" in case["command"].split()
        )

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for alone, group in groupby(attempts, measuring):
            dispatch = map if alone else pool.map
            # Bound the queue even when repeating one case thousands of times.
            while batch := list(islice(group, 4 * workers)):
                for name, problem in dispatch(run, batch):
                    print(f"{'FAIL' if problem else 'ok'}  {name}")
                    if problem:
                        print("      " + problem.rstrip().replace("\n", "\n      "))
                        failed += 1
    total = len(jobs) * args.repeat
    print(f"{total - failed} of {total} boots passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
