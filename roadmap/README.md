# The plan

npkos in more than 300 cards. A card is one piece of work that one person or agent can finish and test, and that ends in one pull request. This folder says what to build, in which order, and why like that.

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
| [later.md](later.md) | what 1.0 leaves out, who will miss it, and why |
| [steps/](steps) | the cards |

## Milestones

| | Cards | At its end |
| :--- | --: | :--- |
| [M1 The machine under control](steps/01-machine.md) | 16 | Every fault and interrupt is caught and explained |
| [M2 Memory](steps/02-memory.md) | 35 | Frames, a heap, page tables, and owners that give everything back |
| [M3 Threads and time](steps/03-threads-and-time.md) | 41 | 100 threads share a processor fairly, wait and wake each other |
| [M4 All processors](steps/04-all-processors.md) | 14 | The same on 64 of them |
| [M5 The first programs](steps/05-first-programs.md) | 22 | Static programs for Linux run and end |
| [M6 Processes](steps/06-processes.md) | 23 | `fork`, signals, futexes, `ptrace`, `seccomp` |
| [M7 Files, and everything that looks like one](steps/07-files.md) | 30 | busybox runs from memory, with `/proc`, `/sys`, terminals and pipes |
| [M8 Programs from Linux distributions](steps/08-linux-userland.md) | 15 | Alpine's and Debian's tools, compilers and package managers work |
| [M9 Devices, first the virtual ones](steps/09-devices.md) | 16 | Disk, screen, keyboard and folders in QEMU |
| [M10 Disks and file systems](steps/10-storage.md) | 22 | ext4 that survives a power failure, swapping, RAID, FUSE |
| [M11 The network](steps/11-network.md) | 26 | TCP/IP, netlink, a firewall, WireGuard, and a fuzzer for the whole interface |
| [M12 Real hardware, with drivers in Nitpick](steps/12-native-drivers.md) | 55 | A USB stick starts a PC: NVMe, SATA, USB, common network cards. The clouds, VMware and VirtualBox, too |
| [M13 Linux's drivers, unchanged](steps/13-linux-drivers.md) | 18 | Wi-Fi and Bluetooth through a process, virtual machines with KVM's interface |
| [M14 Containers and systemd](steps/14-containers.md) | 17 | Debian with systemd, Docker, Chrome's sandbox |
| [M15 Screen, sound, and a desktop](steps/15-screen-and-sound.md) | 21 | A Wayland desktop with sound, graphics cards, Wine |
| [M16 Speed](steps/16-performance.md) | 14 | Measured against Linux, `io_uring`, huge pages |
| [M17 Security and proofs](steps/17-security.md) | 15 | A threat model, a month of fuzzing, proofs for the nucleus |
| [M18 Real computers](steps/18-real-machines.md) | 18 | Ten computers work with everything they have, and laptops sleep |
| [M19 A system of its own](steps/19-self-hosting.md) | 12 | Version 1.0, built on npkos, with an installer and updates |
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

The arrows show the main line. What counts is each card's **After**: many cards of a later milestone can start long before the ones in front of it are done.

The first milestones are planned in more detail than the last ones, because less can change before they are reached. So **begin each milestone by reading all of its cards again**, and correct them in a pull request of their own: against what has been built, what the compiler can do by now, and what Linux has added. Divide the largest ones then, too. The [M12 review](steps/12-native-drivers.md) split the boot paths and Intel families first. Still to divide are M13.14, M13.16, M14.14, M15.1, M16.9, M18.2 and M20.7.

## Versions

A milestone is a subject. A version is something that others can try, and it usually takes cards from several milestones ([why](decisions.md#d29-each-version-shows-something)).

| | What it can do | Its last cards |
| :--- | :--- | :--- |
| **0.0.1** | A first look: static programs for Linux run in QEMU, and say the same as on Linux | M4.12, M4.13, M4.14, M5.15 |
| **0.0.2** | A second one: busybox is the whole system, with a shell | M8.3 |
| **0.1** | One command starts QEMU, and there is a shell with Alpine's tools. npkos compiles itself | M8.15 |
| **0.2** | A network: npkos gets an address, `ssh` leads into it, `apt` and `curl` lead out. All files are in memory. Fuzzers attack the interface from outside and the nucleus from inside | M9.9, M9.12, M9.15, M11.23, M11.25, M17.2 |
| **0.3** | It starts real computers from a USB stick, with text on the screen, a keyboard and a wired network. VMware and VirtualBox start it, too | M12.10, M12.18, M12.19 |
| **0.4** | Disks: ext4 that survives a power failure, swapping, RAID, FUSE. And a first desktop in QEMU, with windows, a mouse and a terminal | M10.4, M10.8, M10.12, M10.15, M10.17, M10.18, M10.19, M10.21, M15.5 |
| **0.5** | Debian with systemd, and containers. Programs of strangers may run in them, because the flaws of processors are dealt with. Three clouds, and a place next to an installed Linux | M11.24, M12.20, M12.21, M17.14, M18.11 |
| **0.6** | Linux's own drivers: Wi-Fi and Bluetooth | M13.2, M13.12, M13.13, M13.17 |
| **0.7** | A desktop on real computers, with sound, a browser, and folders on servers | M11.26, M15.21, M18.17 |
| **0.8** | Virtual machines, graphics cards, Wine. npkos is developed on npkos | M13.15, M15.19, M15.20, M19.1 |
| **0.9** | Speed, more protection, laptops that sleep, and a list of computers that work | M16.8, M16.9, M16.10, M16.11, M16.13, M16.14, M17.3, M17.8, M17.12, M18.9, M18.12, M18.14, M20.1 |
| **1.0** | A system of its own, with an installer and updates, and a promise: what works stays | M19.11 |
| **after 1.0** | Two more processors, 32-bit programs, and showing what Nitpick can do | M17.11, M18.15, M18.16, M19.12, M20.7, M20.8 |
| **each month** | A new compiler | M19.10 |

Everything that the last cards of a row build on belongs to that version, unless an earlier one has it already. So every card is in exactly one version. `scripts/roadmap.py next` lists the cards of the nearest version first. When in doubt, take the first one on its list. Whoever finishes the last card of a version does with npkos what the row says, and then releases it with the workflow of [M8.15](steps/08-linux-userland.md). The first two are older than this workflow: a tag with the kernel and one line that starts it is enough for them.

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

**If you find something missing**, add a card at the end of the milestone where it belongs. If no other card waits for it, name it in the [table of versions](#versions). If it can wait until after 1.0, a line in [later.md](later.md) is enough. Numbers are never used twice and never move, since texts and commits refer to them.

## What is on a card

| | |
| :--- | :--- |
| **After** | The cards that have to be done first, or `nothing`. None of them is in a later milestone |
| **Files** | Where the work happens. A guide, not a fence |
| **Read** | Sources for this card: manual pages by name, chapters by title. The milestone names those for all its cards |
| **Do** | What to build, with the numbers and traps that are known. What isn't said is open |
| **Done when** | What has to be true, and can be checked |
| **Must catch** | A mistake to plant. The test has to find it ([why](verification.md#the-rule-of-the-planted-fault)) |
| **State** | `open`, `in work (branch)` or `done (#12)` |
| **As built** | Once it is done: what turned out differently, and what the next one should know. "As planned" is an answer, too |

`scripts/roadmap.py` checks all this, that every card named anywhere exists, that a link with a card's name leads to that card, and that the two tables above are right. It is part of `scripts/test.sh`.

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
