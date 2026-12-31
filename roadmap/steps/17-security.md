# M17: Security and proofs

A kernel in a language with checks is a promise. This milestone tries to break it, and proves the parts on which it rests.

**Ends with**: a written threat model, protections against the known flaws of processors, a fuzzer that has run for a month, and proofs for the heart of the nucleus.

**Read first**: [Layers](../architecture.md#layers), [verification.md](../verification.md), decision [D26](../decisions.md#d26-the-time-a-processors-flaws-cost-is-paid-only-where-they-exist).

The fuzzers for single parsers began long before, in the milestones where the parsers were written, and one for the whole interface runs since [M11.23](11-network.md).

Some cards don't wait for the rest. [M17.2](#m172-the-nucleus-under-attack) comes as soon as drivers get memory and interrupts from the nucleus. And [M17.14](#m1714-programs-from-strangers) says when people may run programs on npkos that they don't trust, in containers or in a browser. Until then the documents tell them not to.

### M17.1 What we protect against

**After** M14.3

**Files** `docs/security.md`, `SECURITY.md`

**Do** Name the attackers: a program without rights, one in a container, somebody on the network, a hostile device or USB stick, a disk made by an attacker, a guest in a virtual machine. For each: what they must not reach, which part of the kernel stands in between, which tests show it. And what npkos doesn't promise: protection against root, against someone with a soldering iron, against running out of everything.

`SECURITY.md` says how to report a hole in private, what happens then, and how fast. The maintainer decides about the address.

**Done when** each line of the model points to a test or a card.

**Must catch** a part of the interface that no line covers: compare with the list of system calls and device files.

**State** open

### M17.2 The nucleus under attack

**After** M4.10, M9.4

**Files** `tests/fuzz/nucleus.npk`, `scripts/check-repo.py`, `research/`

**Do** Its rule is "whatever safe code does, memory stays intact". So write safe code that does everything: a test kernel that calls the public functions of the nucleus in random order with random arguments, from several threads, and drops, keeps and moves what it gets. `poison`, checks of the frame table, and guard pages find what went wrong. `check-repo.py` compares the test with the list of public functions, so whoever adds one later, for the IOMMU or for virtual machines, adds it to the test as well.

Then read it: every function with `wild` or `sys`, line by line, by somebody who hasn't written it, with a list of questions (overflow, order of memory, ends of life, what if it is interrupted here?). Another AI model than the one that wrote it is a good reader.

**Done when** 24 hours at both levels find nothing; the review is written down with each finding and its repair; the size of floor and nucleus is in the README, and may only grow with a reason.

**Must catch** each planted fault of M2 and M3, by random calls alone.

**State** open

### M17.3 A kernel that lies elsewhere each time

**After** M4.10, M5.11

**Files** `scripts/build.sh`, `src/floor/x86_64/{boot.asm,relocate.asm}`, `src/nucleus/tables.npk`

**Do** The image, the window, the areas and the frame table get random places at boot. The linker writes a list of all addresses in the image (`--emit-relocs`, or npkld's own way), a script packs it, and the code at the start corrects them. `nokaslr` turns it off for debugging.

No address of the kernel may reach a program: go through `/proc`, `/sys`, `ioctl`s and the log, and replace what is there (`kptr_restrict`).

**Done when** 100 boots give 100 places, all tests pass, and a program that searches everything it can read for addresses in the upper half finds none.

**Must catch** an address in the uninitialized padding of a structure.

**State** open

### M17.4 Meltdown, and a list of all flaws

**After** M10.14, M16.2, M17.1

**Files** `src/nucleus/{flaws,tables}.npk`, `src/floor/x86_64/entry.asm`, `src/kernel/processor.npk`

**Read** Linux's [documents on processor flaws](https://docs.kernel.org/admin-guide/hw-vuln/index.html) and on [page-table isolation](https://docs.kernel.org/arch/x86/pti.html)

**Do** For each flaw, find out whether this processor has it, do what helps, and say so. This card makes the frame for that, and deals with the two flaws that are about page tables.

- **The list.** For each flaw: which processors (family, model, stepping, and the bits in `IA32_ARCH_CAPABILITIES` with which newer ones say what they don't have), which microcode is needed, what npkos does and at which transitions, what two threads on one core mean for it, and the words of Linux's file. Each file that Linux has in `/sys/devices/system/cpu/vulnerabilities` exists here, too: 19 of them in Linux 7.0. What isn't done yet says "Vulnerable": [M17.15](#m1715-spectre) has the flaws about guessed jumps, [M17.6](#m176-leftovers-in-the-processors-buffers) those about buffers, and [M13.16](13-linux-drivers.md) the parts about guests, if virtual machines are allowed.
- **Meltdown.** Where the processor has it, programs run with a second root table, in which the kernel is missing but for what the way in needs: the code of the entries, the descriptor tables, the task state, and for each processor the stacks of the worst traps ([M1.2](01-machine.md)) and a page with both roots and a small stack for all others. The entries of [M5.4](05-first-programs.md) use the processor's block and the thread's stack at once, and neither is there any more. So each entry, for calls, interrupts and faults, begins on the small stack, changes the root, and only then goes on as before. On the way out it's the same backwards. An NMI can hit in between: it notes which root it found, and puts that one back.
- **Two numbers for each space** (PCID), so that changing the root doesn't throw away everything that the processor remembers. What is taken out of the tables is flushed for both. A processor without PCID forgets everything each time, which is slow, and right.
- **L1TF.** A processor may guess with the address in an entry that isn't present. So such an entry never holds the address of real memory. [M10.14](10-storage.md) writes the place in the swap area inverted. Make sure that it's true for every kind of entry, also those that have lost all rights (`PROT_NONE`).

**Done when** the published test programs for both, run on a processor that has the flaw, read nothing; the files in `/sys` say what is done; the cost is measured.

**Must catch** a machine with the flaw whose report says "Not affected": the table is tested against Linux's answers; an interrupt in the first instruction of an entry, before the root was changed.

**State** open

### M17.5 Microcode

**After** M7.9, M12.1

**Files** `src/formats/microcode.npk`, `src/nucleus/microcode.npk`

**Read** Intel SDM volume 3A, "Microcode Update Facilities"; AMD's description in its processor manuals

**Do** Load the update that fits the processor as early as possible, from the first archive of the initramfs (`kernel/x86/microcode/`), on every processor, before features and flaws are looked at. Check signature, version, checksum and family. `/proc/cpuinfo` shows the version. Never while running, but again for each processor that was without power: after sleep, and after it was switched off.

**Done when** two real machines show the new version; a file for another processor is left alone.

**Must catch** an update on only one of the processors; a processor that comes back after sleep with the old version.

**State** open

### M17.6 Leftovers in the processor's buffers

**After** M17.4, M17.5

**Files** `src/nucleus/flaws.npk`, `src/floor/x86_64/entry.asm`

**Read** Linux's documents on [MDS](https://docs.kernel.org/admin-guide/hw-vuln/mds.html), [GDS](https://docs.kernel.org/admin-guide/hw-vuln/gather_data_sampling.html), [SRBDS](https://docs.kernel.org/admin-guide/hw-vuln/special-register-buffer-data-sampling.html) and [old microcode](https://docs.kernel.org/admin-guide/hw-vuln/old_microcode.html)

**Do** These lines of the list of [M17.4](#m174-meltdown-and-a-list-of-all-flaws):

| Flaw | What helps | When |
| :--- | :--- | :--- |
| MDS, TAA, MMIO stale data, register file sampling (RFDS), transient scheduler attacks (TSA) | `verw`, which clears the buffers if the microcode has taught it to | before each return to a program and each entry into a guest; for some, also before a processor goes idle |
| Special register buffers (SRBDS), gather data sampling (GDS) | the microcode alone. The kernel looks whether it's there | at the start |
| `old_microcode` | nothing. It says whether the version is older than the one in a list that comes with npkos | at the start; a later update doesn't change it |

Two threads of one core that don't trust each other: `nosmt`, core scheduling (`PR_SCHED_CORE`). `mitigations=off` and `auto` as on Linux.

Whoever adds a new way into a program or a guest later looks at this table again: deeper idling ([M18.5](18-real-machines.md)), guests ([M13.16](13-linux-drivers.md)), processors that come back ([M18.4](18-real-machines.md)).

**Done when** the published test programs read nothing on a processor that has the flaw and the microcode, and the file in `/sys` says so if it doesn't have the microcode; what all protections cost together is written down, next to Linux on the same machine.

**Must catch** a way out to the program that skips the clearing, such as the return from an NMI.

**State** open

### M17.7 The fuzzer sees where it goes

**After** M7.24, M11.23, M13.10

**Files** `tests/fuzz/syzkaller/`, `src/files/coverage.npk`, `scripts/build.sh`

**Read** the documents of [syzkaller](https://github.com/google/syzkaller) on coverage; Linux's [document on `kcov`](https://docs.kernel.org/dev-tools/kcov.html)

**Do** The fuzzer of [M11.23](11-network.md) picks its programs blindly. If it knows which code each call has reached, it keeps the programs that found something new and changes those. So build a kernel in which each block reports itself (LLVM's `sanitizer-coverage`, if the way through `npkc`'s output allows it; else the last branches from the processor), and offer that as `/sys/kernel/debug/kcov`, as Linux does.

Describe npkos's own interface to it, too: `/dev/npkos-serve` ([M13.10](13-linux-drivers.md)).

Also compare: the same program on Linux and npkos, where the answers differ without a reason.

**Done when** it has run for a month on a machine with 16 processors, all findings are repaired, and it runs on.

**Must catch** a planted panic behind three calls that depend on each other, within a day.

**State** open

### M17.8 Shadow stacks

**After** M5.17, M17.4

**Files** `src/nucleus/shadow_stack.npk`, `src/linux/calls_memory.npk`, `tests/linux/shadow_stack.c`

**Read** Intel SDM volume 1, "Control-Flow Enforcement Technology"; Linux's [document on shadow stacks](https://docs.kernel.org/arch/x86/shstk.html)

**Do** The processor keeps a second stack with only the return addresses and compares. For programs: `map_shadow_stack`, `arch_prctl(ARCH_SHSTK_*)`, signals, `clone`, `ptrace`. For the kernel: its own shadow stack per thread, and marks at the targets of indirect jumps (IBT), if LLVM's output allows it.

This needs a processor with CET: Intel's since 2020, AMD's since Zen 3. QEMU 10.2.1 can't show it to a guest, so its tests are run by hand, and CI only checks that nothing changes without it.

**Done when** glibc with shadow stacks turned on runs its tests; overwriting a return address on purpose ends the program with `SEGV_CPERR`.

**Must catch** a signal handler that returns to an address of its choice.

**State** open

### M17.9 Proofs

**After** M2.15, M4.10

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

### M17.10 The same source, the same kernel

**After** M8.7

**Files** `scripts/`, `.github/workflows/`, `docs/`

**Read** [reproducible-builds.org](https://reproducible-builds.org/)

**Do** Whoever builds a release gets the same bytes. Two builds in different folders, on different days, on two distributions, and on npkos itself are compared. Everything that comes from outside has a hash. A list of all parts with their versions and licenses (SBOM, in SPDX) is written by a script. Releases are signed, and the workflow's statement of where they come from (GitHub's attestations) goes with them.

**Done when** somebody else rebuilds a release from the instructions alone and gets the same hash.

**Must catch** a path of the builder's home folder in the image.

**State** open

### M17.11 Memory that even the kernel doesn't see

**After** M16.5

**Files** `src/files/secret.npk`, `src/nucleus/tables.npk`, `tests/linux/memfd_secret.c`

**Read** `memfd_secret(2)`

**Do** The frames of such a file leave the window, so that no mistake of the kernel can read them: keys of `ssh-agent` and GnuTLS are safer there. The window is cut into smaller pages where it's needed, and joined again. The kernel's copy functions refuse these pages.

**Done when** the test agrees with Linux; a search through the window doesn't find a secret.

**Must catch** a frame that goes back to the allocator without being entered in the window again.

**State** open

### M17.12 Rules from the administrator

**After** M14.9, M17.1

**Files** `src/kernel/{modules_security,audit}.npk`, `src/linux/netlink/audit.npk`, `src/linux/calls_system.npk`

**Read** `auditctl(8)`; `lsm_get_self_attr(2)`, `lsm_list_modules(2)`; the "lockdown" page `kernel_lockdown(7)`

**Do** Decide with a prototype which one of the large ones is worth having: AppArmor (Debian, Ubuntu, Snap) or SELinux (Fedora, Android). Both read a policy in a format of their own that must be described without looking into Linux's source, which may make this impossible; then write that down and stop.

In any case: the audit log over netlink with rules for system calls and files, as `auditd` and `journald` read it; `lsm_*` calls with true answers; `/sys/kernel/security`; lockdown as the state that npkos is always in: no way for root to change the running kernel, so no unsigned `kexec`, no `/dev/mem`, no writing of MSRs.

**Done when** `ausearch` shows a login and a refused access; there is a decision about the rest.

**Must catch** an audit record that an unprivileged program can forge with a line break in a file's name.

**State** open

### M17.13 Eyes from outside

**After** M17.7, M17.9, M17.14

**Files** `docs/security.md`, `research/`

**Do** Ask people who don't work on npkos to attack it, with the threat model of [M17.1](#m171-what-we-protect-against) as the invitation: the compiler team, researchers with an interest in safe languages, a "capture the flag" contest with a virtual machine. Whatever they find is published with its repair, and the threat model is corrected.

**Done when** at least two groups have tried, and what they found is repaired.

**Must catch** what we were blind to. That can't be planted.

**State** open

### M17.14 Programs from strangers

**After** M14.15, M17.2, M17.6, M17.15

**Files** `docs/security.md`, `tests/suites/strangers/`, `research/`

**Do** Until now the documents say: don't run a program on npkos that you don't trust, not in a container either. This card decides whether that sentence can go. It builds nothing new. It puts together what is there, and tries it as an attacker would:

- the published programs for each flaw of processors, from a container and from a page in a browser, against a neighbour with a secret, on machines that have the flaw,
- the programs that break out ([M14.15](14-containers.md)), once more, with all protections on,
- the fuzzer ([M11.23](11-network.md)) for a week inside of a container, as root of its own user namespace, and with the filter that Docker sets by default,
- a container that wants everything: memory, processes, files, the disk, the network. The others go on.

Then write into `docs/security.md` what npkos promises for a container and for a browser, and what it doesn't, for example for two programs on the two threads of one core.

**Done when** nothing got out and every finding is repaired; all pages for users say the same as the new one.

**Must catch** each protection that is switched off on purpose, one after the other: this test has to notice.

**State** open

### M17.15 Spectre

**After** M17.4

**Files** `src/nucleus/flaws.npk`, `src/floor/x86_64/entry.asm`, `scripts/{build.sh,find-index.py}`

**Read** Intel's "Speculative Execution Side Channel Mitigations"; AMD's "Software Techniques for Managing Speculation"; Linux's documents on [Spectre](https://docs.kernel.org/admin-guide/hw-vuln/spectre.html) and [indirect target selection](https://docs.kernel.org/admin-guide/hw-vuln/indirect-target-selection.html)

**Do** A processor guesses which way a program will take, and a wrong guess leaves traces in the caches. These lines of the list of [M17.4](#m174-meltdown-and-a-list-of-all-flaws):

- Spectre 1: an index from a program that was checked can be used wrongly before the check is decided. The compiler's bounds checks don't protect against that. Find the places with a script (an `Arg` that becomes an index), and mask it: `index_nospec` in the nucleus.
- Spectre 2: indirect jumps. `dyn` calls and jump tables become `retpoline`s (LLVM can do that), or the processor guards them (enhanced IBRS). A barrier when one process follows another. Branch history (BHI), Retbleed, SRSO, each where it applies.
- Indirect target selection: on some of Intel's processors with enhanced IBRS, jumps and returns in the lower half of a cache line can still be misled. So they go through places in the upper half. New microcode repairs the barrier.
- Speculative store bypass, and `PR_SET_SPECULATION_CTRL`.

**Done when** the published test programs for each, run on a processor that has the flaw, read nothing; the files in `/sys` say what is done; the cost of each is measured.

**Must catch** an indirect jump in the finished image that has no protection, also in assembly: a script looks for them.

**State** open
