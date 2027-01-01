# Decisions

What was decided, why, and what would be a reason to decide again. A number is never used twice. A decision that is replaced stays, with a link to the new one.

## D01: One program, with a small part that can break memory

The whole kernel is one Nitpick program in one address space. Only the floor and the nucleus can use raw memory and the machine. All drivers in Nitpick, file systems and the network stack are safe code.

**Why.** It has the speed of a kernel like Linux, where a call between two parts is a call. And it has most of the protection of a microkernel: a wrong driver can stop npkos, but it can't silently overwrite somebody else's data. Asterinas showed with Rust that this works for a kernel with Linux's interface, with 14% of its code in the trusted part ([USENIX ATC 2025](https://www.usenix.org/conference/atc25/presentation/peng-yuke)).

**Instead of** a microkernel: Linux's interface needs parts that work together closely, and each message between them costs time. Drivers that we don't trust run in processes anyway (D11).

## D02: Linux's x86-64 interface, as of 6.18 and 7.0

npkos has the 385 system calls of Linux 7.0's table for x86-64, and calls itself `6.18.0-npkos`. 6.18 is the long-term release that distributions will use for years, and glibc and systemd choose features by asking, not by number.

**Why x86-64 only.** The compiler has one target today. The floor is in a folder of its own for each processor, so that others can follow ([M20](steps/20-second-architecture.md)).

**Change if** programs misbehave because of the name. Then the name changes, not the program.

## D03: Nothing comes from Linux's source

It is under the GPL, version 2, and npkos is under the Apache License 2.0. The sources are manual pages, the headers for user programs, manuals of processors and devices, published standards and papers, and what a running Linux does. FreeBSD, OpenBSD and illumos may be read. If a driver follows one of them closely, it names it and keeps the notice of its license.

## D04: A mistake in the kernel stops the kernel

There is no way to kill "just the thread" after a failed check. The state that it was changing may be half done, and the locks that it held protect it.

**Why.** It is what Nitpick's `failsafe` is for, and it is honest. A watchdog can restart the machine.

**Change if** drivers cause most of the stops. Then they move into processes, not the rule into the kernel.

## D05: Every small allocation succeeds, every large one can fail

`List`, strings and trait objects stop the program when memory runs out ([N10](../research/findings.md#n10-memory-that-runs-out-is-always-the-end)). So the last frames of the machine are kept for them, and before that point a thread waits for memory where waiting is allowed ([architecture](architecture.md#memory)). Sizes that users choose go through functions that refuse.

**Instead of** checking each small allocation: the language has no way to do it today, and Linux itself treats small ones as if they never fail.

**Change when** the compiler gets lists that can fail. Then fewer frames have to be kept.

## D06: Shared objects are counted, and values give themselves back

Linux's kernel frees by hand, or by counts that are changed by hand. npkos uses holds ([architecture](architecture.md#owners)). They cost 24 bytes and a dispatch on each end, and no lock can stay taken because of an early return.

**Change when** Nitpick has a way to run code at the end of a value ([N07](../research/findings.md#n07-a-type-cannot-say-what-happens-when-a-value-goes-away)). The types' interface stays the same.

## D07: Locks have levels, checked in every build

The [active list](../src/nucleus/lock_list.npk) records the highest level still held. Each acquisition compares against that number. A wrong level stops the kernel and reports both levels. Guards can end out of order, so releasing the highest level requires checking the other occupied entries. There are at most fourteen.

## D08: Interrupt handlers only wake threads

Everything that takes time runs in a thread. It costs a switch, about 1 µs, for each interrupt that finds the machine idle. Under load the driver polls, and there is no interrupt.

**Why.** Code that can be interrupted by a handler that takes the same locks is the hardest to get right. **Change if** measurements in [M16](steps/16-performance.md) show that the switch matters. Then the hottest paths get a second way.

## D09: Threads, not `async`

Kernel code waits by stopping its thread. The language's `async` allocates frames on the heap, which can't fail safely in a kernel yet, and one stack per thread is what debuggers and people understand.

## D10: Native drivers for standards, Linux's drivers for the rest

In this order: virtio, then NVMe, AHCI, xHCI with USB's classes, HD Audio, and common network cards. Each has a public specification. The network cards of two clouds and the devices of Hyper-V and VMware follow, because they are the only ones there. For everything else npkos runs Linux's own driver.

## D11: Linux's drivers run in processes, not in the kernel

Loading `.ko` files would need thousands of Linux's internal functions, with the exact memory layout of one build, and would put unchecked C code under the GPL into the kernel. The same drivers run unmodified in a process, with VFIO below and VDUSE above them, both Linux interfaces that are worth having in any case ([measurements](../research/2026-12-31-linux-drivers.md)). A device on a USB port comes through `/dev/bus/usb` instead, and the Linux in the process believes that it's plugged into another computer.

**Change if** a driver that many people need can't work this way. Then it goes into the virtual machine of D12.

## D12: Graphics cards run in a virtual machine at first

A small Linux gets the card, and programs reach it through virtio-gpu with native contexts, which Mesa has. This needs `/dev/kvm`, which QEMU and many other programs want as well.

This is the decision with the least evidence. [M15.16](steps/15-screen-and-sound.md) tries it on Linux alone, and can overturn it before anything is built on it.

**NVIDIA.** Mesa has native contexts for cards of AMD, Intel and some others, not for NVIDIA's own driver. What could work is Vulkan over [Venus](https://docs.mesa3d.org/drivers/venus.html): Mesa names this driver, from version 570.86 on, among those that can be on the other side. With the driver inside of a virtual machine, as here, nobody has tried it. CUDA won't work. Until then such a card shows the firmware's picture, drawn by the processor.

**Change when** M15.16 says so, or somebody writes a native driver. AMD and Intel publish the documents.

## D13: The network stack is native

Linux's stack could run as a library, too, and was fast enough in the experiment. But sockets are used by every program, the stack is a good test for Nitpick, and a parser of packets is exactly the code that should be checked by a compiler.

## D14: ext4 is the first real file system

It is what distributions install, its layout is documented, and `e2fsck` and `debugfs` can judge the result. FAT follows for the EFI partition. Btrfs, XFS and others can run in a process, as Linux's own code behind FUSE.

## D15: No text format for settings, no build options

There is one kernel. It finds out what the processor and the machine can do and uses it. The command line changes what must be changed at boot. Test kernels are other root modules of the same code. Each combination of options would be a kernel that nobody tested.

## D16: The interface is described once, and a C compiler checks it

Structures and constants of Linux's interface are in `abi/*.toml`. A script writes the Nitpick code. CI compiles the same descriptions in C and compares them with the headers of the system. Numbers copied by hand are wrong sooner or later, and the mistakes are hard to find.

## D17: Frames of programs are counted, without shadow objects

After `fork` a frame has two owners, and a write to a frame with more than one owner makes a copy. BSD's chains of shadow objects do the same with more structure and get long. Finding all page tables that show a frame is only needed for file pages at first, and those know their mappings.

Swapping, huge pages and broken memory need the way from a program's frame to its page tables as well. [M10.13](steps/10-storage.md) builds it once for all three, and decides how.

## D18: Published values instead of read-copy-update everywhere

A table that is read all the time is one value that is replaced as a whole. The reader's guard is a type, so the compiler refuses to use what it protects afterwards. Linux's RCU is more general, and correct use of it depends on people.

## D19: Classic BPF early, extended BPF late

`seccomp` and socket filters need classic BPF, a tiny language that is easy to check. runc needs extended BPF to limit devices in containers. That one gets an interpreter with a checker in [M14.10](steps/14-containers.md), and no compiler to machine code.

## D20: `io_uring` waits

Programs that use it fall back when the call answers `ENOSYS`. It touches nearly every part of the kernel and has had many security holes. It comes in [M16.9](steps/16-performance.md), when all operations behind it are stable.

## D21: Tests compare with Linux

A test program for the interface runs on Linux and on npkos, and both outputs must be the same. So Linux itself is the specification, and a wrong assumption of ours can't hide in the test.

## D22: Emulation in CI, KVM and real machines by hand

The runners of CI have no KVM that we could rely on. QEMU's emulated processor finds nearly all mistakes. Speed, timing and real devices are tested on a developer's machine, and the results are recorded with the machine and the date.

## D23: The kernel's own words for time are nanoseconds since boot

[Instant](../src/formats/clock.npk) holds unsigned 64-bit nanoseconds, enough for about 584 years. Every value is finite. A delay that would overflow must fail, and waits without a deadline need a separate representation. [Wall time](architecture.md#civil-time) adds an offset in signed seconds and nanoseconds. A wall clock adjustment leaves every monotonic deadline intact. The Linux interface will convert to units such as `jiffies` in `/proc` and the fields of `timespec`.

## D24: The page size is 4 KiB, huge pages are an improvement

Programs can rely on 4 KiB, and many do. Larger pages come in [M16](steps/16-performance.md), for the window from the beginning.

## D25: Names are bytes

A file's name on Linux is any bytes but `/` and zero. The kernel keeps names in the type `Name`, which is not text, compares them byte by byte, and never decodes them. Only the case-insensitive folders of ext4 would need more, and those are refused.

## D26: The time a processor's flaws cost is paid only where they exist

Meltdown, MDS and their relatives need work at each entry into the kernel on processors that have them. npkos asks the processor, does what it needs, and says so in `/sys/devices/system/cpu/vulnerabilities`. Until [M17.4](steps/17-security.md), M17.6 and M17.15 none of this is there, and the README says that npkos doesn't protect against them. So [M17.14](steps/17-security.md) comes before containers and browsers are promised to anybody.

## D27: What a distribution brings is not part of npkos

Alpine and Debian are test input. They are downloaded by a script, checked by their hashes, and never committed. The system that npkos will ship has programs in Nitpick where they exist, and names what it takes from others, with their licenses.

## D28: Pure parts come from Nitpick's other projects where they exist

Unpackers, terminal screens, cryptography and fonts are needed elsewhere, too. If another Apache-licensed project in Nitpick has one that is pure (no `sys`, no raw memory, limits for its input, no trap on broken data), npkos uses it: a commit named in `.github/ci/pins.env`, fetched by `scripts/toolchain.sh`, and held to the same rules by `check-repo.py`. Nothing is copied into this repository.

**Why.** Two versions of the same parser are twice the mistakes, and using each other's libraries is a good test for both. What is missing goes to the other project as an issue, since other repositories are read-only from here.

**Known so far.** [npkcompress](https://github.com/shaglama/npkcompress) unpacks DEFLATE, Zstandard and LZ4, with limits. In December 2026, 3 of its 24 files use `sys` or raw memory, so not all of it fits yet. [nitty](https://github.com/shaglama/nitty) has a parser and a grid for terminals.

## D29: Each version shows something

Version 0.1 comes when a shell runs in QEMU, not when everything is done, and two previews come before it. Each later one adds something that people can see: `ssh`, a laptop that starts, containers, Wi-Fi, a desktop. [The table of versions](README.md#versions) names the cards that a version needs, and `scripts/roadmap.py next` offers those of the nearest version first.

**Why.** People who try it find mistakes that no test has. Real computers find others than QEMU, so they come as soon as there is a text on the screen, long before the disks are done. And a project of several years needs something to be glad about in between.

**Instead of** finishing one milestone after the other: ten milestones would pass before anybody else could use anything.
