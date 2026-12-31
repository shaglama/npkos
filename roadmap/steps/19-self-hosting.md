# M19: A system of its own

So far npkos was a kernel for other people's systems. Now it becomes a system that people can download: with programs in Nitpick where they exist, releases, documentation, and updates.

**Ends with**: version 1.0, an image that anyone can start in QEMU or on a PC, built on npkos itself.

**Read first**: decision [D27](../decisions.md#d27-what-a-distribution-brings-is-not-part-of-npkos). Which programs in Nitpick exist changes every week: look at the current state of each project before starting a card.

### M19.1 npkos is developed on npkos

**After** M8.7, M10.6, M11.21

**Files** `docs/`

**Do** Clone, build, test, commit and push from a machine that runs npkos: `git`, Python for the scripts, the pinned toolchain, QEMU with KVM ([M13.16](13-linux-drivers.md)). One of the machines that run the nightly tests runs npkos from then on.

**Done when** a pull request was written, built, tested and pushed from npkos, and says so.

**Must catch** a script in this repository that only works on Linux.

**State** open

### M19.2 The first process

**After** M14.5

**Files** a program outside of the kernel: `npkos-init`; `docs/`

**Do** A small first process in Nitpick for our own image: mount what is needed, start services in the order of what they need and restart them when they end, collect orphans, log, stop in order. Services are described in a simple file with a limited format. Each can get its own namespaces, group and `seccomp` filter with one line.

It isn't a replacement for systemd. Distributions keep theirs.

**Done when** the image starts with it in less than a second in QEMU; a service that crashes is back; 10,000 orphans are collected.

**Must catch** two services that wait for each other: say so at the start.

**State** open

### M19.3 Devices and drivers, for users

**After** M19.2, M13.9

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

### M19.5 The image

**After** M19.2, M19.4, M18.3

**Files** `scripts/make-image.py`, `images/*.toml`

**Do** Three images from descriptions: "small" (kernel, first process, shell, below 32 MB), "server" (network, `sshd`, containers), "desktop" ([M15.15](15-screen-and-sound.md) or a free desktop). The system is read-only with `verity`, settings and data are on a partition of their own. Each program and each file has a known source and license; the list is part of the image.

**Done when** the three images are built in CI, start in QEMU, and pass a test of what they are for.

**Must catch** a file whose license isn't on the list.

**State** open

### M19.6 Releases

**After** M19.5, M17.9

**Files** `.github/workflows/release.yml`, `CHANGELOG.md`, `docs/`

**Do** Numbers by [semantic versioning](https://semver.org/): what counts as the interface is Linux's plus `/dev/npkos-serve`. A tag builds, tests on all suites, signs and publishes. Notes for users: what is new, what works, what is known to be broken. A release every few months; repairs of security holes at once.

The table of the [survey](08-linux-userland.md) and the list of machines are part of each release.

**Done when** version 0.1 is out by the workflow alone, and someone else has started it.

**Must catch** a release from a commit whose nightly tests failed.

**State** open

### M19.7 A handbook

**After** M19.5

**Files** `docs/`

**Do** For three readers: people who try npkos (start, what works, get help), people who write programs or drivers for it (what is different from Linux, how to write a native driver, step by step with the smallest example), and people who want to understand it (architecture with pictures, the nucleus in detail, how a page fault goes). Examples are tested in CI. A page on the website if the maintainer wants one.

**Done when** someone who has never seen the project writes a driver for the `edu` device with the handbook alone.

**Must catch** an example that no longer compiles.

**State** open

### M19.8 A new compiler

**After** M1.8

**Files** `.github/ci/pins.env`, `roadmap/workarounds.md`, `research/findings.md`

**Do** This card is done again and again, about once a month, and is never finished. Raise the pinned versions of `npkc`, npkasm, npkld and LLVM, one at a time. Run everything, also the suites and the measurements. Go through [workarounds.md](../workarounds.md) and [findings.md](../../research/findings.md): what is repaired? Each detour that can go is a pull request of its own, with a measurement before and after.

What breaks is a finding: a small program, what it should do, what it does. Don't adapt the kernel to a mistake without writing it down.

**Done when** the pins are new, all is green, and both lists are up to date. Then set the state back to open and add a line to "As built".

**Must catch** a new version that makes the kernel's image depend on the time or folder of the build.

**State** open

### M19.9 Updates

**After** M19.6, M18.3

**Files** `docs/`, a program outside of the kernel

**Do** Two copies of the system: the new one is written next to the running one, started once on trial, and kept if it reports that all is well; else the old one comes back by itself. Signed, with a protection against older versions. The boot loader's counters (as in the Boot Loader Specification) do most of it. Data and settings are never touched.

**Done when** 100 updates in a row in QEMU, some of them broken on purpose or cut off by a power failure, always end in a system that works.

**Must catch** an update whose signature is right but whose contents were cut off.

**State** open

### M19.10 Showing it

**After** M19.6

**Files** `docs/`, `research/`

**Do** What convinces people that Nitpick can do this: a driver that is killed during a download that goes on; a bug planted in a driver, once in C on Linux and once in Nitpick on npkos, and what happens; the size of the trusted part; the proofs; the comparison of speed. Each as a script that anyone can run and as a short text without big words.

**Done when** three of them are published and run from the release's image.

**Must catch** a claim that isn't measured.

**State** open
