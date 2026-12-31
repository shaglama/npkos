# The plan

npkos in 304 cards. A card is one piece of work that one person or agent can finish and test, and that ends in one pull request. This folder says what to build, in which order, and why like that.

**New here?** Read [AGENTS.md](../AGENTS.md) for the rules, [STATUS.md](STATUS.md) for where we are, [architecture.md](architecture.md) for how it fits together, and [patterns.md](patterns.md) for how the code looks. Then run `scripts/roadmap.py next`.

| | |
| :--- | :--- |
| [STATUS.md](STATUS.md) | what is being worked on, and what the next one has to know |
| [architecture.md](architecture.md) | how npkos is built |
| [decisions.md](decisions.md) | what was decided and why, and what would change it |
| [patterns.md](patterns.md) | code that is known to work in Nitpick, to start from |
| [verification.md](verification.md) | the kinds of tests, and how to find a mistake |
| [workarounds.md](workarounds.md) | detours around what the compiler can't do yet |
| [syscalls.tsv](syscalls.tsv) | each of Linux's 385 system calls: its card, or why it won't come |
| [steps/](steps) | the cards |

## Milestones

| | Cards | At its end |
| :--- | --: | :--- |
| [M1 The machine under control](steps/01-machine.md) | 15 | Every fault and interrupt is caught and explained |
| [M2 Memory](steps/02-memory.md) | 15 | Frames, a heap, page tables, and owners that give everything back |
| [M3 Threads and time](steps/03-threads-and-time.md) | 13 | 100 threads share a processor fairly, wait and wake each other |
| [M4 All processors](steps/04-all-processors.md) | 11 | The same on 64 of them |
| [M5 The first programs](steps/05-first-programs.md) | 17 | Static programs for Linux run and end |
| [M6 Processes](steps/06-processes.md) | 21 | `fork`, signals, futexes, `ptrace`, `seccomp` |
| [M7 Files](steps/07-files.md) | 29 | busybox runs from memory, with `/proc`, `/sys`, terminals and pipes |
| [M8 Programs from Linux distributions](steps/08-linux-userland.md) | 13 | Alpine's and Debian's tools, compilers and package managers work |
| [M9 Devices, first the virtual ones](steps/09-devices.md) | 14 | Disk, screen, keyboard and folders in QEMU |
| [M10 Disks and file systems](steps/10-storage.md) | 15 | ext4 that survives a power failure, swapping, FUSE |
| [M11 The network](steps/11-network.md) | 22 | TCP/IP, netlink, a firewall, WireGuard |
| [M12 Drivers in Nitpick](steps/12-native-drivers.md) | 14 | NVMe, SATA, USB, common network cards |
| [M13 Linux's drivers, unchanged](steps/13-linux-drivers.md) | 17 | Wi-Fi through a process, virtual machines with KVM's interface |
| [M14 Containers and systemd](steps/14-containers.md) | 14 | Debian with systemd, Docker, Chrome's sandbox |
| [M15 Screen, sound, and a desktop](steps/15-screen-and-sound.md) | 16 | A Wayland desktop with sound, graphics cards |
| [M16 Speed](steps/16-performance.md) | 13 | Measured against Linux, `io_uring`, huge pages |
| [M17 Security and proofs](steps/17-security.md) | 12 | A threat model, a month of fuzzing, proofs for the nucleus |
| [M18 Real computers](steps/18-real-machines.md) | 15 | Ten machines start from a USB stick, laptops sleep |
| [M19 A system of its own](steps/19-self-hosting.md) | 10 | Version 1.0, built on npkos |
| [M20 Other processors](steps/20-second-architecture.md) | 8 | 64-bit ARM, and programs for 32-bit x86 |

```mermaid
graph LR
  M1 --> M2 --> M3 --> M4 --> M5 --> M6 --> M7
  M7 --> M8
  M7 --> M9
  M9 --> M10
  M9 --> M11
  M9 --> M12
  M10 --> M14
  M11 --> M14
  M11 --> M13
  M12 --> M13
  M14 --> M15
  M8 --> M16
  M11 --> M16
  M14 --> M17
  M12 --> M18
  M18 --> M19
  M4 --> M20
```

The arrows show the main line. What counts is each card's **After**: many cards of a later milestone can start long before the ones in front of it are done. `scripts/roadmap.py next` lists them. When in doubt, take the one with the lowest number: up to M7 nearly everything waits for it.

The first milestones are planned in more detail than the last ones, because less can change before they are reached. So **begin each milestone by reading all of its cards again**, and correct them in a pull request of their own: against what has been built, what the compiler can do by now, and what Linux has added.

## How to take a card

1. `git fetch`, then `scripts/roadmap.py next`. Look at the open pull requests, too: a card in work says so only on its own branch.
2. `scripts/roadmap.py show M1.1` prints the card, what it builds on and what waits for it. Read its sources, and look at the cards it builds on: **As built** says what turned out differently.
3. Make a branch, `m1.1/shared-layout`. The first commit sets the state to `in work (m1.1/shared-layout)`. Push it and open a draft pull request, so that nobody does the same work.
4. Write the test first, if you can. Then the code.
5. Plant the fault under **Must catch**, see the test fail, and take it out again. Say so in the pull request.
6. `scripts/test.sh`, all of it.
7. Bring the plan up to date: state `done (#12)` with the number of the pull request, **As built**, and whatever changed in [architecture.md](architecture.md), [decisions.md](decisions.md), [syscalls.tsv](syscalls.tsv) and [workarounds.md](workarounds.md). New knowledge about Nitpick goes to [findings.md](../research/findings.md), a new pitfall to [AGENTS.md](../AGENTS.md).
8. When CI is green, merge.

**If you have to stop in the middle**, push what you have, and write three things into [STATUS.md](STATUS.md) on your branch: what works, what doesn't, and what you would do next. Somebody else goes on from there, and may never have spoken to you.

**If a card is too large** (more than about 800 changed lines, or more than one idea), divide it: the first half keeps the number, the rest becomes a new card at the end of the milestone. **If it is wrong**, change it first. A card is a proposal by someone who knew less than you do now. Only its **Done when** may not get weaker without a reason that is written down.

**If you find something missing**, add a card at the end of the milestone where it belongs. Numbers are never used twice and never move, since texts and commits refer to them.

## What is on a card

| | |
| :--- | :--- |
| **After** | The cards that have to be done first, or `nothing` |
| **Files** | Where the work happens. A guide, not a fence |
| **Read** | Sources for this card: manual pages by name, chapters by title. The milestone names those for all its cards |
| **Do** | What to build, with the numbers and traps that are known. What isn't said is open |
| **Done when** | What has to be true, and can be checked |
| **Must catch** | A mistake to plant. The test has to find it ([why](verification.md#the-rule-of-the-planted-fault)) |
| **State** | `open`, `in work (branch)` or `done (#12)` |
| **As built** | Once it is done: what turned out differently, and what the next one should know. "As planned" is an answer, too |

`scripts/roadmap.py` checks all this, and that every card named anywhere exists. It is part of `scripts/test.sh`.

Numbers on a card come from manuals, headers, or a test on Linux. Check them where you use them: a wrong digit in the plan must not become one in the kernel.

## Words

| | |
| :--- | :--- |
| **floor** | the assembly and LLVM IR under everything, `src/floor/` |
| **nucleus** | the only Nitpick code with raw memory, `src/nucleus/` |
| **safe code** | everything else |
| **door** | `sys(…)`: how the nucleus asks the floor to do what only machine code can |
| **hold** | an owner that gives back what it holds when it goes away: a lock, a page, a share of an object |
| **the window** | all physical memory, visible in one piece in the kernel's addresses |
| **detour** | a roundabout way because Nitpick can't do it directly yet |
| **suite** | a collection of tests written by others |
| **a list** (of a suite) | its expected failures, each with a reason and a card |
