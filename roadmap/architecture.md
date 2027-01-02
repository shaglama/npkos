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
- `src/structures/` holds bit sets, ID tables, trees, hash tables and queues. They use lists and indices, so they need no raw memory either.
- `src/kernel/` has what is npkos's own: threads, time, processes, the log. `src/linux/` translates: system calls, structures, `/proc`, `ioctl` numbers. Code in `src/kernel/` doesn't know how Linux numbers things.

## Address space

Four levels of page tables, 48-bit addresses. Every program has the lower half to itself, as on Linux.

| From | Size | What |
| :--- | --: | :--- |
| `0x0000000000000000` | 128 TiB − 4 KiB | the program |
| `0xffff800000000000` | 64 TiB | **the window** for RAM at a fixed offset from its physical address |
| `0xffffc00000000000` | 32 TiB | **areas** with guards at both ends for stacks, device registers and big tables |
| `0xffffe00000000000` | 1 TiB | the frame table, and behind it a second one with the group that each frame counts for ([M14.7](steps/14-containers.md)) |
| `0xffffffff80000000` | 2 GiB | the kernel's image |

- The window never permits execution. Code and constants have read-only aliases there. Other eligible RAM is writable. Firmware ranges and holes stay unmapped. The allocator sees only whole, free frames within the physical address width and the 16 TiB limit.
- The image: code is read and run, constants are only read, data is read and written. Nothing is writable and executable.
- The upper half is the same in all address spaces: the 256 upper entries of the root table are filled at boot and never change.
- There is one exception. On a processor with the flaw Meltdown, a program runs with a second root table, in which the kernel is missing but for the way in. Each entry begins there on a small stack and changes to the first one ([M17.4](steps/17-security.md)).
- The kernel touches a program's memory only through the copy and atomic word functions. [M5.18](steps/05-first-programs.md#m518-smap-and-the-access-flag) turns on SMAP when the processor table permits it.
- Five levels of page tables come with [M18.15](steps/18-real-machines.md), if a machine needs them.

PVH loads the first segment at 1 MiB. The [placement model](patterns.md#placing-the-kernel) keeps the linked addresses fixed. In the [loader test](patterns.md#running-the-copy), a 64-bit handoff moves execution to 9 MiB plus one page. The physical section boundaries move by the same amount. The window protects the new physical range. A large page requires alignment at both addresses.

[The kernel root](../src/nucleus/tables.npk) has 256 permanent upper children and an empty lower half. The RAM window includes whole pages of available and occupied RAM below the address ceiling, including the tables themselves and the module payloads. A single firmware byte leaves the whole frame unmapped. The window uses the largest supported leaf that fits without crossing a change of use or permissions. The boot entry segment has only a read-only, non-executable window mapping. The high image begins at the start of the regular text segment.

The boot processor checks the current tables for global translations and verifies both mappings of the image. It loads the kernel root once, keeps write protection and NX enabled, and sets SMEP and UMIP when the processor table permits them. Allocation and table walks share a guard with this switch. They use identity addresses for early grants below 1 GiB and the RAM window afterwards. PVH reserves its three original tables. The handoff test also reserves its nine temporary tables and keeps all the loader storage out of the free runs.

[Page attributes](../src/nucleus/pat.npk) are set before that switch. Only the boot processor runs. All existing leaves select entry zero. On a processor with PAT the first four entries become write-back, write-combining, uncached and uncached. The other four keep their original values. The [floor](../src/floor/x86_64/pat.asm) flushes caches and translations around the update, including global translations. Readback must match before the new selectors become available.

Without PAT the kernel requests write-back with both cache bits clear and uncached with both set. Write-combining is unavailable. Hiding PAT with `clearcpuid=pat` assumes the loader left entries zero and three compatible with their reset values. The kernel leaves the register untouched in that case. Memory type range registers also affect the resulting type. See [Intel SDM volume 3A](https://cdrdv2-public.intel.com/843856/253668-sdm-vol-3a-dec-24.pdf), sections 13.5.2 and 13.12.

[Private roots](../src/nucleus/edits.npk) copy the 256 upper entries and own their lower tables. On a private root the editor accepts only page-aligned addresses below the last page of the lower half. It can allocate a zeroed page or accept a loan of program memory. The caller keeps borrowed memory until the mappings and pending batches are gone. Bit 9 in an ordinary leaf marks an owned page. The editor accepts readable pages with the same cache policy as the window and forbids simultaneous write and execute permission. The boot CPU can switch to one private tree with interrupts masked. It flushes global translations before leaving this interval.

A program root further requires the user bit on every lower leaf. It finishes invalidations at each live edit. With interrupts masked, the floor clears the per-processor permission to copy before changing roots and sets it only after installing a program root. This excludes low supervisor mappings in ordinary private roots and the identity map during bootstrap.

[Program copies](../src/nucleus/program_memory.npk) check the start and length without adding them. The [floor](../src/floor/x86_64/copy.asm) transfers bytes forward. For a page fault at either repeat instruction, the saved source or destination on the program side must equal CR2 and the fault code must agree with that access. The interrupted RCX gives the residual. Faults elsewhere continue to the usual trap handler. The immediate operations never bring in a page.

[Atomic word operations](patterns.md#an-atomic-program-word) access one aligned [futex word](https://man7.org/linux/man-pages/man2/futex.2.html). A single [aligned load](https://www.intel.com/content/dam/support/us/en/documents/processors/pentium4/sb/25366821.pdf#page=273) reads it. [LOCK CMPXCHG](https://intel.github.io/SDM/instruction/CMPXCHG.html) requires write permission even on a mismatch. Only these two operations can touch program memory under a spin lock. Their [fault exits](../research/2027-01-01-atomic-words.md) leave page resolution to the caller after unlocking.

Before enabling SMAP, the boot CPU patches six aligned eight-byte words while the bootstrap mappings still permit writes. [STAC](https://intel.github.io/SDM/instruction/STAC.html) and [CLAC](https://intel.github.io/SDM/instruction/CLAC.html) bracket each repeat and each atomic access. The two repeats and the load each occupy one patch word with their flag instructions. The locked exchange needs two words. The remaining patch clears AC at [trap entry](../src/floor/x86_64/entry.asm). A serializing CPUID follows the stores. The original instructions work both before activation and with SMAP absent or masked. The copy sites use three-byte nops and the entry clears AC through a temporary flags word. The hardware frame keeps its own flags through a timer switch. The fault return resumes at the clear, even for an empty prefix.

[Guarded areas](../src/nucleus/areas.npk) occupy 16 regions of 2 TiB each. Slot sizes double from 16 KiB to 512 MiB. The first page, the page after the last payload page and all remaining pages of the slot stay unmapped. Only the boot CPU edits the shared area directories, with the kernel root active and the table-walk guard held. RAM leaves are writable, non-executable, supervisor and global. Removal stops at the permanent upper child. A device reservation can also hold a slot empty.

[External pages](../src/nucleus/external.npk) carry bit 10 in place of the ownership bit. The area records both the page count and the exact byte range. Only those bytes may be used. Under the table guard the allocator checks the physical pages against every live external mapping. Even disjoint byte ranges on one page must agree on cache policy. The entry stays visible to the allocator until removal and invalidation finish.

On Q35 the only device range admitted today is the first four pages of the Bochs display framebuffer at PCI 00:03.0. The nucleus checks the device and BAR before checking the complete memory map. It accepts uncached or, with PAT, write-combining. The BIOS search window and validated SeaBIOS table storage keep the bootstrap write-back selector. [Firmware reads](../src/nucleus/firmware.npk) create a read-only, non-executable area for one copy. Neither device nor firmware frames enter the buddy lists.

The [ACPI reader](../src/kernel/firmware.npk) uses these copies in the area test kernel. It checks the 20-byte legacy pointer before asking for an extended length. The [directory parser](../src/formats/acpi.npk) keeps 64-bit addresses intact, including when the nucleus cannot map them. A bad pointer checksum stops discovery at that address. A bad description table checksum produces a warning. Signature and extent checks still apply to the complete copy. See the [Q35 fixtures](../research/2027-01-01-acpi.md).

The [MADT decoder](../src/formats/madt.npk) keeps firmware order and full processor IDs. Only enabled and online-capable slots participate in identity checks. A disabled slot can repeat an ID. The local APIC address override applies to the whole table. Global interrupt bases describe where each I/O controller starts. Its last input must come from a register read after the nucleus admits the device.

The [platform reader](../src/formats/platform.npk) checks each register bank and PCI configuration range against the processor's physical address width or the 16-bit port space. Each ECAM range starts at the first bus actually described. A conflict invalidates the entire allocation list. The timer and console remain independent. The area test kernel uses the descriptions only for comparison.

The [locality decoder](../src/formats/locality.npk) joins SRAT to enabled MADT processors by APIC ID. Every enabled CPU needs exactly one record. Memory affinities describe disjoint intervals within the physical address width. They cannot add usable RAM. An absent or invalid SRAT selects one domain. An unusable SLIT leaves valid affinities intact. Distances are directional and need no symmetry.

Each class has 64 chains of live descriptors indexed by slot number and a free list. One release puts the slot number into a ring and makes the number displaced from the ring eligible for reuse. The last 256 releases per class stay in the image even when an empty class returns its descriptor frames. A generation shared across classes distinguishes successive owners of the same address. Looking up an interior byte gives only the extent and purpose.

Each page table records its number of present entries in the first kind-specific word of its [frame record](../src/nucleus/buddy.npk). The boot processor counts after the last early grant. An edit builds any new levels before attaching them. A removal detaches empty tables into a batch, stopping at the first surviving sibling. Completion reclaims those tables and detached owned pages immediately on an inactive root.

[Live edits](steps/02-memory.md#m26-changing-page-tables) collect replacements, removals and permission changes in a batch on the active root. Invalidate each address with `INVLPG` or flush a full batch by toggling `CR4.PGE`. Reclaim frames only after the entire batch finishes. A large-page split clears the old entry and flushes before installing the new page size. Only the boot CPU can use these mappings today.

## Memory

**At entry.** Under PVH the boot processor maps the first GiB at zero and at the base of the image. Before `main`, [the PVH handoff](../src/nucleus/boot.npk) copies the loader's metadata and command lines into the image. The [boot record](../src/formats/handoff.npk) keeps the copied entry and module counts separate from the original physical extents used for reservations. A high module has a descriptor at boot and becomes readable when its payload is mapped. The [EFI path](../src/nucleus/efi_start.npk) publishes the same record from the accepted firmware map.

**Firmware entry.** The [x64 EFI application](../src/floor/x86_64/efi/start.asm) has its own Win64 entry and a read-only copy of the kernel ELF. The [host checker](../src/formats/pe.npk) derives file and memory ranges independently. Only code can execute. The writable section starts with the only pointer subject to base relocation. The remaining space starts zeroed and holds the command, its span and the firmware records. The image also carries [SBAT metadata](https://github.com/rhboot/shim/blob/main/SBAT.md). It is unsigned.

The entry uses [Loaded Image](https://uefi.org/specs/UEFI/2.11/09_Protocols_EFI_Loaded_Image.html) to bound the data it can read. It checks the relocated word against the executing address and asks [boot services](https://uefi.org/specs/UEFI/2.11/07_Services_Boot_Services.html) for a CRC32 of the kernel. The checksum catches accidental changes. It supplies no authentication. Failures can return to the caller only before the first exit attempt. A successful exit transfers control to the kernel.

**EFI command.** Loaded Image describes caller-owned binary data. The entry accepts an even byte count up to 4,098 and copies it into the loaded application before publishing a span. The loader must keep the application reserved until the last use of those bytes. The [decoder](../src/formats/efi_options.npk) interprets them as UTF-16LE and fills one UTF-8 command slot. The kernel decodes the saved copy before publishing the EFI boot record.

**EFI tables.** The entry uses [LocateProtocol](https://uefi.org/specs/UEFI/2.11/07_Services_Boot_Services.html) for the first graphics output and copies its current mode without changing it. It saves the [system table](https://uefi.org/specs/UEFI/2.11/04_EFI_System_Table.html) and up to 256 configuration entries in the application. These copies need no separate firmware allocation. The [table reader](../src/formats/efi_tables.npk) checks the saved header and derives the system table span, ACPI address and optional linear framebuffer for the common record. It never follows a copied pointer. The kernel still has to verify the ACPI data through the firmware reader and authorize any device mapping independently.

**EFI initramfs.** The [loader](../src/floor/x86_64/efi/initrd.inc) requests at most 64 MiB of loader data below the initial 1 GiB mapping limit. This bounds the amount of low memory a firmware reply can claim. The [decoder](../src/formats/efi_initrd.npk) separates the complete page allocation from the exact bytes of an unnamed module. On an early return the entry frees the pages. During exit the workspace holds a copy of the record and the archive keeps its own allocation. Both stay reserved.

**Leaving boot services.** The [exit routine](../src/floor/x86_64/efi/exit.inc) takes a preallocated [workspace](../src/floor/x86_64/efi/exit_layout.inc) containing one page of records, a 128 KiB map buffer and a 64 KiB stack. It submits the key from the last successful map read and retries a stale key with a new map. It saves the accepted metadata only on success. After the first attempt even an error goes to the continuation on the new stack. The [test caller](../tests/boot/efi/exit.asm) can stop on this stack to report the complete state or continue into the kernel.

**EFI kernel placement.** Before reading the map the loader [stages the checked ELF](../src/floor/x86_64/efi/kernel.inc) in one run of loader data below 1 GiB. The kernel's own 64 KiB stack is in its zero fill. Fourteen pages after the rounded image hold a separate root, two branches and their leaf tables. The high branch maps the four loads at their linked addresses with 4 KiB leaves. The low branch omits the kernel and maps the EFI code read-only and executable. Other identity mappings are writable and non-executable. The [host](../scripts/efi_kernel.py) checks the inactive root against the ELF and the allocation against the accepted map. The [continuation](../src/floor/x86_64/efi/enter.inc) installs the SMAP instructions on supporting processors while the copy is still writable, clears global translations and loads the private root. The [64-bit entry](../src/floor/x86_64/boot.asm) uses the linked stack and derives the physical slide from CR3 and the linked end. It installs the kernel GDT and joins the PVH path at `high_start`. The [kernel check](../src/nucleus/efi_root.npk) reconstructs every temporary mapping in place before switching to the permanent root.

**Accepted EFI record.** After a successful exit the first 152 bytes of the workspace and the accepted descriptors describe the live handoff. The [reader](../src/formats/efi_boot.npk) checks the published key against the value supplied to the successful call. A key can be zero. The application, workspace, kernel with its tables, optional initramfs and any extra page must be disjoint and fully covered by the corresponding loader descriptors. The check uses the original descriptor types before [reservation](../src/formats/reservations.npk) combines several types as RAM candidates. The same live prefix keeps the ranges out of the free list and the BIOS search. The [host test](../tests/host/efi_boot_test.npk) repeats the kernel capture from guest RAM. The [entry tests](../scripts/efi_exit.py) independently check the free runs reported by the running kernel.

**EFI boot managers.** [GRUB EFI and systemd-boot](patterns.md#testing-efi-boot-managers) start the same PE entry on a temporary volume. The ordinary kernel retains the physical slide and temporary root. The host uses both to locate the live kernel before looking up its EFI record. Each guest's own accepted descriptors determine its expected free pages. A command line alone supplies no module.

**Real mode.** The [setup file](../scripts/setup_image.py) contains a four-sector prefix and the flat loads at 1 MiB. The jump at file offset 0x200 enters [16-bit setup](../src/floor/x86_64/setup/real.asm). It checks the workspace against conventional memory and the extended BIOS data area. The E820 buffer, previous continuation values, new zero page and stack all live within the first 16 KiB from the setup base. The command must lie above them. The final count stays zero until a complete map and the A20 check succeed. Setup masks the PICs and uses a flat GDT to enter the protected payload.

**Protected entries.** The first instruction of the flat payload replaces part of the Xen note. The [32-bit and 64-bit entries](../src/floor/x86_64/setup/entry.inc) clear the BSS and save the zero page before changing mappings. Long mode uses an in-image stack and GDT to enter compatibility mode, then disables paging. Both paths copy the command and use the fixed PVH bootstrap tables. The original page address selects the [setup reader](../src/nucleus/setup_start.npk) before main.

**Entry observation.** Each protected entry leaves its width in `setup_bits` after clearing the BSS. Only the host tests read this byte. The [GRUB tests](patterns.md#checking-the-grub-bios-entry) also inspect the real-mode workspace below the original page. The kernel validates both paths with the same signature and header checks.

**First allocations.** The [loader comparison](patterns.md#comparing-loader-handoffs) checks the physical reservations in bytes. It reconstructs the initial free runs for each guest, predicts the permanent root and all 256 upper directories in order, then checks the frame table backing and the frozen grants. The guarded stacks take pages later from the buddy allocator.

**Setup records.** In the [decoder](../src/formats/boot_params.npk) the zero page owns the inline E820 table. Each setup record, including a separate indirect payload, gets its own reservation. This prefix of the 73 reservation slots stays intact as the memory planner appends the common claims. The live protocol 2.12 path accepts direct records below 1 GiB. The host decoder also understands later indirect records.

**The physical map.** [The range resolver](../src/formats/memory_map.npk) keeps two answers. The byte map records the resolved firmware ranges and marks RAM occupied by the kernel and loader. A device mapper must check the entire requested range against the `claimed` flag, including memory above the address ceiling. The free list contains only whole available frames below the ceiling. If more than 512 runs survive, the longest win, with lower addresses first on ties. The result lists them in address order.

[Firmware map replay](patterns.md#replaying-a-firmware-memory-map) checks the resolver on the host before extra reservations. It preserves the raw inclusive endpoints until the Nitpick adapter can check the length. The label and physical provenance stay in the fixture. The kernel never reads sysfs.

[Boot reservations](../src/formats/reservations.npk) cover the first MiB, the whole image through the end of zero-filled storage, the loader's record, tables, command lines and module payloads. The exclusive ceiling starts at the smaller of the processor's address limit and 16 TiB. Each positive `mem=` before `--` can lower it. The image and every module must fit below the ceiling and lie entirely in RAM. [The nucleus](../src/nucleus/physical.npk) publishes the map once. Its free runs describe the starting state, before the first allocation.

**Early frames.** [The early allocator](../src/nucleus/early.npk) walks those runs alongside its own sorted records of physical addresses and purposes. It chooses the largest mapped gap that can supply the entire request. Alignment can leave free space on both sides. Adjacent grants for the same purpose share one record. Up to 2,048 records fit in the image. The allocator reserves a record before zeroing memory and returns only a physical address. The bootstrap mapping limits it to the first GiB until the window is ready.

**Frames.** Each 4 KiB frame of mapped RAM has a [32-byte record](../src/nucleus/buddy.npk). A bit per 256 MiB chunk says whether its 2 MiB of records exist. A hole inside a backed chunk has kind zero. Only the whole available runs retained by the physical map can become free. Once all backing and directory frames have been granted, the boot processor freezes early allocation and accounts for each grant before publishing the records.

The record holds an atomic owner count, an atomic kind, an order or class, flags, two words whose meaning depends on the kind, and two 32-bit links. The kind can change during a lookup. A mapped frame always has a nonzero kind.

[The buddy allocator](../src/nucleus/buddy.npk) keeps 11 doubly linked free lists per zone. A block begins on a multiple of its size, from 1 to 1,024 frames. Its head records the order. Every other frame has kind `tail`. An unrestricted request tries every usable order above 4 GiB before taking low memory. The allocator checks the entire proposed join before changing the lists. A single [spin lock](../src/nucleus/spin.npk) protects them with local interrupts masked.

These are the boot kinds and the kinds planned for later owners.

| Kind | Who owns it |
| :--- | :--- |
| `reserved` | the kernel image, loader data, mixed pages and omitted RAM |
| `free` | available to the allocator |
| `table` | a page table |
| `frame table` | permanent storage for the records |
| `allocated` | one block held by the nucleus |
| `page` | one kernel owner of an aligned block, either a `Page` or a `SharedPage` |
| `blocks`, `cells`, `tokens`, `locks` | the heap: a slab of equal blocks. The kind says what it means to give one back |
| `large` | the heap: one block of more than 4 KiB, whose frames lie in a row |
| `private page` | an owned leaf in a private root or kernel area, then its pending batch until invalidation finishes |
| `descriptors` | the live and free entries of one area size class |
| `program` | a loan from the page table test fixture today. Later, memory of programs with owners counted by mappings |
| `cached` | a file's pages in memory, and the page tables that show them |
| `tail` | the head of its block |

**The [slab allocator](../src/nucleus/slabs.npk)** divides one frame into blocks of 32, 48, 64, 96, 128, 192, 256, 384, 512, 768, 1,024, 1,360, 2,048 or 4,096 bytes. Each size has separate lists for ordinary blocks, shared cells, tokens and lists of held locks. A list contains every frame of that class with room for a block, including up to two empty frames.

The frame record's order byte selects the size, the flags count live blocks and two words hold the free bits. Only complete blocks have a bit. A return must name an occupied slot of the right kind at its exact start. Only the current owner can make that call. The address can be reused immediately.

**The [private heap](../src/nucleus/heap.npk)** uses ordinary slabs for requests through 4 KiB. Larger blocks use the smallest fitting run of 2ⁿ frames up to 4 MiB. The head has kind `large` and records the requested length. If the frames are scattered, the area registry holds the complete owner of a guarded allocation with purpose `Large`. Only the exact base of such an allocation is a heap block. Allocation, resizing and explicit heap returns on this path require the boot CPU with the kernel root active and outside interrupt context.

A resize validates the old block, takes the replacement and copies before releasing the original. Ordinary slabs clear the unused tail on allocation. Guarded areas start zeroed. This lets the heap copy through the old capacity when growing without exposing a previous owner's bytes. Run allocations have an exact length, so no run padding is copied.

The [compiler interface](../src/nucleus/runtime.npk) uses the same heap for manual storage and compiler-managed objects. A bad size traps with `HeapBadRequest`, an invalid block with `HeapBadHold` and exhaustion with `HeapOom`. The bare `poison` flag marks freed storage before reuse. The panic stack skips cleanup and stops on any attempt to allocate. It can report an error while the interrupted code holds the slab lock.

The [floor](../src/floor/x86_64/floor.ll) compares strings and builds borrowed headers without allocation. For concatenation, slicing and integer formatting the [toolchain](../scripts/toolchain.sh) extracts one function at a time from the pinned Nitpick runtime. Their only dependencies are the floor's byte copy, the kernel allocation and panic paths, and a constant that keeps the host quarantine disabled. A nonempty slice owns a copy. Use borrowed byte ranges to parse untrusted input.

**Running out.** [Normal boot](../src/npkos.npk) protects 1/256 of firmware RAM within the memory limit, rounded up to whole frames and bounded to 2–64 MiB. The [frame allocator](../src/nucleus/buddy.npk) counts both zones under one lock. Each ordinary grant must leave at least that many frames free. This includes frames for the tables and descriptors of a guarded area. Small compiler allocations through 4 KiB and shared cells can refill their slabs from the reserve. Exhausting even those frames stops the kernel with `HeapOom`.

[reserve_check](../src/nucleus/reserve.npk) returns `NoMemory` at or below the threshold. A successful check promises nothing about the next grant. To secure a particular allocation, `heap_keep` takes the actual block up front. Each thread context on the boot processor can hold one reservation. A second attempt in the same context fails while the first owner lives. Arming the owner lets the next compiler allocation in the same context take the block if its byte count matches. A mismatch ends the attempt. An interrupt cannot consume or disarm it. Cleanup returns any unused block, including on an error exit.

[Fallible lists](../src/nucleus/storage.npk) reserve the exact allocation the prelude will make, including its initial slot and its repeated doubling on growth. After `list_grow_try(@items, extra)` succeeds, `extra` further appends fit. A refusal leaves the count, capacity and elements alone. The list hides its address, so growing a block larger than one page requires the kernel root and a free table guard in case the source is a guarded area.

[Containers](patterns.md#growing-a-container) report the byte count for one block at a time. The [kernel test](../src/nucleus/container_probe.npk) reserves each block and checks that growth consumed it. The ID table waits for both the bit set and the slots before offering a new ID. A [ring](../src/structures/ring.npk) uses at most one block throughout its life. Insertions never grow these containers. If one needs more space it returns `Full` and leaves the owner with its caller.

`bytes_new` gives one owner a zeroed heap block of up to 4 MiB. The owner lends a mutable slice of exactly the requested length. A zero-length owner still holds a distinct block. The heap handles this request directly and checks the reserve before allocating.

The allocator cannot reclaim memory or wait for it yet. Sizes chosen by a program must go through operations that can report `ENOMEM`. Before system calls, user page faults and slab refills where waiting is allowed, threads will check the reserve and eventually be able to wait for reclaim or process exit. An interrupt handler or a caller holding a spin lock must never wait.

## Owners

A [hold](../src/nucleus/hold.npk) wraps one hidden Nitpick string. Its data pointer identifies a token, a guard entry, a page's head record, a byte block or a thread's heap reservation slot. Its length stores the same address with the top bit cleared. A capacity of one tells the compiler to call `npk_dalloc` when the owner goes away. Only the compiler's moves and cleanup and the nucleus's length read can use this representation. [The research note](../research/2026-12-31-a-kernel-in-nitpick.md#owners-that-give-something-back) explains why.

[The dispatcher](../src/nucleus/tokens.npk) sends addresses in the active lock list to [guard cleanup](../src/nucleus/unlock.npk). Guarded heap addresses go to the area registry. For RAM window addresses the dispatcher tries an ordinary heap return and then checks for a shared cell or an occupied token slot. A 32-byte token slot holds a thread's reservation. Its address must match the processor's active slot and its owner must match the active list. A 48-byte token slot holds an area token. The area token contains a kind, a reserved link and a ticket with the address, page count, length and serial. The registry keeps the whole area owner and the exact slot that can return it. The slab lock is free during unmapping. Only after invalidation may the token slot be reused.

An [owned page](../src/nucleus/page.npk) uses its first frame record as the token. Allocation marks the head with kind 15 and zeroes the entire block. No other allocation is needed. Cleanup verifies the record's alignment, range and sparse backing, then atomically changes the kind back to `allocated`. It can poison the block before returning it to the buddy lists. There is no extra mapping to invalidate.

A private slice borrows the page. Moving its owner into a `SharedPage` allows only checked copies through the door. The kernel samples each byte once. A multi-byte copy can contain bytes from different instants. Sharing leaves a single owner responsible for keeping the frames alive until all external access has ended. No program or device gets a mapping from this operation.

The [area registry](../src/nucleus/areas.npk) queues all compiler returns of area tokens and guarded heap allocations. A queued descriptor stays on its live chain and refuses another return. It also supplies a separate queue link, so no allocation is needed. The ordinary heap count includes pending guarded heap blocks until the drain.

[Cleanup](../src/nucleus/deferred.npk) runs immediately when the kernel root is active and the boot CPU is outside interrupts, spin locks and the table guard. Otherwise the last exit checks the queue. The outermost interrupt return still has the interrupt stack available. The last spin unlock checks for work before restoring IF. A drain detaches a whole list at once. An interruption can add more entries for the next pass without recursing.

Each full gather of eight pages shares a global flush. On [restoring the kernel root](../src/nucleus/edits.npk), the final gather must flush global mappings even for one page because the previous root may have private global translations. If cleanup still has to wait, the switch performs its own global flush. Detached frames can return after their own flush. The registry waits for the final flush before retiring descriptors or releasing token slots.

Only the test kernel creates area holds today. The nucleus provides locks and both kinds of spin guard. [`Kept` and `Ref`](../src/nucleus/ref.npk) share one [32-byte cell](../src/nucleus/cells.npk) per object. The queues and spin depth currently belong to the boot CPU. Non-maskable handlers cannot release owners.

| Type | Is | Goes into |
| :--- | :--- | :--- |
| `Lock<T>` | a `T` that only the holder of the lock can reach | fields |
| `Held<T>` | the right to use one protected value until the guard ends | locals |
| `HeldPair<T>` | the right to use both protected values until the guard ends | locals |
| `Kept<T>` | one of the owners of a shared `T` | fields and lists |
| `Ref<T>` | the same; only through this one is the `T` reached | locals and parameters |
| `Page` | exclusive access to 2ⁿ frames, with a borrowed slice | anywhere |
| `SharedPage` | the same ownership after switching to copy access | anywhere |

**The end of an object.** The last release reuses the atomic count as a link in the active lock list. A loop drains both the interrupted and device lists after the last guard, raw spin lock, interrupt and table walk. It masks interrupts while changing links and restores the caller's interrupt state for the actual drop. Dropping another owner extends the list. [M3.32](steps/03-threads-and-time.md#m332-memory-cleanup-by-a-worker) will hand interrupt cleanup to a kernel thread. A final action that can wait, such as sending a last packet, belongs in an `Ending` job on a thread that can sleep.

[The owner checks](steps/02-memory.md#m223-rules-for-owners-and-shared-types) run on all Nitpick sources, including the [shared object probes](../src/nucleus/shared/ref_probe.npk).

- A type with `impl:X:Shared` protects its fields with `fixed`, `atomic`, `Lock`, `SleepLock`, `Once` or `Published`. A `hidden dyn` field can receive method calls. The [checker](../scripts/sharing.py) follows the trait through named imports and applies the field rules to all its implementations.
- Each marked type has one private [typed accessor](patterns.md#a-shared-object) in its declaring module in the nucleus. It ties the pointer's lifetime to the reference it comes from.
- Assign local locks, guards and references only at declaration. The checker also refuses whole stores through explicitly typed pointers to shared types and direct calls to their accessors. See [N24](../research/findings.md#n24-replacing-a-reference-or-a-whole-shared-object) for the limits of these checks.

There are no single-thread exceptions today. A [job](../src/kernel/job.npk) moves into a shared wrapper. Its fields follow the same rules. A fixed pointer can still borrow the old stack. The [checker](../scripts/sharing.py) follows named structures and rejects pointers and slices in job fields. [N28](../research/findings.md#n28-moving-a-job-between-threads) explains why submission stays inside the nucleus.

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

[Boot](../src/nucleus/lock_context.npk) allocates two 512-byte lists from the lock slabs after the frame allocator starts. Each [list](../src/nucleus/lock_list.npk) has a 32-byte header and fifteen 32-byte entries. The header contains the occupied bits, highest level, saved interrupt flag and space for the pending owners in M2.11. The frame and slab allocators still use private [spin locks](../src/nucleus/spin.npk) independent of these lists.

[Entry](../src/floor/x86_64/entry.asm) saves the active list at `%gs:0x38` in RBX and selects the device list from `%gs:0x80` only on the first device interrupt. Nested device vectors and ordinary exceptions retain that list. The four dedicated fault stacks hide the active list until return. On the outer return the interrupted list becomes active again. [The return hook](../src/nucleus/trap.npk) checks that the departing list holds no locks, then handles queued releases on the interrupt stack. A fresh device interrupt there must select the device list again without resetting the stack.

A [spin lock](../src/nucleus/lock.npk), `Lock<T>`, is for a few hundred instructions without waiting. Each `lock_take` increments the CPU's preemption count at `%gs:0x20` before reading its list. Every build checks the requested [level](../src/kernel/levels.npk) against the highest level still held. The first interrupt-masking guard saves IF in the list header.

A [sleeping lock](../src/nucleus/sleep_lock.npk) stores the token of its current guard in an atomic word. `sleep_try` returns immediately on contention. [`sleep_take`](patterns.md#a-sleeping-guard) can park a worker. Up to thirteen sleeping guards can live in a thread's list. The remaining two entries let it hold the registry and ready queue guards together when waking another worker.

| Levels | What | Rules |
| :--- | :--- | :--- |
| 1 to 999 | sleeping locks | may be held while waiting; never taken while a spin lock is held |
| 1000 to 4999 | spin locks | prevent preemption and leave IF alone |
| 5000 to 8999 | spin locks that interrupt handlers use | interrupts are off while one is held, including the wait list at 8000 and the ready queue at 8500 |
| 9000 and up | heap, areas, holds, frames | interrupts are off. The slab lock can nest the frame lock for refill and reclamation. The frame lock is always last |

Every new guard requires a strictly higher level. Taking a level below 5000 in a device interrupt, taking a sixteenth lock or trying to lock on a dedicated fault stack stops the kernel. The report includes the highest level held and the level requested. Leave gaps of ten when assigning levels. A future `rename` can need four directory levels.

[Paired acquisition](steps/02-memory.md#m234-two-locks-at-the-same-level) takes two distinct locks at one level, such as two processors' queues. `lock_two(@a, @b)` checks that two slots are free before taking either word. It acquires in increasing address order to prevent two callers from waiting on each other. Only the second acquisition inside that call may match the current highest level. The single `HeldPair<T>` owns two holds and borrows both locks. Its accessors follow argument order, so `left_data` always gives access to `a`.

Each `Held<T>` owns a [hold](../src/nucleus/hold.npk) naming an entry. [Cleanup](../src/nucleus/unlock.npk) requires an occupied slot at its exact start in the current list. Guards can end in any order. If the top level ends, the occupied bits identify which levels to check for the new highest. The last interrupt-masking guard restores the original IF even if lower levels remain. The last spin guard on the processor lets pending area returns proceed. The [repository check](../scripts/check-repo.py) confines guards to the nucleus and compiler tests while [N21](../research/findings.md#n21-assigning-a-new-guard-while-its-data-is-borrowed) remains open.

Each `SleepHeld<T>` owns a separate kind of token. Its high three bits are `110`, followed by a 57-bit serial and a four-bit index into the acquiring thread's list. The boot processor issues serials with IF clear, even across group reuse. Access and release check the current list, entry level and exact token before following the word address. Release uses compare-and-exchange to replace the exact token with zero or the successor's ticket. A spin return cannot consume a sleeping entry. The sleeping guard itself holds no CPU pin.

A worker contending for a sleeping lock records its ticket and the word's address in its [stable scheduler record](../src/nucleus/switching.npk). Both borrowers keep the word alive. With IF clear on the boot processor, the worker can park before any owner can release the lock. A stop withdraws a pending ticket. If there are any contenders, cleanup scans at most 100 records. The smallest matching ticket is oldest because the serial occupies the bits above the slot number. The scheduler uses the address only for comparison ([N31](../research/findings.md#n31-passing-a-reconstructed-pointer-to-a-callback)).

Selection clears the address and keeps the ticket until resumption. No new caller can claim the word in between. An ordinary wake by key refuses a worker with a ticket. A stop after selection leaves the grant intact. When the outgoing owner holds a spin guard, cleanup links the grants by worker index. The last spin release detaches the chain before taking the ready queue guard. The selected worker verifies the word and fills its own list entry on resumption.

[`Once<T>`](patterns.md#initializing-once) uses one atomic word. Zero means empty, one means ready and any other value identifies the worker building the payload. The identity names a stable scheduler record and is only compared. A contender registers on the cell's list, then checks the identity again before sleeping. A change means it can retry immediately. If the same worker has already claimed a retry, that attempt will also wake the list.

Only the worker that changed zero to its identity may write the slot. It calls the maker without a spin guard. On error it restores zero. On success it stores the complete value before publishing one. Both outcomes wake all waiters. The [reader](../src/nucleus/once.npk) tests readiness with one acquire load. The ready state is permanent, so the borrow needs only the lifetime of the cell. The [IR check](../scripts/check-once.py) also rules out reading a whole cell to fetch its wait list.

**Read much, written rarely.** Tables like mounts, routes and the names of devices are values that never change once they are published. A writer makes a new one and replaces the old one. A reader takes the current one without a lock, also inside of another reader, and doesn't wait while it has it (`Published<T>`, [M4.9](steps/04-all-processors.md)).

## Threads, interrupts and waiting

Normal boot uses one context. The [switch test](../tests/kernel/threads_test.npk) runs three contexts on the boot processor. The [ready queue test](../tests/kernel/turns_test.npk) schedules three workers and returns to boot when the queue is empty. [M4](steps/04-all-processors.md) will extend it to several.

- **[Thread state](../src/structures/thread_state.npk)** runs in the host model and in the reserve, stack and switch tests. A key names one incarnation of a slot. Yield, park and exit check the destination before changing either thread. The table allows a wake while the old stack is busy. It refuses another dispatch until the incoming thread acknowledges leaving that stack. A join handle keeps the outcome alive independently of the slot.
- **[Contexts](../src/nucleus/threads.npk)** keep their lock lists and heap slots at fixed addresses. Boot uses the slot in kernel state. The [reserve test](../src/nucleus/reserve_probe.npk) switches the pointers at `%gs:0x38` and `%gs:0x88` with IF clear, on the same stack. Interrupt entry changes the list and leaves the reservation pointer alone. The new context may retire its predecessor only after the old stack is idle and the list, dying chain and reservation are empty.
- **[Thread stacks](../src/nucleus/stacks.npk)** have eleven writable, non-executable pages between unmapped guards. The low 8 KiB belong to the floor. A 96-byte header at the upper end holds the area owner, bounds and up to 32 printable ASCII bytes of name. A ready thread may still have a busy stack. The incoming context releases that claim only after leaving the old stack.
- **[Voluntary switches](../src/nucleus/switching.npk)** keep the thread table, queue, wait registry and saved records in one heap block sized for 1 to 100 workers plus boot. Boot has a record and wait links but no queue place. The group installs callbacks after initialization and disables them before returning the block. The [floor](../src/floor/x86_64/entry.asm) saves six registers on the outgoing stack and stores its RSP and 36-byte error trail in the record. The CPU keeps its device list and dedicated stacks. Only assembly runs between changing the checked limit and changing RSP. The incoming thread looks up its actual predecessor before releasing its stack claim.
- **[Jobs](../src/nucleus/jobs.npk)** start from boot with a reserved key. The switcher publishes it only after setting up the stack and storing the sole owner. On first entry the worker acknowledges the switch, enables interrupts and calls `run`. It saves the error code, depth and up to eight site IDs before cleanup or logging. After dropping the job and logging, it publishes the result under a level 1,100 lock. It then exits to the next worker or boot.
- **[Scheduling](patterns.md#a-ready-queue)** uses a FIFO of generation-checked keys. Each worker has a queue position only while ready. The policy makes a proposal without changing the queue. With IF clear the [nucleus](../src/nucleus/schedule.npk) checks the current thread, generation, state, stack claim and FIFO order before dispatch. The turn budget is 4 ms. The queue test charges it with synthetic time and the [timer test](../tests/kernel/preempt_test.npk) uses delivered PIT periods.
- **[Joining](patterns.md#a-join-handle)** takes an outcome once. The worker and the handle each own a reference to the result, so dropping the handle detaches without waiting. The handle keeps the worker's completion list identity. An early join registers on that list before reading the result. A worker can park until publication. Boot runs the ready queue and can retry if it empties. Each joiner records its target so a cycle can be refused. After an exit the incoming thread acknowledges the switch, drains deferred work and retires the old stack, list and reservation slot. It can recycle the key immediately. A late join checks for a saved result before looking up the key.
- **[Preemption](patterns.md#an-interrupted-thread)** starts with a request at `%gs:0x28` after timer acknowledgement. The outer return hook checks the request after cleanup with IF clear. Only a return to the worker's stack with IF set in the saved flags can prepare a switch. Assembly saves the continuation there. When a timer continuation resumes it borrows the empty device stack to acknowledge the switch before `iretq`. Unsafe returns keep the request pending.
- **[Deferred switches](patterns.md#deferred-switches-and-idle)** use vector `0xfb` for a local software interrupt after the last pin, a table walk, compiler cleanup or restoration of IF. It runs the same outer return checks as a timer. The cleanup flag at `%gs:0x98` prevents either route from interrupting a token release with a switch.
- **Idle** uses boot's own stack. With IF clear, [`idle_once`](../src/nucleus/switching.npk) checks the queue, the current turn, the reschedule flag and pending cleanup. A single `sti; hlt; cli` lets an interrupt wake boot even when the request was pending at `sti`. Boot rechecks the queue before sleeping again.
- **Interrupts** run with interrupts off. Each processor has a 32 KiB stack for device interrupts, including an 8 KiB reserve for the floor. The first handler switches stacks and nested handlers continue below it. The saved frame stays on the interrupted stack. The planned interrupt threads will do work that needs to wait.
- **Processor features** come from the [boot processor table](../src/nucleus/cpu.npk) that `main` owns. The floor saves the two CPUID results it needs to enter long mode. Nitpick fills in the remaining fields once and applies `clearcpuid`. A capability says what the processor supports. Features such as XSAVE still need setup before use.
- **At boot** the two legacy interrupt controllers use vectors 32 through 47. All inputs start masked. The [timer test](../tests/kernel/ticks.npk) unmasks only line 0 and the handler masks it again on the last tick. The [lock test](../src/nucleus/lock_probe.npk) masks the line after each delivery. It unmasks the line with two guards held and checks the pending request before and after dropping the first guard. The normal PIC handler counts and acknowledges each tick.
- **The [local APIC](../src/nucleus/apic.npk)** runs only in the [controller test](../tests/kernel/apic_test.npk). Setup reads IA32_APIC_BASE with IF clear. In xAPIC mode the registry keeps the actual page uncached and exclusive until shutdown. In x2APIC mode the handler uses MSRs. Setup publishes the interface before enabling the controller and leaves all LVT sources masked until timer setup. Vector `0xfa` tests self delivery. The [handler](../src/nucleus/local_irq.npk) checks the highest in-service vector before EOI and records ESR on `0xfe`. Vector `0xff` only increments the spurious count. Vectors `0xfc` and `0xfd` remain available for interprocessor messages.
- **The [log](../src/kernel/log.npk)** holds 1,024 messages in 256 KiB. On the boot processor a writer disables interrupts during publication. Each console reads by message number, outside the writer's lock. The [command line](../src/kernel/words.npk) sets the console threshold. Filtering preserves every stored record. A panic sends its report directly to the serial port regardless of that threshold.
- **Double faults, NMIs, machine checks and debug exceptions** have their own stacks.
- **Fault reports** run on the panic stack. The [unwinder](../src/nucleus/unwind.npk) follows at most 15 saved frame pointers above the interrupted kernel's stack pointer. It excludes the headers on thread, boot and dedicated fault stacks. Compiler traps use the stack pointer saved at `%gs:0x90` to identify a thread. The [report](../src/kernel/symbols.npk) names the saved instruction and the last byte of each call it can identify in the kernel's code.
- **[Waiting](patterns.md#a-registered-wait)** uses up to [four links per context](patterns.md#several-wait-lists) in the [group](../src/nucleus/switching.npk). Each list and link gets a distinct serial number. The first link's serial identifies the attempt. Every link joins a single chain in insertion order under the registry guard. A broadcast follows it once, visiting at most four links per context and waking in order on the chosen list. A directed wake uses the attempt ID. Both paths elect one reason and take the ready queue guard under the wait list guard only for parked workers. IF stays clear from the park decision through dispatch on the boot processor. A wake after the commit can queue the outgoing worker while its stack is still claimed. Each [owner](../src/nucleus/tokens.npk) unlinks by serial and thread key on return. The first unlink closes the attempt to delivery and the last permits another registration.
- **Deferred work** will use `Job` objects on worker threads. A program thread will drain its own final actions before it returns, so the effects of closing a file are visible to the caller.
- **Scheduling policy** starts with a FIFO and a bounded timer test. The planned fair policy uses EEVDF with explicit lag and service accounting. Deadline, FIFO and round-robin work take precedence within a common budget.

During a thread handover, the writer fills a spare copy of the incoming bounds and name before publishing its bit in an atomic mask. Both copies remain visible until the new stack is in use. The [synthetic test](../src/nucleus/thread_stack_probe.npk) interrupts this sequence through the NMI gate. The [live test](../tests/kernel/threads_test.asm) takes debug exceptions on both sides of the RSP change. The reader can finish without a lock, a retry or a pointer into the stack header. This protocol relies on the writer staying suspended while the same processor handles the fault.

[The boot processor](../src/nucleus/stacks.npk) moves from the initial image to six areas after the buddy lists are ready. The normal stack is 64 KiB, the interrupt stack 32 KiB and the four IST stacks 16 KiB each. These sizes include an 8 KiB reserve. The nucleus keeps the owners in kernel state and publishes all six before changing the first TSS entry. During the switch the unwinder accepts both sets. The [continuation](../src/npkos.npk) begins with only the new bounds. The original storage stays reserved in the kernel image. The panic stack is independent throughout.

The [build check](../scripts/stack-sizes.py) measures one LLVM frame at a time, including inlined work. Handwritten assembly and the depth of the call chain remain outside this check. Nitpick checks the remaining space at run time against the limit at `%gs:0x70`.

There is no `async` in the kernel. Its frames come from the heap, and a stack per thread is simpler to reason about.

## Time since boot

The [clock](../src/formats/clock.npk) relates a counter origin to an instant and a fraction of a nanosecond. It takes samples as arguments. A sample below the origin reports `Backwards`. A sample beyond the range of `Instant` reports `Saturated`. The arithmetic alone cannot detect a regression between two samples above the origin. The [timekeeper](../src/nucleus/timekeeper.npk) compares readings with an unsigned atomic maximum on the boot CPU. For the 64-bit time-stamp counter and its possible offsets see the [Intel SDM, volume 3B, section 20.17](https://cdrdv2-public.intel.com/874250/253669-090-sdm-vol-3b.pdf#page=189).

For a frequency of `p/q` Hz, the [scale](../src/formats/scale.npk) keeps the quotient and remainder of `1,000,000,000 × q` divided by `p`. A read multiplies by the whole part and a 64-bit fractional multiplier, widening both products first. The fractional estimate is low by less than one nanosecond before the shift discards its low bits. Two corrections suffice to recover the exact floor and the remaining phase, including a carry from the previous origin. Only scale construction, changes of origin and the inverse conversion can require division.

The [processor snapshot](../src/nucleus/cpu.npk) checks the maximum basic leaf and keeps an optional TSC rate. [Native calibration](../src/nucleus/clock.npk) first checks for progress. An invariant TSC with a complete crystal ratio needs no PIT. When native calibration needs a measurement, the boot processor claims the shared command port with interrupts masked. The same atomic word that starts counter 0 takes the value −2 until counter 2 has finished and the speaker controls are restored. An enabled speaker refuses the claim before any write.

The [survey](../src/formats/calibration.npk) requires an observed transition and limits each interval to four million reads and fewer than two billion cycles. An interval whose final count write and edge observations together exceed their usual cost by more than 0.1% of the measured duration cannot enter a batch. A batch needs three accepted intervals with a spread of at most 0.1% of their median. The survey refuses a contradictory crystal rate or exhaustion of the 30 physical intervals. The log counts complete batches, so a noisy source can exhaust the budget with fewer than ten. See [the tests and device manuals](../research/2027-01-01-calibration.md).

After block allocation is ready the [boot processor](../src/npkos.npk) can also query the [KVM clock](../research/2027-01-01-kvm-clock.md). Each registration uses a fresh zeroed page and ends before the owner releases it. A verified rate confirms a matching crystal rate or supplies a missing one. A contradiction refuses both. Without an invariant counter the [probe](../src/nucleus/kvm.npk) checks three intervals between fresh publications. A missing or unusable interface leaves native calibration available.

Time starts at [installation](../src/nucleus/timekeeper.npk), after calibration and before switching stacks. A single writer publishes the immutable basis. A reader samples the current maximum before reading the counter. A successful compare-and-exchange raises the maximum. A delayed reader whose sample has already been overtaken returns the newer value. After 64 samples without progress, [observation](../src/formats/monotonic.npk) reports a stall. Saturation also leaves the maximum untouched. Progress beyond the published time permits recovery without a new origin. A permanent failure leaves deadlines unavailable. M4.8 adds another source.

The [local timer](../src/nucleus/apic_timer.npk) in the APIC test kernel holds one absolute deadline. It uses TSC deadline mode or measures the divided countdown against the installed clock. The initial count rounds up and saturates at 32 bits. Every delivery on vector `0xf1` acknowledges the controller, checks the armed flag and compares the latest time to the current deadline. An early interrupt starts another count. A due interrupt clears the arm before the callback, which can immediately install another one. With a failed clock reading the handler stops the timer and records failure. The PIC and the local timer share a claim so only one can supply ticks.

For [countdown calibration](patterns.md#calibrating-the-local-countdown), each endpoint uses a register read between clock samples at most 50 µs apart. A wider interval discards that count. The driver can read up to eight times at each endpoint while the same countdown runs. A calibration needs falling counts and 10 to 50 ms between accepted midpoints. This setup step precedes delivery of any deadline.

The [journal](../src/nucleus/journal.npk) keeps its 256-byte record. Nonnegative stamps count early IRQ0 deliveries. Negative stamps hold the complement of elapsed microseconds, which fit in 55 bits even at the last nanosecond. Each record carries its own units. The log uses the last good time during a stall and stays on the early format if calibration fails. See [the measurements](../research/2027-01-01-monotonic.md).

## Civil time

The [battery clock](../src/nucleus/rtc.npk) seeds an optional UTC offset after the monotonic clock starts. The boot processor holds a single claim with IF clear for each read or update. It waits for two [matching samples](../src/formats/rtc_sample.npk) before associating the RTC second with a fresh monotonic instant. A missing or unstable RTC leaves the monotonic clock running. The [device notes](../research/2027-01-01-civil-time.md) explain the NMI policy, update checks and provisional century window.

The [calendar](../src/formats/calendar.npk) keeps signed seconds and a nonnegative fraction below one billion nanoseconds. A conversion first shifts the origin to year one so that division rounds down even before the Unix epoch. Subtracting the monotonic sample from a civil time gives a normalized offset. Reading wall time adds that offset to a fresh healthy sample. Changing the offset cannot change the counter basis, published maximum or deadline conversions.

## Reading executables

The [interpreter reader](../src/kernel/interpreter.npk) works one file at a time. A [script](../src/formats/script.npk) returns a name and an optional argument borrowed from its first 256 bytes. The caller owns the open files and supplies the next prefix. Up to five scripts can lead to an ELF program. A loader named by an ELF program must itself have an ELF header.

The [ELF reader](../src/formats/elf.npk) works with a header, a borrowed program header table of at most 64 KiB and an optional interpreter path of at most 4 KiB. Each read has its own file offset. A segment may extend past the file without requiring that the reader fetch any segment data. The caller keeps the table stable and can inspect each record in file order, including overlapping loads.

File format errors can return to the old program. An impossible mapping sets `map_fault` so that the future loader can still check the interpreter first. That loader will apply the load bias to the entry and program header addresses and check the final ranges. The [host tests](../research/2027-01-01-elf.md) exercise the reader without mapping or executing the programs.

## Errors and numbers

- [Kernel errors](../src/kernel/errors.npk) carry the names from `errno.h`. Each alias has its own identity. [errno_of](../src/linux/errno.npk) returns the positive Linux number and maps `NoMemory` to `ENOMEM`. The system call boundary negates the number once.
- A caller handles `Restart` before translation. Linux's `ERESTART` has its own number. An unmapped error reaching `errno_of` stops the kernel with the original error.
- A failed check of the compiler is a mistake in the kernel, and stops it. So **nothing that comes from outside may reach a check that stops**: no index, no addition, no shift, no conversion.
- Numbers from programs, devices and disks have their own types. They can't be used in arithmetic by accident:
  - `Arg` is an argument of a system call. It turns into something useful by a function that can refuse: `arg_fd`, `arg_size`, `arg_address`, `arg_flags`.
  - Sizes and offsets are added and multiplied as `tbb64`. An overflow makes the result `ERR`, and one check at the end answers `EOVERFLOW` or `EINVAL`.
  - Bytes from disks and devices are read with functions of `src/formats/` that fail when they reach the end.

## From a program's call to an answer

1. `syscall_entry` in the floor switches to the thread's kernel stack and saves the registers. Traps and interrupts save the same frame: the first 21 words of Linux's `user_regs_struct`, so that signals, `ptrace` and core files can use them as they are.
2. `linux_call` looks whether there is enough memory left, then finds the call's function by number: one `pick` over all 385 numbers, which becomes one jump.
3. The function gets the thread and up to six `Arg`s. It converts them, does its work with functions of `src/kernel/`, `src/files/` or `src/net/`, and returns a number or fails.
4. On the way out: a signal is delivered, another thread runs if it is time, and the registers go back. Tracers and `seccomp` look in at the beginning and at the end.

[ABI descriptions](../abi) give each structure its fields in C order. [The generator](../scripts/abi.py) checks the layouts and constants against the system's x86-64 Linux userspace headers. Each [generated Nitpick type](../src/linux/abi) has its own encoder. It writes only the value fields into a zeroed byte array in little-endian order. A gap in the record stays zero in the output even when its field holds another value. The decoder skips those same gaps when building a fresh value.

[Record copies](../src/linux/records.npk) check the whole address range before the first access. Only a complete input reaches the decoder. A short output can leave a prefix in program memory. Both short transfers report `EFAULT`.

[Names](../src/nucleus/program_memory.npk) can contain arbitrary nonzero bytes. The kernel reserves space for the bound, including the terminator, before reading. Each transfer ends at the bound or the next page boundary. The reader scans only the copied prefix and stops at the first zero. The view excludes the terminator and any following bytes. A missing required byte gives `EFAULT`, an exhausted bound gives `ENAMETOOLONG` and a failed allocation gives `NoMemory`.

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
| `Credentials` | nobody: each thread has its own, and replaces them as a whole. Threads may point to the same value |
| `Namespaces` | nobody, in the same way |

**An address space** is a sorted table of mappings and a tree of page tables. A mapping says which addresses, which rights, and what is behind them: nothing yet (`Anonymous`), a file, a shared object, or a device. A page fault finds the mapping, gets the frame and enters it. After `fork`, both sides see the same frames of private mappings without the right to write, and the first writer gets a copy. Frames that a device is using right now are copied at once, because the device doesn't notice such a change.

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

The [USB descriptor reader](../src/formats/usb.npk) runs on a stable copy. It validates an entire configuration before a caller can select an interface and alternate setting. An endpoint address may recur in another setting of the same interface. Control endpoints claim both directions. The [host tests](../scripts/check-usb.py) exercise the reader independently of the controller. Driver binding still needs the checks in [M12.39](steps/12-native-drivers.md#m1239-usb-configurations-from-bytes).

The [pipe reader](patterns.md#checking-usb-pipes) takes the negotiated speed separately from the descriptor bytes. It checks endpoint zero and every setting before exposing a pipe. The checked view borrows the configuration and keeps the speed fixed. A lookup returns the limits for one endpoint by value. No bus time has been reserved.

USB [string descriptors](patterns.md#reading-usb-strings) use the request index to distinguish language IDs from text. The [UTF-16LE converter](../src/formats/utf16.npk) first validates the input and measures the UTF-8 result. A second pass writes it into caller storage. USB counts every scalar. EFI commands permit a single optional zero at the end and discard it.

The [binding check](patterns.md#binding-a-usb-configuration) combines the device, configuration and pipe readers with configuration attribute and power budget checks (2 mA at USB 2.0 speeds, 8 mA at Enhanced SuperSpeed), Interface Association Descriptor validation, endpoint reserved-bit checks and explicit and implicit isochronous feedback pairing across a function. It exposes deduplicated nonzero string index collection and language selection without heap allocation while keeping the checked view bound to the stable configuration copy.

The [HID report descriptor reader](../src/formats/hid.npk) is transport-independent and runs without heap allocation. It decodes short and long items into caller-owned `Report`, `Field` and `UsageRange` slices with explicit bounds on Global `Push`/`Pop` depth, collection nesting, usage range spans, Data field widths and total bits per `(direction, report_id)`. Constant items advance bit offsets without emitting Data fields. The returned `Layout` borrows the exact populated prefixes of all three slices. [Report I/O](patterns.md#reading-and-writing-hid-reports) matches packets by direction, Report ID and byte length, unpacks and packs 1- to 32-bit LSB-first fields across byte boundaries with sign extension and Null State tracking, and resolves active Array usages relative to `logical_min`.

Three ways to get a driver, in the order in which npkos prefers them:

1. **Native**, in the kernel: for virtio and for classes of devices with a public standard, then for the most common network cards.
2. **Linux's own, unmodified**, in a process. Linux runs as a library and drives one device: through VFIO, or through `/dev/bus/usb` if it hangs on a USB port. It offers the device back as a virtio device through VDUSE. Wi-Fi is the main use.
3. **Linux's own, in a virtual machine**: graphics cards, with `/dev/kvm` and VFIO.

What is above a driver doesn't notice which of the three it is. [The research note](../research/2026-12-31-linux-drivers.md) has the measurements and the reasons.

## Where npkos differs from Linux

This is the whole list for version 1.0. For most lines a program gets the answer of a Linux that was built without the feature, and goes on without it. What could still come, and why not now, is in [later.md](later.md).

| | On npkos |
| :--- | :--- |
| **The kernel itself** | |
| Version | `uname -r` says `6.18.0-npkos`. The table of system calls is that of Linux 7.0 |
| Modules | none can be loaded. `modprobe` succeeds for what is built in, and fails for the rest ([M8.13](steps/08-linux-userland.md)) |
| A mistake in the kernel | always stops the machine. There is no "oops" that kills one process and goes on |
| `/dev/mem`, `/dev/port`, `/proc/kcore`, writing MSRs, `kexec` | don't exist, not even for user 0 |
| Memory at or above 16 TiB | stays out of the free runs and counts towards the address limit in the log ([M2.17](steps/02-memory.md#m217-memory-the-loader-and-kernel-occupy)) |
| `kprobes`, BTF, live patches | don't exist, so most scripts for `bpftrace` don't work. Trace points and probes in programs do ([M16.3](steps/16-performance.md)) |
| Extended BPF | only for groups, sockets and socket filters ([M14.17](steps/14-containers.md)). No `tc`, XDP or LSM programs, so systemd's `RestrictFileSystems=` has no effect |
| AppArmor, SELinux | not there; [M17.12](steps/17-security.md) decides |
| **Programs** | |
| 32-bit x86 | refused until [M20.7](steps/20-second-architecture.md). What Wine needs to run Windows's 32-bit programs is there from [M15.20](steps/15-screen-and-sound.md) on |
| x32, the calls with the bit `0x40000000` | `ENOSYS` |
| `iopl`, `ioperm` | `EPERM`, also for user 0 |
| `memfd_secret` | `ENOSYS` until [M17.11](steps/17-security.md) |
| Control groups, version 1 | refused |
| Joining equal pages (KSM), SGX, `resctrl`, `binder` | not there |
| Checkpoints (`criu`) | don't work |
| **Disks** | |
| Btrfs, XFS, NTFS, NFS, SMB | in a process, behind FUSE, and never as the root ([M10.18](steps/10-storage.md), [M11.26](steps/11-network.md)) |
| Quotas | `ENOSYS` |
| RAID 4, 5 and 6 with `md` | refused with a message. 0, 1 and 10 work ([M10.17](steps/10-storage.md)) |
| **Network** | |
| Families and protocols | the list is in [M11.24](steps/11-network.md) |
| The old `iptables`, IPVS | refused; `iptables-nft` works |
| `/proc/sys/net/bridge/` | always there, with 0 at first. On Linux it comes with a module, with 1 ([M11.17](steps/11-network.md)) |
| **Devices** | |
| Sleep onto the disk | not offered. `/sys/power/state` doesn't list it |
| FireWire, tapes, USB gadgets, USB over the network | [M13.17](steps/13-linux-drivers.md) has the list by classes |
| Computing on graphics cards | `/dev/kfd` and `/dev/accel` don't exist |
| `/dev/input/mice`, `/dev/input/js0` | the old ways to mice and game controllers aren't there. Programs use `/dev/input/eventN` |

And in the other direction, things that Linux doesn't have:

- A driver process can be killed, and the device comes back with the same name ([M13.13](steps/13-linux-drivers.md)).
- VDUSE also accepts sound and graphics ([M15.12](steps/15-screen-and-sound.md), [M15.17](steps/15-screen-and-sound.md)).
- `/dev/npkos-serve`: a process serves a part of the kernel's interface ([M13.10](steps/13-linux-drivers.md)).
