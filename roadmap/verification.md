# How npkos is tested

A kernel's mistakes show up late, far from their cause, and often only on one machine in a hundred. So a card isn't finished when the code works. It is finished when a test would notice that it stopped working.

## The rule of the planted fault

Each card names a fault to plant, under **Must catch**. Put the fault into the code, run the test, and see it fail before requesting review. A test that has never failed proves nothing. The [nightly job](../.github/workflows/nightly.yml) replays the [saved faults](../tests/faults/) on `main`.

For example, `scripts/plant.py lost-trail` tests interrupt return at both compiler levels. It first builds and boots the unchanged kernel in a temporary copy. It then removes the instruction that restores the interrupted error sites, rebuilds and expects the guest to report `FAIL interrupted error trail` both times. The runner leaves the original sources and images alone.

To add a fault, copy [its definition](../tests/faults/m1.4-lost-trail.toml) to a file named with the card and a short name. Give `name` a unique command-line spelling. The text in `old` must occur exactly once in `file`. Include enough neighboring text to identify the operation. Use `new = ""` for a deletion. Pick a test and an `expect` string that identifies this particular failure.

| `test` | What runs |
| :--- | :--- |
| `boot` | One exact `case` from [the boot tests](../tests/boot/cases.toml) on the emulated `max` CPU at both levels. Match one diagnostic line or the entire failure up to the expected output. A [source marker](../tests/faults/m3.40-pending-turn.toml) such as `{at: src/nucleus/preempt_probe.npk#pending_turn}` follows the line after the edit. |
| `host` | One program in [tests/host](../tests/host/) at both levels. Set `case` to its name without `.npk`. Match the entire failure message, as in [efi-stride](../tests/faults/m12.22-efi-stride.toml). Use `{level}` for the exact `O0` or `O2` in a [status diagnostic](../tests/faults/m12.23-boot-count.toml). |
| `efi` | The EFI application at both levels. The build must succeed before the [OVMF tests](../scripts/efi.py) run. Match a complete diagnostic line. Leave `case` empty for all firmware boots, use `initrd` for the LoadFile2 ownership tests or `exit` for the [exit probes](../scripts/efi_exit.py). |
| `registers` | The optimized `machine` image and the [load counter](../scripts/check-registers.py) |
| `layout` | [Generated layout comparison](../scripts/layout.py) |
| `failsafe` | [Error arm generation](../scripts/test-failsafe.py) with the pinned compiler |

Run `scripts/plant.py --check` to check the sites and `scripts/plant.py NAME` to exercise the fault. A clean failure, a failed kernel build, an unexpected diagnostic and a test that still passes all fail the run. The [runner tests](../scripts/test-plant.py) include a comment change that must survive the layout check.

## Kinds of tests

| Kind | Folder | Runs | What it is |
| :--- | :--- | :--- | :--- |
| Rules | `scripts/` | always | `check-repo.py`, `roadmap.py`, sizes of stack frames, tables compared with the headers of the system |
| Ownership | `tests/accept/`, `tests/refuse/`, `tests/rules/` | always | Compile legal examples and require one specific diagnostic on the marked line of each illegal one. Test the repository's extra rules separately on source text |
| Host tests | `tests/host/` | always | Parsers and pure logic from `src/formats/` and others, compiled as a Linux program. Thousands of cases in a second |
| Kernel tests | `tests/kernel/` | always | Small kernels that test one part from the inside, and kernels that must stop in the right way |
| Program tests | `tests/linux/` | always | One program, run on Linux and on npkos. Both outputs must be the same |
| Suites | `tests/suites/` | nightly | Other people's tests at pinned versions: LTP, gVisor's, libc-test, packetdrill, test suites of the programs themselves |
| Crash tests | `tests/crash/` | nightly | A disk is cut off after each write, then checked and read |
| Fuzzing | `tests/fuzz/` | nightly, some minutes each; syzkaller all the time on a machine of its own, from [M11.23](steps/11-network.md) on | Random and broken input for parsers, system calls and devices |
| Proofs | `proofs/` | always, once they are fast enough | What z3 proves about the nucleus. The number may only grow |
| Speed | `tests/speed/` | by hand | Measurements against Linux on the same machine, recorded in `research/` |
| Machines | `tests/machines/` | by hand | What works on which real computer |

Every kernel is built at `-O0` and `-O2`, and again with NASM and LLD, whose image must be the same to the byte. A pull request should be checked in less than ten minutes. If it takes longer, split the slowest part into jobs that run side by side, or move it to the night. Don't make it test less.

## Rules

- **Test the behaviour, not the code.** A test names what a user of the function can see.
- **Both answers.** Whatever can refuse has a test in which it does.
- **The edges**: nothing, one, the last, one too many, the largest number, a wrong order, twice.
- **No test may fail now and then.** Such a test has found a race, in the kernel or in itself. Find out which. Don't run it again until it is green.
- **Tests with several processors** run with 1, 2 and 4 of them, and with QEMU's `-accel tcg,thread=multi`. The machine that runs CI may have only two real ones.
- **Time limits are generous**, ten times what is normal, because runners are slow. A test never measures time on a runner.
- **Suites have a list of expected failures**, with a reason and a card for each. A test on the list that passes is an error, too, until it is taken off the list. So the list can only get shorter.
- **Each bug that is fixed gets a test** that fails without the fix.

## A test on Linux and npkos

1. The program is in Nitpick or C, static, and prints what it sees: results, error numbers, structures field by field.
2. What is different on every run, such as times and process numbers, is printed as a relation: "later than the first", "the same as `getpid`".
3. `scripts/linux-test.py` runs it on the host, boots npkos with it, and compares the outputs line by line.
4. If they differ on purpose, the test says why, next to the line.

The host is whatever Linux the developer or CI has. If two versions of Linux differ, npkos does what the newer one does.

## When something is wrong

- `scripts/run.sh` shows the serial port. A panic prints the error, the lines it came through and the registers.
- Two kernels that differ only in their optimization behave differently: look for a value that the hardware or another processor changes, and that the code reads without a door operation or an atomic.
- `qemu-system-x86_64 … -d int,cpu_reset -D log` with `-accel tcg` lists each interrupt and what the processor looked like when it reset.
- To follow a timer run under TCG, put `pic_ioport_write`, `pit_ioport_write` and `pic_interrupt` on separate lines in `build/events` and add `-trace events=build/events,file=build/timer.log` to QEMU. After the firmware’s writes, look for the vector bases 32 and 40, the divisor bytes `0x2a` and `0x01`, and an acknowledgement for every IRQ0. The spurious line 15 probe also sends `0x62` to the primary.
- `-s -S` makes QEMU wait for a debugger on port 1234. `gdb build/O0/NAME.elf -ex 'target remote :1234'` shows assembly and names of functions.
- `trace` on the kernel's command line lists each system call ([M5.14](steps/05-first-programs.md)). The same program under `strace` on Linux shows where the two part ways.
- `-icount shift=auto,rr=record,rrfile=FILE` records a run in QEMU, and `rr=replay` repeats it exactly, for faults that show up once in a hundred runs.
