# M17: Security and proofs

A kernel in a language with checks is a promise. This milestone tries to break it, and proves the parts on which it rests.

**Ends with**: a written threat model, protections against the known flaws of processors, a fuzzer that has run for a month, and proofs for the heart of the nucleus.

**Read first**: [Layers](../architecture.md#layers), [verification.md](../verification.md), decision [D26](../decisions.md#d26-the-time-a-processors-flaws-cost-is-paid-only-where-they-exist).

The fuzzers for single parsers began long before, in the milestones where the parsers were written. Here comes the whole.

### M17.1 What we protect against

**After** M14.3

**Files** `docs/security.md`, `SECURITY.md`

**Do** Name the attackers: a program without rights, one in a container, somebody on the network, a hostile device or USB stick, a disk made by an attacker, a guest in a virtual machine. For each: what they must not reach, which part of the kernel stands in between, which tests show it. And what npkos doesn't promise: protection against root, against someone with a soldering iron, against running out of everything.

`SECURITY.md` says how to report a hole in private, what happens then, and how fast. The maintainer decides about the address.

**Done when** each line of the model points to a test or a card.

**Must catch** a part of the interface that no line covers: compare with the list of system calls and device files.

**State** open

### M17.2 The nucleus under attack

**After** M13.3

**Files** `tests/fuzz/nucleus.npk`, `research/`

**Do** Its rule is "whatever safe code does, memory stays intact". So write safe code that does everything: a test kernel that calls the public functions of the nucleus in random order with random arguments, from several threads, and drops, keeps and moves what it gets. `poison`, checks of the frame table, and guard pages find what went wrong.

Then read it: every function with `wild` or `sys`, line by line, by somebody who hasn't written it, with a list of questions (overflow, order of memory, ends of life, what if it is interrupted here?). Another AI model than the one that wrote it is a good reader.

**Done when** 24 hours at both levels find nothing; the review is written down with each finding and its repair; the size of floor and nucleus is in the README, and may only grow with a reason.

**Must catch** each planted fault of M2 and M3, by random calls alone.

**State** open

### M17.3 A kernel that lies elsewhere each time

**After** M5.11, M4.11

**Files** `scripts/build.sh`, `src/floor/x86_64/{boot.asm,relocate.asm}`, `src/nucleus/tables.npk`

**Do** The image, the window, the areas and the frame table get random places at boot. The linker writes a list of all addresses in the image (`--emit-relocs`, or npkld's own way), a script packs it, and the code at the start corrects them. `nokaslr` turns it off for debugging.

No address of the kernel may reach a program: go through `/proc`, `/sys`, `ioctl`s and the log, and replace what is there (`kptr_restrict`).

**Done when** 100 boots give 100 places, all tests pass, and a program that searches everything it can read for addresses in the upper half finds none.

**Must catch** an address in the uninitialized padding of a structure.

**State** open

### M17.4 Meltdown and Spectre

**After** M17.1, M16.2

**Files** `src/nucleus/flaws.npk`, `src/floor/x86_64/entry.asm`, `src/kernel/processor.npk`

**Read** Linux's [documents on processor flaws](https://docs.kernel.org/admin-guide/hw-vuln/index.html); Intel's "Speculative Execution Side Channel Mitigations"; AMD's "Software Techniques for Managing Speculation"

**Do** For each flaw, find out whether this processor has it, do what helps, and say so.

- Meltdown: where the processor has it, programs run with page tables in which the kernel is missing, but for the few pages of the entry. Two root tables per space, switched on each way in and out, with process numbers so that it stays bearable.
- Spectre 1: an index from a program that was checked can be used wrongly before the check is decided. The compiler's bounds checks don't protect against that. Find the places with a script (an `Arg` that becomes an index), and mask it: `index_nospec` in the nucleus.
- Spectre 2: indirect jumps. `dyn` calls and jump tables become `retpoline`s (LLVM can do that) or the processor guards them (enhanced IBRS). A barrier when one process follows another. Branch history (BHI), Retbleed, SRSO, each where it applies.
- Speculative store bypass, and `PR_SET_SPECULATION_CTRL`.

**Done when** the published test programs for each, run on a processor that has the flaw, read nothing; `/sys/devices/system/cpu/vulnerabilities` says what is done; the cost of each is measured.

**Must catch** a machine with the flaw whose report says "Not affected": the table by family and model is tested against Linux's answers.

**State** open

### M17.5 Leftovers in the processor's buffers

**After** M17.4

**Files** `src/nucleus/flaws.npk`, `src/floor/x86_64/entry.asm`

**Do** MDS, TAA, MMIO stale data, register file sampling, gather data sampling, L1TF for virtual machines, VMSCAPE, transient scheduler attacks, indirect target selection: most of them need buffers cleared (`verw`) before a program or a guest runs, some a microcode ([M18.8](18-real-machines.md)). Two threads of one core that don't trust each other: `nosmt`, core scheduling (`PR_SCHED_CORE`).

`mitigations=off` and `auto` as on Linux.

**Done when** the same as in M17.4 for each of them.

**Must catch** a way out to the program that skips the clearing, such as the return from an NMI.

**State** open

### M17.6 A fuzzer for the whole interface

**After** M8.12, M16.2

**Files** `tests/fuzz/syzkaller/`, `src/files/coverage.npk`

**Read** the documents of [syzkaller](https://github.com/google/syzkaller); Linux's `kcov` document

**Do** syzkaller knows the whole interface of Linux and makes programs from random calls that fit together. It needs to know which code each call reached: build a kernel in which each block reports itself (LLVM's `sanitizer-coverage`, if the way through `npkc`'s output allows it; else the last branches from the processor), and `/sys/kernel/debug/kcov`.

It runs on Linux as the host and starts npkos in QEMU, many at once. A panic is a finding. A bug that is found becomes a test of ten lines.

Also compare: the same program on Linux and npkos, where the answers differ without a reason.

**Done when** it has run for a month on a machine with 16 processors, all findings are repaired, and it runs on.

**Must catch** a planted panic behind three calls that depend on each other.

**State** open

### M17.7 Shadow stacks

**After** M17.4, M5.17

**Files** `src/nucleus/shadow_stack.npk`, `src/linux/calls_memory.npk`, `tests/linux/shadow_stack.c`

**Read** Intel SDM volume 1, "Control-Flow Enforcement Technology"; Linux's [document on shadow stacks](https://docs.kernel.org/arch/x86/shstk.html)

**Do** The processor keeps a second stack with only the return addresses and compares. For programs: `map_shadow_stack`, `arch_prctl(ARCH_SHSTK_*)`, signals, `clone`, `ptrace`. For the kernel: its own shadow stack per thread, and marks at the targets of indirect jumps (IBT), if LLVM's output allows it.

**Done when** glibc with shadow stacks turned on runs its tests; overwriting a return address on purpose ends the program with `SEGV_CPERR`.

**Must catch** a signal handler that returns to an address of its choice.

**State** open

### M17.8 Proofs

**After** M4.11, M2.15

**Files** `proofs/`, `scripts/prove.py`

**Read** the language's chapters on contracts, `invariant` and `--prove`; the findings on what the prover can do today

**Do** z3 comes with the compiler's tools. Begin where a proof says the most and costs the least:

1. arithmetic: sizes, page numbers, the conversion of time, ring positions never overflow,
2. the page-table entry: what is packed can be unpacked, no bit is set twice,
3. bitmaps and the buddy allocator: a block is never given out twice, seen as a model over small sizes,
4. the state of a queue: never more waiting than places,
5. the lock levels: no circle is possible.

What the compiler's prover can't say yet is modelled in SMT-LIB directly, next to the code, and a test compares model and code on random inputs, so that they can't drift apart.

The number of proved statements is a file, and CI refuses when it falls.

**Done when** 1 to 5 have at least a first proof, they run in CI in less than two minutes, and each one fails with a planted fault.

**Must catch** a proof that is true because its assumptions contradict each other: for each one also prove that the assumptions can be met.

**State** open

### M17.9 The same source, the same kernel

**After** M8.7

**Files** `scripts/`, `.github/workflows/`, `docs/`

**Read** [reproducible-builds.org](https://reproducible-builds.org/)

**Do** Whoever builds a release gets the same bytes. Two builds in different folders, on different days, on two distributions, and on npkos itself are compared. Everything that comes from outside has a hash. A list of all parts with their versions and licenses (SBOM, in SPDX) is written by a script. Releases are signed, and the workflow's statement of where they come from (GitHub's attestations) goes with them.

**Done when** somebody else rebuilds a release from the instructions alone and gets the same hash.

**Must catch** a path of the builder's home folder in the image.

**State** open

### M17.10 Memory that even the kernel doesn't see

**After** M16.4

**Files** `src/files/secret.npk`, `src/nucleus/tables.npk`, `tests/linux/memfd_secret.c`

**Read** `memfd_secret(2)`

**Do** The frames of such a file leave the window, so that no mistake of the kernel can read them: keys of `ssh-agent` and GnuTLS are safer there. The window is cut into smaller pages where it's needed, and joined again. The kernel's copy functions refuse these pages.

**Done when** the test agrees with Linux; a search through the window doesn't find a secret.

**Must catch** a frame that goes back to the allocator without being entered in the window again.

**State** open

### M17.11 Rules from the administrator

**After** M14.9, M17.1

**Files** `src/kernel/{modules_security,audit}.npk`, `src/linux/netlink/audit.npk`, `src/linux/calls_system.npk`

**Read** `auditctl(8)`; `lsm_get_self_attr(2)`, `lsm_list_modules(2)`; the "lockdown" page `kernel_lockdown(7)`

**Do** Decide with a prototype which one of the large ones is worth having: AppArmor (Debian, Ubuntu, Snap) or SELinux (Fedora, Android). Both read a policy in a format of their own that must be described without looking into Linux's source, which may make this impossible; then write that down and stop.

In any case: the audit log over netlink with rules for system calls and files, as `auditd` and `journald` read it; `lsm_*` calls with true answers; `/sys/kernel/security`; lockdown as the state that npkos is always in.

**Done when** `ausearch` shows a login and a refused access; there is a decision about the rest.

**Must catch** an audit record that an unprivileged program can forge with a line break in a file's name.

**State** open

### M17.12 Eyes from outside

**After** M17.2, M17.6, M17.8

**Files** `docs/security.md`, `research/`

**Do** Ask people who don't work on npkos to attack it, with the threat model as the invitation: the compiler team, researchers with an interest in safe languages, a "capture the flag" contest with a virtual machine. Whatever they find is published with its repair, and the threat model is corrected.

**Done when** at least two groups have tried, and what they found is repaired.

**Must catch** what we were blind to. That can't be planted.

**State** open
