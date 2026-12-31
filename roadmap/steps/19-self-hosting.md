# M19: A system of its own

So far npkos was a kernel for other people's systems. Now it becomes a system that people can install: with programs in Nitpick where they exist, documentation, updates, and a promise about what stays the same.

**Ends with**: version 1.0, which anyone can start in QEMU or install on a PC, built on npkos itself.

**Read first**: decision [D27](../decisions.md#d27-what-a-distribution-brings-is-not-part-of-npkos). Which programs in Nitpick exist changes every week: look at the current state of each project before starting a card.

### M19.1 npkos is developed on npkos

**After** M8.7, M10.7, M11.22, M13.16

**Files** `docs/`

**Do** Clone, build, test, commit and push from a machine that runs npkos: `git`, Python for the scripts, the pinned toolchain, QEMU with KVM ([M13.16](13-linux-drivers.md)). One of the machines that run the nightly tests runs npkos from then on.

**Done when** a pull request was written, built, tested and pushed from npkos, and says so.

**Must catch** a script in this repository that only works on Linux.

**State** open

### M19.2 The first process

**After** M6.21, M14.3, M14.4, M14.5

**Files** a program outside of the kernel: `npkos-init`; `docs/`

**Do** A small first process in Nitpick for our own image: mount what is needed, start services in the order of what they need and restart them when they end, collect orphans, log, stop in order. Services are described in a simple file with a limited format. Each can get its own namespaces, group and `seccomp` filter with one line.

It isn't a replacement for systemd. Distributions keep theirs.

**Done when** the image starts with it in less than a second in QEMU; a service that crashes is back; 10,000 orphans are collected.

**Must catch** two services that wait for each other: say so at the start.

**State** open

### M19.3 Devices and drivers, for users

**After** M13.9, M19.2

**Files** a program outside of the kernel: the device service

**Do** What `udevd` does, as far as our image needs it: names, rights, links, and which driver process to start. It takes over the service of M13.9. A command shows all devices with their driver, native, process or machine, and its state, and lets the user choose another one.

**Done when** the image has no program in C for this, and the command's output fits on one screen.

**Must catch** an event that comes before the service is ready: ask for all existing devices at the start.

**State** open

### M19.4 Shell and tools

**After** M8.5

**Files** the image's list of programs

**Do** Look at each program of the base system: is there one in Nitpick ([nitpick-posix](https://github.com/alternative-intelligence-cp/nitpick-posix) for the POSIX tools, [npkmake](https://github.com/shaglama/npkmake), [npklibc](https://github.com/shaglama/npklibc) and [npkcee](https://github.com/shaglama/npkcee) for C programs, and others), how complete is it, what is missing? Take it if it passes the tests that the program it replaces passes. Else busybox or another free one, named with its license.

What is missing for npkos goes to these projects as issues.

**Done when** the table is in `docs/`: each program, where it comes from, its license, and the share in Nitpick.

**Must catch** a tool that behaves differently from POSIX without saying so.

**State** open

### M19.5 A desktop without C

**After** M15.21, M19.2, M19.4

**Files** `images/`, `tests/suites/npkgui/`

**Do** A session in which everything from the kernel to the window is written in Nitpick: the first process, [npkgui](https://github.com/shaglama/npkgui), a terminal, the shell and the tools. With a compositor if there is one in Nitpick by then. Otherwise the terminal has the screen for itself, and other programs with windows take turns.

It is a showpiece and a test, not a rule: whoever wants GNOME takes GNOME.

**Done when** such a session starts from an image whose list of parts has no program in C.

**Must catch** a library that quietly starts a program of the distribution.

**State** open

### M19.6 The image

**After** M10.16, M11.22, M12.17, M14.14, M15.8, M19.3, M19.4

**Files** `scripts/make-image.py`, `images/*.toml`

**Do** Three images from descriptions: "small" (kernel, first process, shell, below 32 MB), "server" (network, `sshd`, containers), "desktop" ([M19.5](#m195-a-desktop-without-c) or a free one). The system is read-only with `verity`, settings and data are on a partition of their own. Each program and each file has a known source and license; the list is part of the image.

**Done when** the three images are built in CI, start in QEMU, and pass a test of what they are for.

**Must catch** a file whose license isn't on the list.

**State** open

### M19.7 Onto the disk

**After** M10.8, M18.1, M19.6

**Files** a program outside of the kernel: `npkos-install`; `src/formats/partitions.npk`, `docs/`

**Do** The image runs from a stick. Now it can stay. The program asks as little as possible: which disk, whether everything on it may go or how much room to take next to another system, a name and a password, and whether to encrypt.

- It shows what is on each disk in words that people know ("Windows, 80 GB free"), and repeats what will be lost. Nothing is written before the last question has its answer.
- Partitions: the one for the firmware, two for the system ([M19.8](#m198-updates)), and the rest for settings and data, with LUKS if wanted. An existing file system isn't made smaller; the page for users says which tools do that.
- The firmware starts a boot manager that can count tries, because [updates](#m198-updates) need that: `systemd-boot`, until there is one in Nitpick. It gets an entry in the firmware's menu, and the file at the fixed place (`EFI/BOOT/BOOTX64.EFI`) if the firmware forgets entries and nobody else uses that place.
- Each copy of the system has one file in `EFI/Linux/`, a [unified kernel image](https://uapi-group.org/specifications/specs/unified_kernel_image/): the kernel, the first archive, and a command line with the root's partition and the hash of its `verity` tree. So a kernel never starts with the root of the other copy.
- The same without questions, from a file with the answers: for tests and servers.

**Done when** in QEMU an empty disk, one with Debian and one with the partitions of Windows get npkos, and the others still start. It is cut off at 100 random moments: another system on the disk always starts afterwards, and on a disk that npkos has for itself, the stick finds out how far it came, and goes on or begins again. It works on three real computers.

**Must catch** the wrong disk: the stick itself, or a disk that got another name between the question and the writing.

**State** open

### M19.8 Updates

**After** M17.10, M19.7

**Files** `docs/`, a program outside of the kernel, `npkos-init`

**Read** the [Boot Loader Specification](https://uapi-group.org/specifications/specs/boot_loader_specification/), "Boot counting"

**Do** Two copies of the system on the disk ([M19.7](#m197-onto-the-disk)). The new one is written next to the running one, started on trial, and kept if it reports that all is well; else the old one comes back by itself. Signed, with a protection against older versions. Data and settings are never touched.

- The new copy's file in `EFI/Linux/` comes last, with the number of tries in its name: `npkos_1.3.0+3-0.efi`. The boot manager counts down at each start. At 0 the entry counts as bad, and the last good one is taken.
- [`npkos-init`](#m192-the-first-process) decides whether a start was good: all services that the image names have run for two minutes. Then it takes the numbers out of the name.
- The firmware's partition is FAT, where nothing protects a half-written name. So the file is written under another name and flushed, and only then renamed. If the partition is broken nevertheless, the stick repairs it.

**Done when** 100 updates in a row in QEMU always end in a system that works: some of them broken on purpose, some cut off by a power failure, also in the moments when a file is written, counted down or marked as good.

**Must catch** an update whose signature is right but whose contents were cut off; a copy that is marked as good and whose services end a minute later.

**State** open

### M19.9 A handbook

**After** M19.6

**Files** `docs/`

**Do** For three readers: people who try npkos (start, what works, get help), people who write programs or drivers for it (what is different from Linux, how to write a native driver, step by step with the smallest example), and people who want to understand it (architecture with pictures, the nucleus in detail, how a page fault goes). Examples are tested in CI. A page on the website if the maintainer wants one.

**Done when** someone who has never seen the project writes a driver for the `edu` device with the handbook alone.

**Must catch** an example that no longer compiles.

**State** open

### M19.10 A new compiler

**After** M1.8

**Files** `.github/ci/pins.env`, `roadmap/workarounds.md`, `research/findings.md`

**Do** This card is done again and again, about once a month, and is never finished. Raise the pinned versions of `npkc`, npkasm, npkld and LLVM, one at a time. Run everything, also the suites and the measurements. Go through [workarounds.md](../workarounds.md) and [findings.md](../../research/findings.md): what is repaired? Each detour that can go is a pull request of its own, with a measurement before and after.

What breaks is a finding: a small program, what it should do, what it does. Don't adapt the kernel to a mistake without writing it down.

**Done when** the pins are new, all is green, and both lists are up to date. Then set the state back to open and add a line to "As built".

**Must catch** a new version that makes the kernel's image depend on the time or folder of the build.

**State** open

### M19.11 Version 1.0

**After** M8.15, M16.14, M17.13, M18.14, M19.5, M19.8, M19.9

**Files** `docs/`, `CHANGELOG.md`, `README.md`, `.github/workflows/release.yml`

**Read** [semantic versioning](https://semver.org/)

**Do** The versions so far came out of the workflow of [M8.15](08-linux-userland.md), and could change everything. From 1.0 on there is a promise:

- What counts as the interface is Linux's plus `/dev/npkos-serve`. What a program could do with 1.0, it can do with each 1.x.
- For how long a version gets repairs, and how fast a hole in its security is closed.
- Each difference is in ["Where npkos differs from Linux"](../architecture.md#where-npkos-differs-from-linux), and each thing that was put off is in [the list of what comes later](../later.md).

Everything that [the table of versions](../README.md#versions) names for 1.0 is done. The table of the [survey](08-linux-userland.md), the list of machines and the report on speed belong to the release.

**Done when** 1.0.0 is out; three people who don't know the project have installed it with the instructions alone, and used it for a week.

**Must catch** a change that breaks programs of the last version: its suites, built back then, run against the new one.

**State** open

### M19.12 Showing it

**After** M19.11

**Files** `docs/`, `research/`

**Do** What convinces people that Nitpick can do this: a driver that is killed during a download that goes on; a bug planted in a driver, once in C on Linux and once in Nitpick on npkos, and what happens; the size of the trusted part; the proofs; the comparison of speed. Each as a script that anyone can run and as a short text without big words.

**Done when** three of them are published and run from the release's image.

**Must catch** a claim that isn't measured.

**State** open
