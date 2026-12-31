# How npkos will be built

This is the design that the [cards](README.md) follow. It describes the goal, not today's code. Where a card finds out better, it changes this page in the same pull request. The reasons are in [decisions.md](decisions.md), and the code patterns in [patterns.md](patterns.md).

- [Layers](#layers)
- [Address space](#address-space)
- [Memory](#memory)
- [Owners](#owners)
- [Locks](#locks)
- [Threads, interrupts and waiting](#threads-interrupts-and-waiting)
- [Errors and numbers](#errors-and-numbers)
- [From a program's call to an answer](#from-a-programs-call-to-an-answer)
- [Processes](#processes)
- [Files](#files)
- [Network](#network)
- [Devices and drivers](#devices-and-drivers)
- [Where npkos differs from Linux](#where-npkos-differs-from-linux)

## Layers

npkos is one program in one address space, like Linux. What is different is how little of it can break memory.

| | May | Who checks |
| :--- | :--- | :--- |
| `src/floor/` | everything: assembly and LLVM IR | people, and tests at every level |
| `src/nucleus/` | raw pointers and the machine's operations | people, and proofs where possible |
| `src/formats/`, `src/structures/` | work on what it is given; imports nothing from the nucleus | the compiler, and tests and a fuzzer on the host |
| `src/kernel/`, `src/linux/`, `src/files/`, `src/net/`, `src/drivers/` | only what the nucleus offers | the compiler and `scripts/check-repo.py` |

The rule for the nucleus: **whatever safe code does with it, memory stays intact.** Safe code may call its functions in any order, with any numbers, from any thread. A function that needs a promise from its caller does not belong in its public part.

- `src/formats/` has everything that takes bytes from outside apart: executables, file systems, packets, tables of the firmware, descriptors of devices. These are the classic places for holes. Here they are ordinary functions from a slice to a value, so they run in tests on the host, millions of times per minute.
- `src/structures/` has containers: trees, tables, bitmaps. They hold their parts in lists and point with numbers, so they need no raw memory either.
- `src/kernel/` has what is npkos's own: threads, time, processes, the log. `src/linux/` translates: system calls, structures, `/proc`, `ioctl` numbers. Code in `src/kernel/` doesn't know how Linux numbers things.

## Address space

Four levels of page tables, 48-bit addresses. Every program has the lower half to itself, as on Linux.

| From | Size | What |
| :--- | --: | :--- |
| `0x0000000000000000` | 128 TiB − 4 KiB | the program |
| `0xffff800000000000` | 64 TiB | **the window**: all physical memory, in one piece |
| `0xffffc00000000000` | 32 TiB | **areas**: stacks with a guard page below, registers of devices, big tables |
| `0xffffe00000000000` | 1 TiB | the frame table |
| `0xffffffff80000000` | 2 GiB | the kernel's image |

- The window is writable and never executable. Memory that isn't RAM is not in it.
- The image: code is read and run, constants are only read, data is read and written. Nothing is writable and executable.
- The upper half is the same in all address spaces: the 256 upper entries of the root table are filled at boot and never change.
- The kernel touches a program's memory only through the copy functions, with SMAP on where the processor has it.
- Five levels of page tables come with [M18.13](steps/18-real-machines.md), if a machine needs them.

## Memory

**Frames.** A frame is 4 KiB of physical memory. The frame table has a record of 32 bytes for each: a count of owners, the kind, the order or class, flags, and two words whose meaning depends on the kind. A buddy allocator hands out blocks of 2⁰ to 2¹⁰ frames, from two zones: below 4 GiB, for devices that can't reach further, and the rest.

| Kind | Who owns it |
| :--- | :--- |
| `reserved` | nobody: the firmware, the kernel's image, holes |
| `free` | the buddy allocator, or a processor's small stock |
| `page` | one owner in the kernel, a `Page` |
| `blocks`, `cells`, `tokens`, `locks` | the heap: a slab of equal blocks. The kind says what it means to give one back |
| `large` | the heap: one block of more than 4 KiB |
| `table` | a page table |
| `program` | as many owners as page tables show it: memory of programs |
| `cached` | a file's pages in memory, and the page tables that show them |
| `tail` | the frame in front of it |

**The heap** has slabs with blocks of 32, 48, 64, 96, 128, 192, 256, 384, 512, 768, 1,024, 1,360, 2,048 and 4,096 bytes. Above that a block is a power of two of frames, up to 4 MiB. A bitmap in the slab's record says which blocks are taken, so giving a block back twice is found at once. Ordinary memory, shared objects, tokens (for areas, ports, interrupts and other rare things) and the lists of held locks are in slabs of different kinds, so the address alone tells what is being given back.

**Running out.** A trap in the middle of the kernel is no answer to a user who asks for too much.

1. Whatever has a size that a user chooses goes through functions that can refuse: `Bytes`, `Table<T>` and pages. They answer `ENOMEM`.
2. Everything small, which the compiler allocates by itself, never fails. Each processor keeps a reserve for it. The reserve is filled again before each system call and each page fault, where waiting is allowed, and that is where memory is reclaimed or a program is killed.
3. If the reserve is empty anyway, the kernel stops with `HeapOom`. That is a mistake in the size of the reserve, and a test looks for it.

## Owners

Nitpick frees the text of a `string` that goes away, on every way out of a block, by calling `npk_dalloc`. The floor gives this call to the nucleus. So a **hold** is a string whose text is the thing that is held, and the nucleus finds out from the address what it has to give back: a block, a shared object, a page or a lock. [The research note](../research/2026-12-31-a-kernel-in-nitpick.md#owners-that-give-something-back) has the idea and what the compiler refuses.

| Type | Is | Goes into |
| :--- | :--- | :--- |
| `Lock<T>` | a `T` that only the holder of the lock can reach | fields |
| `Held<T>` | the right to use it until the end of the block | locals |
| `Kept<T>` | one of the owners of a shared `T` | fields and lists |
| `Ref<T>` | the same; only through this one is the `T` reached | locals and parameters |
| `Page` | one frame, or 2ⁿ, that only this value owns | anywhere |

**The end of an object.** The last owner may go away while a lock is held or in an interrupt, where not everything is allowed. So a dying object goes on a list of the processor, and is taken apart as soon as no spin lock is held. If something has to be *done* at the end, such as sending a last packet, the object has an `Ending`: a job that then runs in a thread that can wait, and for a program's thread before it goes back to its program.

Rules that `scripts/check-repo.py` enforces, because the compiler can't:

- A type with `impl:X:Shared` has only `fixed` fields, atomics and locks. Everything that changes is behind a lock.
- The accessor of a shared type is one line of a fixed form. That line is the only use of `#wild_ptr` outside of the nucleus.
- A local of type `Ref` or `Held` is never assigned a second time.

Rules that a reviewer has to know:

- Two objects that own each other never go away. So ownership has a direction: a process owns its threads, a thread has only the *number* of its process, and looks it up. The table below says who may own whom.
- `dyn` values and enums with a payload live behind a `Kept`, not directly in a type with a lock.

```text
Kernel ─ owns ─ all tables
Process → its address space, its open files, its working directory, its signal handlers
OpenFile → Node → FileSystem → Mount's source (a Disk)
Mapping (in an address space) → Node or a shared memory object
Socket → its Protocol's state; a route or a name is looked up, not owned
Device → its driver's state → its registers, its interrupts, its DMA memory
```

## Locks

Two kinds. A **spin lock**, `Lock<T>`, is for a few hundred instructions without waiting. A **sleeping lock**, `SleepLock<T>`, may be held while the thread waits for a disk.

Every lock has a level, and a thread takes locks only in rising order. This is checked each time, in every build. It costs one comparison, and makes a deadlock between locks impossible.

| Levels | What | Rules |
| :--- | :--- | :--- |
| 1 to 999 | sleeping locks | may be held while waiting; never taken while a spin lock is held |
| 1000 to 4999 | spin locks | the thread is not interrupted by others while it holds one |
| 5000 to 9999 | spin locks that interrupt handlers use | interrupts are off while one is held |

The levels are constants in `src/kernel/levels.npk`, with gaps of ten. Taking a level below 5000 in an interrupt handler stops the kernel. Two locks of one level, such as the directories of a `rename`, are taken together by `lock_two`, which sorts them by address.

The guards end with their block, in the reverse order. A thread that fails in the middle gives everything back.

**Read much, written rarely.** Tables like mounts, routes and the names of devices are values that never change once they are published. A writer makes a new one and replaces the old one. A reader takes the current one without a lock (`Published<T>`, [M4.10](steps/04-all-processors.md)).

## Threads, interrupts and waiting

- **Threads** have a stack of 32 KiB, and below it 8 KiB for code without a stack check and a guard page. A thread can be interrupted by another one whenever it holds no spin lock.
- **Interrupts** run on a stack of their own, one per processor, with interrupts off. A handler does the least possible: it quiets the device, and wakes a thread. The real work is in **interrupt threads**, which can take any lock and can wait.
- **Double faults, NMIs and machine checks** have their own stacks.
- **Waiting**: a thread puts itself on a `Waiters` list, looks at the condition again, and sleeps. So no wake-up is lost. Waiting can end by a wake-up, a deadline, or a signal, and the caller learns which.
- **Deferred work** goes to threads of the kernel. Their functions are objects with a trait, `Job`, because Nitpick has no closures.
- **The scheduler** shares time fairly, by the published EEVDF algorithm, one queue per processor. Linux's real-time classes come before it.

There is no `async` in the kernel. Its frames come from the heap, and a stack per thread is simpler to reason about.

## Errors and numbers

- Errors that a program can see are named as in the manual pages: `ENOENT`, `EINVAL`. They are declared in one file, and code of any layer above the nucleus uses them directly. One function turns an error into its number.
- A failed check of the compiler is a mistake in the kernel, and stops it. So **nothing that comes from outside may reach a check that stops**: no index, no addition, no shift, no conversion.
- Numbers from programs, devices and disks have their own types. They can't be used in arithmetic by accident:
  - `Arg` is an argument of a system call. It turns into something useful by a function that can refuse: `arg_fd`, `arg_size`, `arg_address`, `arg_flags`.
  - Sizes and offsets are added and multiplied as `tbb64`. An overflow makes the result `ERR`, and one check at the end answers `EOVERFLOW` or `EINVAL`.
  - Bytes from disks and devices are read with functions of `src/formats/` that fail when they reach the end.

## From a program's call to an answer

1. `syscall_entry` in the floor switches to the thread's kernel stack and saves the registers in the order of Linux's `user_regs_struct`, so that signals, `ptrace` and core files can use them as they are.
2. `linux_call` fills the memory reserve, then finds the call's function by number: one `pick` over all 385 numbers, which becomes one jump.
3. The function gets the thread and up to six `Arg`s. It converts them, does its work with functions of `src/kernel/`, `src/files/` or `src/net/`, and returns a number or fails.
4. On the way out: a signal is delivered, another thread runs if it is time, and the registers go back. Tracers and `seccomp` look in at the beginning and at the end.

Structures are described in `abi/*.toml` and turned into Nitpick by a script. CI compiles the same descriptions as C against the system's own headers, and compares each size, offset and constant. Padding has a name and is written as zero, so no byte of the kernel leaks out.

A call that npkos doesn't have answers `ENOSYS`, and is logged once for each program. [syscalls.tsv](syscalls.tsv) says for each one of the 385 when it comes, or why it won't.

## Processes

Linux's `clone` can share almost anything between two threads. So the unit is the thread, and everything that can be shared is an object of its own:

| Object | Shared with |
| :--- | :--- |
| `Space`: the address space | `CLONE_VM` |
| `Files`: the table of open files | `CLONE_FILES` |
| `Where`: working directory, root, umask | `CLONE_FS` |
| `Handlers`: what signals do | `CLONE_SIGHAND` |
| `Process`: the group of threads, its number, its parent, its timers and limits | `CLONE_THREAD` |
| `Credentials` | always; they are replaced, never changed |
| `Namespaces` | always; replaced, never changed |

**An address space** is a sorted table of mappings and a tree of page tables. A mapping says which addresses, which rights, and what is behind them: nothing yet (`Anonymous`), a file, a shared object, or a device. A page fault finds the mapping, gets the frame and enters it. After `fork`, both sides see the same frames without the right to write, and the first writer gets a copy.

## Files

| Object | Is |
| :--- | :--- |
| `FileSystem` | one mounted file system: ext4 on a disk, a tmpfs, `/proc` |
| `Node` | a file, a directory, a device: what Linux calls an inode |
| `Name` | one component of a path, up to 255 bytes, which need not be text |
| Name cache | (directory, name) → node, or "not there" |
| `Mounts` | which file system is on top of which directory; one tree per mount namespace, published, not locked |
| `OpenFile` | what `open` makes: a node, a position, flags. Several descriptors can share it |
| `Files` | descriptor numbers → open files |
| File cache | the frames that hold a file's data, by page number |

A file system is an implementation of the trait `NodeOps`. The common code does everything that is the same for all: walking paths, permissions, locks, the caches, limits. So a file system gets only calls that make sense, with the right locks held.

Reading a file copies from its cache. Mapping a file shows the same frames to the program. So both always agree.

## Network

The native stack goes from the interface to the socket: Ethernet, ARP, IPv4 and IPv6 with their helpers, UDP, TCP, Unix sockets and netlink. A packet is one owner of one buffer that moves from hand to hand, with no copying in between. Parsers and the TCP state machine are pure functions, without locks or clocks, so that tests can send them any packet at any time.

Interfaces, addresses and routes are changed by netlink, so that Linux's `ip`, `systemd-networkd` and `NetworkManager` work.

## Devices and drivers

A driver in Nitpick is safe code. The nucleus gives it, for one device that it has claimed:

- **`Registers`**, a window onto the device's registers. Every access is checked against its end, and is a real access that the compiler can't drop.
- **`DmaMemory`**, memory that the device can reach. The kernel reads and writes it only by copying, because the device may change it at any time.
- **`Interrupt`**, which wakes a thread of the driver.

The device can only reach memory that it was given, wherever the machine has an IOMMU. So even a wrong driver, or a hostile device, can't overwrite the kernel. All three are given back when the driver lets go of them, after the device has been stopped.

Three ways to get a driver, in the order in which npkos prefers them:

1. **Native**, in the kernel: for virtio and for classes of devices with a public standard, then for the most common network cards.
2. **Linux's own, unmodified**, in a process. Linux runs as a library, drives one device through VFIO, and offers it back as a virtio device through VDUSE. Wi-Fi is the main use.
3. **Linux's own, in a virtual machine**: graphics cards, with `/dev/kvm` and VFIO.

What is above a driver doesn't notice which of the three it is. [The research note](../research/2026-12-31-linux-drivers.md) has the measurements and the reasons.

## Where npkos differs from Linux

A program shouldn't notice any of these, or gets the answer that Linux gives when the feature is not configured:

- No loadable modules, no `/dev/mem`, no `/dev/port`, no `/proc/kcore`, no `kexec` at first.
- Programs for 32-bit x86 are refused until [M20.7](steps/20-second-architecture.md).
- A kernel mistake always stops the machine. There is no "oops" that kills one process and goes on.
- `uname -r` says `6.18.0-npkos`. The table of system calls is that of Linux 7.0.
