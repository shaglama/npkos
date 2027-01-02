# M2: Memory

The kernel owns all of the machine's memory and hands it out in pieces that can't be lost, given back twice, or used after they are gone. Text and lists of the language work.

**Ends with**: a kernel that prints its memory map, survives writes to its own code as a report, builds and drops a chain of 100,000 shared objects, and has every byte back at the end.

**Read first**: [Address space](../architecture.md#address-space), [Memory](../architecture.md#memory), [Owners](../architecture.md#owners) and [Locks](../architecture.md#locks) in the design; in Intel's manual, volume 3A, "Paging". The prototype: `git show prototype-2:src/nucleus/hold.npk`, `lock.npk`, `ref.npk`, `tokens.npk`, `heap.npk`.

**Where to start.** The first boot sequence is M2.1 → M2.16 → M2.17 → M2.2 → M2.18 → M2.3. Later numbers split work out of the original cards. Read **After** for the order. Pure host work on M2.25 through M2.27 can proceed independently.

**Checks that span cards.** Build and test each part before its first live use. A check needing a later facility stays on the card that supplies it. In particular, M2.17 checks low modules, M2.3 checks high modules and the second half of early allocation, and M2.4 closes early allocation. A memory sweep owns the free frames it writes. Its verifier must run from separate, reserved storage.

### M2.1 The map of memory

**After** M1.8

**Files** `src/formats/memory_map.npk`, `tests/host/memory_map_test.npk`

**Read** [Xen's start record and map entries](https://xenbits.xen.org/docs/unstable/hypercall/x86_64/include%2Cpublic%2Carch-x86%2Chvm%2Cstart_info.h.html), [ACPI chapter 15](https://uefi.org/specs/ACPI/6.5/15_System_Address_Map_Interfaces.html) and [the measured Q35 maps](../../research/2026-12-31-pvh.md)

**Do** Start with pure functions over bounded input and caller-owned storage. [M2.16](#m216-the-pvh-handoff) supplies the real records. Keep large arrays out of function frames. There is no heap. A byte range has an inclusive start and an exclusive end.

- Ignore zero lengths. Check `length - 1` against the room above the start before adding. Handle an end exactly at 2⁶⁴ without wrapping it to zero. Reject the entire map on a range past that end, including a bad reservation.
- Sort and resolve overlaps before rounding. Only type 1 can supply memory. Preserve type 3 (ACPI reclaimable) and 4 (ACPI NVS) as unavailable. Treat unknown types and conflicting non-RAM claims as reserved. A gap supplies nothing. Equal inputs in any order give the same result.
- Join adjacent runs of equal kind, then round available memory inwards to 4 KiB frames. A single reserved byte excludes its whole frame. Apply extra reservations the same way. Retain the distinction between RAM, RAM in use and addresses outside RAM. The window, the allocator and the device mapper each need a different answer.
- After **all** exclusions, keep the largest 512 free runs, preferring the lower address on ties. Return them in address order with the counts and bytes omitted. Never lose an exclusion to make room. Keep a conservative record of all RAM for the device check, including omitted runs. Bound the usable input by the physical and policy limits supplied by the caller before ranking it. If metadata cannot be represented safely, reject the map before publishing anything.

**Done when** host tests at both levels compare against a small independent page model for shuffled, touching, overlapping and empty ranges, extra reservations, endpoints at and beyond 2⁶⁴ and 1,000 inputs. Cover both 1,000 neighbours that coalesce and more than 512 separate runs. Check totals and tie breaks.

**Must catch** a reservation at the end of the input ignored after 512 earlier ranges. Its frame must be absent even if it splits the largest run.

**State** done (#25)

**As built** [The resolver](../../src/formats/memory_map.npk) takes up to 2,048 records in total, including extra reservations. Budget two `Boundary` slots and two `Region` slots per input and 512 `Span` slots for free runs. Only the scratch boundaries change on rejection. The caller passes the lower of the physical and policy ceilings, exclusive, or `NIL` for 2⁶⁴. [The host test](../../tests/host/memory_map_test.npk) shows how to supply the slices.

Read `count` regions and `run_count` runs. `Region.claimed` remembers a RAM, ACPI or kernel claim even under a conflicting reservation. `ram_bytes` counts type 1 after resolving firmware conflicts. It splits into occupied, limited, alignment, omitted and free bytes. A range can end at 2⁶⁴. If a region length or the RAM total reaches 2⁶⁴, the resolver rejects the map.

### M2.2 The first frames

**After** M2.17

**Files** `src/nucleus/early.npk`, `tests/kernel/early_test.npk`

**Do** Page tables need frames before there is an allocator. `early_take()` gives one zeroed frame and `early_run()` a zeroed run of 2 MiB aligned to 2 MiB. Return physical addresses. Hand out nothing at address zero.

- Use the largest eligible range first. Before [M2.3](#m23-the-final-address-space), restrict every access, including zeroing, to the boot mapping below 1 GiB. Keep alignment gaps available and try the next range when a request will not fit. Report exhaustion without touching a partial run.
- Use the bounds and omitted-memory accounting from M2.17. Refuse an allocation beyond either bound. Keep counts and exclusive ends wide enough for 2³² frames.
- Record each allocation's purpose for [M2.4](#m24-the-frame-table). Coalesce adjacent runs of one kind. Reserve space for this accounting before committing an allocation. The handover to the window changes how a physical address is reached, never the set already handed out.

**Done when** a test takes 1,000 frames and three 2 MiB runs, all different, aligned and zeroed. Include a hole, a range crossing 1 GiB, an exhausted range and the 16 TiB boundary. Repeat after the real switch in M2.3. M2.4 tests the permanent end of early allocation.

**Must catch** a frame that isn't zeroed. Fill the eligible test pages with `0xa5` first and check every returned byte.

**State** done (#28)

**As built** [The nucleus](../../src/nucleus/early.npk) returns a physical byte address or `NIL`. Use `early_take()` for a 4 KiB page table and `early_run()` for 2 MiB of frame table records. The boot processor reserves and clears the whole allocation under one guard. A concurrent request fails without waiting. The address limit rises from 1 GiB to the RAM window's ceiling at activation.

[The selection code](../../src/formats/early_frames.npk) walks the original free runs and sorted allocations together. It prefers the largest eligible gap, breaking ties by lower address. Up to 2,048 records fit. A full table can still extend a matching neighbour or join two of them. Between requests, `early_grant(i)` copies record `i` with an exclusive end and purpose. Indices can change on every allocation.

[Host tests](../../tests/host/early_test.npk) compare choices with a page-by-page model and extend the mapping without changing earlier grants. [The boot test](../../tests/kernel/early_test.npk) checks every returned page, the untouched pages on failure and a guard page beyond `mem=13M`. A 6 GiB guest puts its largest run beyond the boot mapping. M2.3 repeats allocations through the window. M2.4 closes the allocator.

### M2.3 The final address space

**After** M1.5, M1.14, M2.18

**Files** `src/nucleus/tables.npk`, `src/floor/x86_64/{floor.ll,boot.asm}`, `tests/kernel/space.npk`

**Read** [Intel SDM volume 3A](https://cdrdv2-public.intel.com/843856/253668-sdm-vol-3a-dec-24.pdf), sections 5.5 and 5.10, and [the current bootstrap](../../src/floor/x86_64/boot.asm)

**Do** Switch `cr3` once to the root from M2.18. First confirm required processor features and the new mappings of the current instruction, stack, per-CPU data, descriptor tables, exception handlers, panic stack and symbol table. Check the bootstrap leaves have no global bit. PGE can already be on. Keep `CR0.WP` and NX enabled. Enable SMEP and UMIP only through the boot processor table.

Switch early allocations to the window. Discard all pointers into the old low mapping. Reclaim the three old table frames only if they are isolated, no processor can use them and the image and allocation records agree. The rest of the image stays reserved.

**Done when** separate boots report faults for a null read, writes to code and constants through **both** aliases and execution from data and the window. Check the fault address, error bits and named call site when available. Recheck the saved command line, [M2.2](#m22-the-first-frames) allocations and the high module from M2.17. On a 6 GiB guest write and verify every free frame through the window, including above 4 GiB. Check the protected and occupied ranges separately. Record the full sweep on a host with room for it.

**Must catch** leaving execution enabled on the window. Run a known return instruction from a test frame through that alias and require an instruction-fetch protection fault.

**State** done (#30)

**As built** [The floor](../../src/floor/x86_64/boot.asm) confirms the boot stack, GS, descriptor registers, write protection, NX and original root. [The nucleus](../../src/nucleus/tables.npk) checks every bootstrap entry, the empty lower half and the mappings of each image page before loading CR3. No identity pointer can cross the switch inside an allocation or walk. The three bootstrap frames remain part of the image reservation. There is no separate record that would allow them to be freed.

[The live tests](../../tests/kernel/space.npk) remove the proposed image mapping and plant a global bootstrap leaf in separate attempts. Both must leave CR3 unchanged. Seven [fault probes](../../tests/kernel/faults.asm) check complete panic reports. With execution enabled on the high window in a temporary build, the return instruction ran and the expected page fault was missing at both levels.

CI checks the ends of every free run in a 6 GiB guest. The [full sweep](../../research/2026-12-31-window.md) writes a distinct pattern to every free frame before reading any of them back. Both paths check the command line, every byte of the high module and the old and new allocation records.

### M2.4 The frame table

**After** M2.3

**Files** `src/nucleus/frames.npk`

**Do** Place the frame table at `0xffffe00000000000`. Use 32 bytes per 4 KiB frame, indexed by physical frame number. One 2 MiB backing page covers 256 MiB of physical space. Skip entirely empty chunks. In a partial chunk mark gaps unavailable. The table costs one byte per 128 bytes of fully populated RAM, plus rounding at sparse edges. No lookup may read through an unmapped chunk. The table covers its own backing frames and the tables that map them.

| Bytes | |
| :--- | :--- |
| 0–3 | owners, atomic |
| 4 | kind |
| 5 | order of the block, or class of the slab |
| 6–7 | flags |
| 8–15, 16–23 | depend on the kind: a slab's bitmap; the lock of a page table and its number of entries; or a file and the number of a page in it. This number has at most 51 bits, and the 13 above it count how many devices use the page at the moment ([M9.16](09-devices.md)) |
| 24–31 | neighbours in a list, as two frame numbers of 32 bits |

`frame_of(address)` accepts only mapped RAM in the window. Validate its range before the subtraction. At 16 TiB the last valid frame number is `0xffffffff`. Use zero for absent links since the first MiB is reserved. Count frames with a wider type.

Account for all early allocations, including the last backing pages. Freeze the early allocator before handing free ranges to the buddy allocator. Keep the two phases mutually exclusive.

**Done when** the numbers of frames per kind add up to the memory map, at `-m 128M` and `-m 6G`. Include sparse maps and an isolated last frame in the model. Calls to both early allocation functions after handover must panic.

**Must catch** a hole between two ranges that is counted as memory.

**State** done (#31)

**As built** The RAM window and frame table share [one calculation of whole pages](../../src/formats/frame_map.npk). [The table builder](../../src/nucleus/tables.npk) adds writable, non-executable 2 MiB leaves to previously empty slots on the boot processor. Each populated 256 MiB chunk gets one leaf. Active walks reach page tables in high RAM through the window. There are no old translations for the new entries ([Intel SDM volume 3A](https://cdrdv2-public.intel.com/843856/253668-sdm-vol-3a-dec-24.pdf), section 5.10).

[The frame records](../../src/nucleus/frames.npk) start at `0xffffe00000000000`. The boot processor checks the size and field offsets and closes early allocation under the allocation guard. Mapped pages start reserved. The retained free runs become free, then grants become page tables or record storage with one owner each. A failed build keeps its grants and publishes nothing. M2.19 fills the present-entry counts.

`frame_of(address)` returns an optional 32-bit frame number. It checks the published state, window bounds and chunk bit before reading a record. Frame zero is valid for lookup. Unmapped bytes return `NIL`, including gaps in a backed chunk.

[The host model](../../tests/host/frame_map_test.npk) reaches frame `0xffffffff` in isolation. [Boots](../../tests/kernel/frames_test.npk) exercise high backing, exhaustion and both `EarlyClosed` panics. [The host inventory](../../scripts/frames.py) walks from the saved CR3, checks each record against the Q35 layout, ELF and actual table frames, and reconciles the totals. Extending the first RAM run by one frame made both the guest lookup and the host comparison fail on frame `0x9f` at both sizes and optimization levels.

### M2.5 Blocks of frames

**After** M2.4

**Files** `src/nucleus/{frames,buddy,spin}.npk`, `tests/kernel/buddy_test.npk`, `scripts/buddy.py`

**Read** Knowlton, "A Fast Storage Allocator", 1965, or any description of buddy allocation

**Do** `frames_take(order, zone)` gives 2^order frames, for orders 0 to 10, or 0 if there are none. `frames_give(first, order)` takes them back and joins free halves. Two zones, `low` for the first 4 GiB and `any`, which takes from high memory first. Free blocks are in one list for each order, linked by the records.

`spin.npk` has the simplest lock, for the inside of the nucleus: a word, taken with interrupts off, given back with the old interrupt flag. Frames use one lock. It is the innermost of all, so nothing is called while it is held.

Keep the raw operations private to the nucleus. A public operation that releases memory must require an owner. Validate the order before shifting. Never merge across the zone boundary, a reservation or a hole. Check the whole run before changing a list. Its head must be aligned and allocated with that exact order. Reject a tail, a wrong order or an already free frame with `FrameBadGive`. Check both directions of every free-list link in the model.

**Done when** a test takes and gives blocks in 100,000 random steps and compares with a simple model, then gives everything back and finds only blocks of order 10 and the edges; all three invalid returns are refused, and a low request never yields a frame above the device limit.

**Must catch** two halves that aren't joined.

**State** done (#32)

**As built** [The allocator](../../src/nucleus/buddy.npk) seeds the two zones from the records after M2.4. Early grants break runs. Orders 0 through 10 fit inside one 256 MiB chunk and one zone when aligned. The buddy differs in the order bit of the frame number ([Douglas Jones, Operating Systems, lecture 27](https://homepage.cs.uiowa.edu/~jones/opsys/notes/27.shtml)). Only the heads carry links and orders. A successful take returns the first frame number and one owner. The frames retain their contents. A failed take returns zero.

[The spin lock](../../src/nucleus/spin.npk) saves and clears IF before acquisition and restores it after unlocking. [The repository check](../../scripts/check-repo.py) keeps both raw modules inside the nucleus and restricts [the probes](../../src/nucleus/frame_probe.npk) to their own test image. Only code that owns a complete block may return it. A bad return drops the lock before raising `FrameBadGive`.

[The guest](../../tests/kernel/buddy_test.npk) records 100,000 requests and returns followed by the drain. [The host](../../scripts/buddy.py) replays them against a bitmap built from the independent M2.4 inventory. The 128 MiB guest must see exhaustion. A 6 GiB guest capped at 4 GiB plus 32 MiB must use high memory and fall back to low. The host reconstructs maximal free blocks, compares the records, and checks both directions of every list from the saved heads. Stopping merges at order 9 left pairs of order-9 blocks where order 10 was possible. Both guests failed the comparison at both levels.

### M2.6 Changing page tables

**After** M2.19

**Files** `src/nucleus/{edits,door,flush_probe,table_probe}.npk`, `src/floor/x86_64/floor.ll`, `tests/kernel/flush_test.{npk,asm}`, `scripts/check-flush.py`

**Read** [Intel SDM volume 3A](https://cdrdv2-public.intel.com/843856/253668-sdm-vol-3a-dec-24.pdf), section 5.10

**Do** Apply M2.19 to live mappings. A `Gather` owns detached data frames and empty page tables until `gather_finish` invalidates cached translations and paging structures. Include replaced mappings and revoked permissions, even when the physical frame stays the same. A full batch must flush before accepting more. No released frame can reach an allocator before the invalidation completes.

On one processor use `invlpg` for individual addresses or a full flush covering global mappings, such as toggling `CR4.PGE`. Reloading `cr3` alone can leave global translations alive. Use the required invalidation sequence when changing page size. [M4.5](04-all-processors.md) extends completion to every affected processor.

**Done when** repeat the 50,000 model steps on live private test mappings. Verify a removed address faults, a replacement reads the new frame and a revoked write fails. Check that detached tables are unavailable before completion and returned after it. Exercise both global and ordinary pages, small batches and a forced full flush.

**Must catch** a missing invalidation after warming a translation. Check the requested flushes independently and access the address immediately after removal for both kinds of page. An incidental TLB eviction must not hide the missing operation.

**State** done (#34)

**As built** [The editor](../../src/nucleus/edits.npk) can install one private root on the boot CPU. `start_private` checks that the kernel root is current, PGE is enabled and PCID is off. It saves and masks interrupts until `stop_private` finishes outstanding work, restores the kernel root and flushes global translations. Only supervisor pages can be global. The shared upper half stays intact.

`table_fresh` installs a new zeroed page with one owner. Software bit 9 of the leaf distinguishes it from a loan. An edit transfers ownership of removed pages and empty tables to the tree's `Gather`. Finish before accessing changed addresses or reusing borrowed storage. `gather_finish` issues one `INVLPG` per address or toggles `CR4.PGE` for a full eight-entry batch. It returns frames only after the last invalidation. Editing the same address again, installing a new path or exceeding capacity first completes the old batch. Inactive removal after a switch and final teardown also reclaim owned pages.

An atomic exchange loop preserves hardware changes to accessed and dirty bits. For a large leaf the editor allocates all required tables first, clears the entry, flushes including globals, then publishes the split ([Intel SDM volume 3A](https://cdrdv2-public.intel.com/843856/253668-sdm-vol-3a-dec-24.pdf), sections 5.8 and 5.10.4). The old leaf's history reaches every child.

[The guest](../../src/nucleus/flush_probe.npk) warms ordinary and global translations and checks replacements, write protection and removal. [The observer](../../tests/kernel/flush_test.asm) records operations independently of faults and samples ownership and the cleared large entry at invalidation. [The shared model](../../src/nucleus/table_probe.npk) repeats 50,000 edits on a live root, reading the backing frame's marker through each surviving translation. The host rechecks the original kernel root and free lists.

Omitting invalidation on table detachment failed both mapping tests on both guest sizes at both optimization levels, in emulation and with KVM. Reclaiming frames before invalidating failed the observer. Replacing `INVLPG` with `NOP` failed [the instruction check](../../scripts/check-flush.py) even with the trace intact.

### M2.7 Areas

**After** M1.6, M1.14, M2.28

**Files** `src/nucleus/{stacks,area_owner,areas,door,unwind,stack_probe}.npk`, `src/floor/x86_64/{boot.asm,floor.ll}`, `src/npkos.npk`, `src/kernel/exceptions.npk`, `tests/kernel/stack_areas.{npk,asm}`

**Do** Use guarded areas for the boot processor's normal stack, interrupt stack and four exception stacks. [M2.20](#m220-guarded-kernel-areas) builds the allocator and [M2.28](#m228-device-mappings-and-firmware-reads) adds device and firmware access. Keep the independent panic stack usable throughout.

Enter the new normal stack at a continuation that never returns through the old frames. Move persistent state out of the old stack first. Keep the reserves, alignment and two-word headers of the existing stacks. Update the limit word, kernel and interrupt tops, TSS and [unwinder bounds](../../src/nucleus/unwind.npk). Keep both sets of bounds valid during the transition. An NMI can still arrive with interrupts disabled. Retire old storage only when no entry can reach it.

**Done when** rerun the interrupt, fault and symbolic trace probes using the new stacks. A test assembly frame that skips its limit check and hits a guard ends in a report saying "past the end of a stack". An ordinary checked overflow still reports `StackExhausted`. Verify the report identifies the right stack, preserves the register dump and never reads through a guard.

**Must catch** a missing lower guard on an interrupt stack. The test must notice the missing fault.

**State** done (#38)

**As built** [The boot CPU](../../src/nucleus/stacks.npk) claims all six areas before touching live pointers. The owners stay in kernel state. Allocation failure releases all earlier areas and leaves the original stacks active. The [switch](../../src/floor/x86_64/boot.asm) writes each header before publishing the corresponding TSS pointer. It updates the interrupt top, normal top, RSP0 and limit, clears the frame pointer and calls the [continuation](../../src/floor/x86_64/floor.ll) on the new normal stack. The initial image stays reserved. The kernel claims the console on the new stack or on an earlier failure path.

[The unwinder](../../src/nucleus/unwind.npk) accepts both sets between publication and the first call on the new stack. It needs neither the registry lock nor a page table walk. [The test](../../tests/kernel/stack_areas.asm) uses execution breakpoints at both ends of the switch, enters the NMI gate from each debug handler and checks the live TSS and headers. A separate boot exhausts area serials after the fifth allocation.

Cases marked `replay_guarded` also run on the new stacks, including the 4,000 timer interrupts and checked overflow. The two unchecked pushes trigger double faults. The panic report identifies the guard and preserves the register dump. A saved frame pointer into the upper guard must stop the walk. Letting it through caused a second fault and status 70 at both levels. Mapping the interrupt stack's lower guard made that push succeed and the test fail with status 2 at both optimization levels on TCG and KVM.

### M2.8 The heap

**After** M2.7, M2.22

**Files** `src/nucleus/{heap,heap_probe,slabs,areas,area_owner,door}.npk`, `src/floor/x86_64/floor.ll`, `tests/kernel/heap_test.{npk,asm}`

**Read** [The pinned runtime](https://github.com/alternative-intelligence-cp/nitpick/blob/2ab8d2c4b258d516400371dc8211d513b915d3cf/runtime/npkrt.ll) and [M2.22](#m222-single-frame-slabs)

**Do** Build private heap storage and resizing before [M2.29](#m229-the-compiler-heap-interface) connects the compiler calls. Use ordinary slabs through 4,096 bytes. Above that try the smallest fitting power-of-two run of frames of kind `large`, then a guarded area of individual frames. Retain its owner. Unwind partial allocations. Refuse requests above 4 MiB. Give each zero request a distinct block. Count live blocks.

Accept only the exact start of a live heap allocation. Check ownership before reading or poisoning any payload. When requested, fill freed storage with `0xdd` before reuse. Validate the old block before resizing, secure the replacement first and preserve the smaller length. Keep stale padding out of newly visible bytes. A failed resize leaves the original live.

**Done when** exercise every size boundary, grow and shrink across all backing types, reject interior, tail, wrong-kind, unknown and duplicate returns, and finish with no live blocks. With every other frame taken, allocate 1 MiB and recover from a failed partial allocation. The compiler interface, 200,000-step model, trap cases and KVM target remain required in M2.29.

**Must catch** freeing the old block before copying its bytes. Reallocation with poisoning must fail the content comparison.

**State** done (#40)

**As built** [The private heap](../../src/nucleus/heap.npk) returns zero on refusal. A run keeps its buddy order and tails. The head takes kind 14 and stores the requested length in the first word. The [area registry](../../src/nucleus/areas.npk) keeps the entire owner in the descriptor. A heap fallback has a distinct purpose that ordinary `area_new` cannot request. The heap accepts only its exact base with the kernel root active on the boot CPU outside interrupts.

Slab padding is cleared at allocation. Fresh mapped pages start at zero. For these two kinds a resize can copy the old capacity up to the new request. For a run the heap limits the copy to the old request. Growth beyond the copy is zeroed. Only after the copy can the old block be poisoned and released. The live count combines ordinary slab blocks with runs and guarded heap allocations.

[The guest](../../src/nucleus/heap_probe.npk) keeps independent lengths and byte patterns through 200,000 steps. It grows and shrinks through all orders. With only even frames available, a 1 MiB replacement runs out during mapping at 128 free frames and at descriptor allocation with 258. Both leave the old block and the free count intact. Releasing the remaining even frames allows the guarded allocation. The test reacquires freed storage before checking poison. The [host](../../scripts/frames.py) checks every frame and both directions of the buddy lists after the drain.

Moving the release before the copy caused the first content comparison to fail in both guests at both optimization levels on TCG and KVM. Changing the poison byte separately in the run and area paths failed the fragmentation test at both levels on KVM. [M2.29](#m229-the-compiler-heap-interface) repeats the model through the compiler interface and retains the trap and timing requirements.

### M2.9 Holds

**After** M2.7, M2.29

**Files** `src/nucleus/{hold,tokens}.npk`, `src/floor/x86_64/floor.ll`, `tests/kernel/hold_test.npk`

**Read** [Owners that give something back](../../research/2026-12-31-a-kernel-in-nitpick.md#owners-that-give-something-back); `git show prototype-2:src/nucleus/hold.npk`

**Do** A hold is a `string` that owns: its text is the address of the thing, its capacity is 1, and its length is the address without the top bit, so that it can be read back. When it goes away, the compiler calls `npk_dalloc` with the address. The floor passes that to `let_go(address)` in `tokens.npk`, which looks up the kind of the frame and calls the module it belongs to. Outside the window, accept only a verified, live heap area at its exact base. Validate the kind and slot before dispatch. Check the pinned string layout used by the hold. The prototype's two words before an allocation do not exist in the slab design.

For rare things there are **tokens**: blocks of 48 bytes in a slab of that kind, with a number that says what it is, and four words. `token_new(what, a, b, c, d)` returns the hold. Areas are the first users; ports, interrupts, timers and memory for devices follow. The list of what a token can be is in `tokens.npk`, in one place.

Prove the ownership and cleanup paths first on the boot CPU with the kernel root active, outside interrupts and spin locks. Keep the first area holds private to the nucleus. [M2.30](#m230-deferred-area-release) and [M2.31](#m231-releases-in-interrupts-and-under-locks) must handle the other contexts and batch invalidations before locks, pages or devices use holds.

Holds are only made in the nucleus. The types that contain one keep it `hidden`.

**Done when** each kind is given back once: at the end of a block, on `fail`, on `relay`, when it is overwritten in a field, when a `List` that has it goes away, and when it is moved into a function; `heap_live` is the same as before each time.

**Must catch** a capacity of 0: nothing is given back, and the count says so.

**State** done (#42)

**As built** [Hold](../../src/nucleus/hold.npk) hides a 24-byte string. [The IR check](../../scripts/check-holds.py) follows its actual cleanup function and checks the three fields at both optimization levels. The existing floor already routes `npk_dalloc` through the panic gate to [the runtime](../../src/nucleus/runtime.npk). The runtime now calls [let_go](../../src/nucleus/tokens.npk), which tries the ordinary heap before looking for a live 48-byte token.

`hold_area` reserves the slot before creating the mapping and returns it on failure. A typed four-word ticket keeps the serial private. The registry keeps the complete owner and binds it to that slot. An exact copy in another live slot cannot return the area. The remaining two words are the kind and a link reserved for M2.30.

[The probes](../../src/nucleus/hold_probe.npk) check scope exit, `fail`, `relay`, a field overwrite, a move into a function and a growing list of 200 owners. They verify the mappings, ordinary heap count, slab and area drains and the final free lists. Changing capacity to zero in a disposable build failed the scope and drain checks at both levels in the 128 MiB and 6 GiB guests under KVM and emulation.

At `-O2` inlining the unmap into the ordinary release made each small free save five extra registers. Keeping `return_token` separate with [W15](../workarounds.md) restores the direct slab lookup in the timed loop.

Only the test kernel creates holds. The boot CPU releases them immediately with the kernel root active, outside interrupts and spin locks. M2.30 and M2.31 cover the remaining contexts.

### M2.10 Locks that end by themselves

**After** M1.6, M2.31

**Files** `scripts/{test.sh,check-repo.py,compile-test.py}`, `tests/{accept,refuse,rules,support}/`

**Read** [The experiment](../../research/2026-12-31-a-kernel-in-nitpick.md#owners-that-give-something-back) and `git show prototype-2:src/nucleus/lock.npk`

**Do** Check the lifetimes of the prototype's `Lock<T>`, `Held<T>` and `data(@h)` against the pinned compiler before exposing a guard. Use a compile-only model until M2.33 connects the same tests to the kernel. Refuse reassignment of a local `Held` in `check-repo.py`. M2.23 extends the rule to `Ref`.

**Done when** add a stage to `scripts/test.sh` that compiles `tests/refuse/*.npk` and checks the expected diagnostic from the first line. Cover every guard misuse in the experiment here and the reference-dependent cases in M2.11. Check legal uses too. A compiler refusal and a repository refusal are separate tests.

**Must catch** a second assignment to a local guard split across lines with a comment. A program that starts compiling or fails for a different reason must fail the compiler test.

**State** done (#45)

**As built** [The compiler stage](../../scripts/compile-test.py) checks two legal examples and eleven refusals against the [kernel guards](../../src/nucleus/lock.npk) since M2.33. It requires a single diagnostic with the expected code, filename and line. The original model used an empty string for ownership and an atomic member to prevent replacement through a pointer.

[The repository check](../../scripts/check-repo.py) covers direct assignments to local locks and guards, including parameters. It checks five [examples](../../tests/rules) as data. The compiler accepted all five as modules. See [N21](../../research/findings.md#n21-assigning-a-new-guard-while-its-data-is-borrowed) for the limitation.

In disposable copies, the repository check caught all five examples as real source, including assignments split by line and block comments. The compiler stage failed on unexpected acceptance, an unrelated resolution error, the right error on another line and a guard without its atomic marker.

### M2.11 Shared objects

**After** M2.23

**Files** `src/nucleus/ref.npk`, `src/nucleus/shared/`, `tests/kernel/ref_test.npk`, `tests/refuse/`

**Read** [a shared object](../patterns.md#a-shared-object); `git show prototype-2:src/nucleus/ref.npk`

**Do** `Kept<T>`, `Ref<T>`, `ref_new`, `ref_copy`, `ref_from`, `keep`, `owners`, `none`, as in the prototype, with cells in slabs of their own.

When the last owner goes, the cell joins the thread's list of dying objects, whose head is in the header of its list of locks. If no spin lock is held and this is no interrupt, a loop takes them apart, one after the other. Otherwise that happens when the last spin lock ends. So a long chain needs no deep stack, and taking apart never happens under a spin lock. The list belongs to the thread, so nobody else sees it half done, even if the thread is interrupted or moves to another processor. An interrupt has a list, too, and hands it to a thread of the kernel (M3.32).

Use a counter wide enough to represent 2³¹. A count that would exceed 2³¹ stops the kernel before it could wrap.

Use [M2.23](#m223-rules-for-owners-and-shared-types) for the real accessors. Keep the zero-length member that ties the returned pointer to its owner. Give `Ref<T>` its own atomic marker even for a payload with no atomics ([N24](../../research/findings.md#n24-replacing-a-reference-or-a-whole-shared-object)). Replace the compile-only reference model with examples using the real types and retire its import exception. Before M3.32, drain the interrupt list at a safe point after the outermost interrupt. Guard the drain against recursive entry from destructors.

**Done when** the prototype's 3,000 random lookups and 100,000-object chain return all blocks. An object losing its last owner under a lock lives until the last lock ends. Verify delayed destruction after an interrupt, count overflow and every reference misuse from the experiment, including dropping a reference with a live guard. Run the type checks on valid and invalid accessors.

**Must catch** the loop replaced by a recursion: the chain ends in `StackExhausted`.

**State** done (#52)

**As built** [References](../../src/nucleus/ref.npk) share a [32-byte cell](../../src/nucleus/cells.npk) from `SlabKind.Cells`. The compiler puts the concrete object in its own heap block. The only field in `Kept<T>` is a hold. Reading its slot by value also works for a lent list element. `Ref<T>` adds the sealed payload address, a lifetime member and a marker. Keep both behind the nucleus boundary while [N24](../../research/findings.md#n24-replacing-a-reference-or-a-whole-shared-object) and [N25](../../research/findings.md#n25-an-inline-dereference-can-lose-the-borrow) are open.

The last release reuses the count word for a link. [Deferred cleanup](../../src/nucleus/deferred.npk) drains both lists outside guards, interrupts, raw spin locks and table walks. The boot processor owns the drain flag. The queues must follow their contexts when threads and other processors arrive. [The IR check](../../scripts/check-holds.py) checks the optional trait layout and both atomic updates.

[The test kernel](../../tests/kernel/ref_test.npk) checks 3,000 lookups, delayed drops, a 100,000-object chain and the count limit. The host checks the free lists. Substituting recursive descent at `-O0` on KVM produced `StackExhausted` during the chain. Restoring the loop passed the same boot.

### M2.12 When memory runs out

**After** M2.24

**Files** `src/nucleus/{reserve,heap}.npk`, `tests/kernel/reserve_test.npk`

**Read** [The pinned prelude](https://github.com/alternative-intelligence-cp/nitpick/blob/2ab8d2c4b258d516400371dc8211d513b915d3cf/src/prelude/prelude.npk) and [M2.24](#m224-the-reserve-and-fallible-allocations)

**Do** Use `heap_keep` before calling an allocating list operation. `list_try::<T>(count)` rejects negative counts and reserves at least one element even for `list_init(0)`. For `list_grow_try(@list, extra)` the argument counts **additional** elements. Compute `want = list.count + extra` only after checking the sum. No block is needed if it fits. From a vacant list allocate exactly the positive extra count. Otherwise double capacity until it reaches `want`. Check each doubling, the element size product and the heap limit before entering the prelude.

`Bytes` owns a fallible allocation of at most 4 MiB. Bound its slice by the requested length. Failure leaves the old object and all its owners intact.

Call `reserve_check` before user-controlled allocation loops and, once present, before system calls and page faults. Check the reserve on new slabs where waiting is allowed. Until [M10.2](10-storage.md) and [M10.21](10-storage.md) supply reclaim and killing, a refused request returns `NoMemory`. A system call reports `ENOMEM` and an unresolvable user page fault ends that program. Internal allocation failures follow [D05](../decisions.md#d05-every-small-allocation-succeeds-every-large-one-can-fail).

**Done when** a 64 MiB guest exhausts `Bytes` and can still make 10,000 small shared objects. Check zero, a partially filled list needing one more element than fits, several doublings, 2⁶⁰ elements and an overflowing sum. Refusal preserves every element. After 100,000 random requests no kept block remains.

**Must catch** treating `extra` as the final count. A nonempty list crossing capacity must consume exactly the block reserved for its growth.

**State** done (#54)

**As built** [Storage](../../src/nucleus/storage.npk) keeps the raw reservation private. Both list operations compute the prelude's allocation, take that exact block and check consumption. An existing capacity that fits needs no reservation. A zero-width element has no supported allocation because the compiler cannot resize a live block to zero bytes.

The prelude hides the list address. When the old allocation exceeds a page, [the heap](../../src/nucleus/heap.npk) requires the kernel root and an available table guard for growth because the old block could span a guarded area. A [test](../../src/nucleus/reserve_probe.npk) forced this path and originally hit `HeapBadHold` under a private root. Growth now returns `NoMemory` there and succeeds after switching back.

`bytes_new` takes an ordinary block directly, zeros it and uses its address as the cleanup token. `bytes_view` ties the exact requested range to the owner. The 64 MiB guest keeps a list of these blocks while it reaches the reserve, retries list growth and makes 10,000 shared objects. It checks both existing shared owners and every byte block afterwards. A separate 100,000 random requests check the reservation slot and live block count after each operation. Treating `extra` as the final capacity failed the partial-list and pressure checks at both levels.

Ordinary slab refills already check the remaining frames under the frame lock. There are no user-controlled allocation loops, system calls or user page faults yet. Call `reserve_check` before those paths when they arrive. No allocation waits today.

### M2.13 Text and lists

**After** M2.29

**Files** `scripts/{build.sh,toolchain.sh}`, `.github/ci/pins.env`, `src/floor/{strings.txt,x86_64/floor.ll}`, `tests/kernel/text_test.npk`

**Read** [The pinned runtime](https://github.com/alternative-intelligence-cp/nitpick/blob/2ab8d2c4b258d516400371dc8211d513b915d3cf/runtime/npkrt.ll)

**Do** Extract the functions named in `strings.txt` with `llvm-extract` from the pinned compiler checkout. Keep only the verified output in the tool cache. The checkout disappears when `toolchain.sh` exits. Check the tool version and cache digest on fresh and warm builds. Keep the existing floor definitions for `npk_string_from_bytes` and `npk_string_equals`.

At pin `2ab8d2c4`, extracting `npk_string_concat`, `npk_string_slice` and `npk_int_to_string` together leaves four references visible to `llvm-nm --undefined-only`. The floor already has `memcpy`. Provide `npk_alloc_internal` through the kernel heap, `npk_heap_bad` through the panic path and the runtime's `npk_quarantine` setting with the semantics of its disabled default. Check imports before optimization can discard an unused path. Reject new imports until reviewed. Never pull in the host allocator or Linux calls.

**Done when** tests exercise each listed function at both levels, including backquotes, empty and owned strings, slices, comparisons and lists that grow, move and drop. Verify live block counts return to baseline. Inject a new dependency and require the build to name it. Compare cold and cached builds.

**Must catch** removing a required name from `strings.txt`. The text test must fail to link even with a warm cache.

**State** done (#98)

**As built** The [toolchain](../../scripts/toolchain.sh) extracts one function per [name](../../src/floor/strings.txt). The [pins](../../.github/ci/pins.env) cover the three bitcode files separately. The kernel link reads the list again on every build. Only the floor's byte copy, allocation and panic adapters and the disabled quarantine setting can satisfy the functions' imports. The [host tests](../../scripts/host-test.sh) still use the complete host runtime.

[The guest](../../tests/kernel/text_test.npk) checks empty text, slice bounds, a slice assigned over its source, signed interpolation and a growing list of 257 strings. It counts the live blocks before and after cleanup. Enabling the host quarantine trapped on a [borrowed binary prefix](../../src/nucleus/text_probe.npk) containing two `0xaa` bytes and a zero at both levels. Keep this setting independent of the kernel's `poison` flag.

Cold and warm builds gave identical linked bitcode and images. Removing each entry in turn with all three files cached failed both links with the missing symbol. An extra call on the disabled quarantine path failed the import check by name on extraction and on cache reuse. Swapping two files also failed the digest check. See [N10](../../research/findings.md#n10-memory-that-runs-out-is-always-the-end) for allocation behavior.

### M2.14 Pages with an owner

**After** M2.6, M2.31, M2.35

**Files** `src/nucleus/page.npk`, `tests/kernel/page_test.npk`

**Do** `Page` is 2ⁿ frames with one owner: `page_new(order, zone)` can fail, and the frames are zeroed. There are two views, because the difference matters to the compiler:

- `page_bytes(@p)` is a slice, for memory that only the kernel changes.
- `page_read(@p, offset, into)` and `page_write(@p, offset, from)` copy. For memory that a program or a device can change at the same time, only these are right. A slice would let the compiler read a byte twice and get two answers. `SharedPage` is the type that has only these.

`page_share(move p)` turns a `Page` into a `SharedPage`. It never goes back. Validate offset and length by subtraction before any copy. Shared access needs the nucleus's operations for externally changing memory, with a single snapshot for each value checked and used. Keep ordinary device registers behind the door. Do not promise an atomic snapshot of a multi-byte buffer while another writer runs.

**Done when** the slice can't outlive the page (tests in `tests/refuse/`), offsets at and past the end are refused, a shared page cannot yield a private slice, an overlong write leaves the destination unchanged, and dropping the last owner gives the frames back exactly once.

**Must catch** a frame given out twice while its page is still owned.

**State** done (#50)

**As built** [A page](../../src/nucleus/page.npk) takes a block of order zero through ten. `Zone.Low` stays below 4 GiB. `Zone.Any` prefers high memory. A failed request returns `NIL`. The [hold](../../src/nucleus/tokens.npk) points to the head record, so the very last frame can be allocated. Only an exact, backed head with kind 15 can return the run. The owner count, order and tails stay intact until the buddy allocator takes it back.

The [lifetime branch](../../research/findings.md#n23-tying-a-raw-slice-to-its-owner) keeps the private slice inside its owner's lifetime. `page_share` consumes that owner. The shared type allows only copies, which require an offset inside the block even for an empty slice. [The optimized code check](../../scripts/check-pages.py) follows a single byte from load to store with a volatile access on the shared side. External mappings still need their own lifetimes and synchronization.

[The boot tests](../../tests/kernel/page_test.npk) check all orders with both zone policies, access across a frame boundary, the last free frame, changed shared bytes, cleanup on success and failure, and the final host inventory. In disposable builds, returning the shared frame a second time from an exhausted allocator, leaving the last byte dirty, and writing one byte before refusing an overlong copy each failed the corresponding check in both guest sizes at both optimization levels under KVM and emulation.

### M2.15 Containers

**After** M2.25, M2.26, M2.27

**Files** `src/structures/ring.npk`, `tests/host/`

**Do** Build a fixed-capacity `Ring<T>` for queues and check the same ownership and growth rules across [bit sets and IDs](#m225-bit-sets-and-integer-identifiers), [trees](#m226-ordered-mappings) and [hash tables](#m227-tables-with-colliding-keys). All four cards use safe Nitpick without the nucleus. Moving an owner between optional array slots works on the pinned compiler.

The four cards share this growth contract.

- `room(@c)` gives the checked byte size of the next block, or zero if ready. Distinguish a size that cannot be represented from zero. `grow(@c)` makes exactly that allocation. A multi-list container can need more than one call. The nucleus pairs each with `heap_keep` from [M2.24](#m224-the-reserve-and-fallible-allocations), arms the owner immediately before `grow` and checks consumption afterwards.
- An insertion that needs space reports `Full` before taking the caller's owner. No implicit growth on insertion, deletion, lookup or iteration. The ring gets its single allocation at initialization through `grow`. It never resizes. Define behaviour at capacity zero before doing any division.
- Host tests count allocations as well as elements. Use owners with an observable lifetime. No slot may leak a value or drop one twice.

**Done when** the ring and every earlier container pass one million random steps each against simple models at both levels. Exercise capacities zero, one and a non-power of two, repeated wrap, full and empty transitions, failed reservations and owner transfers. No container allocates outside `grow`.

**Must catch** treating equal read and write indices as empty when the ring is full.

**State** done (#58)

**As built** The [ring](../../src/structures/ring.npk) fixes its capacity at construction. A positive capacity needs one block before the first push. At zero capacity, pushes of a value return `Full` and pops return `NIL`. A count distinguishes full and empty when the positions coincide. Both positions wrap by comparison. `ring_get` copies by offset from the front, and `ring_pop` transfers ownership.

The [host model](../../tests/host/ring_test.npk) shifts a flat array on each removal. It runs one million steps apiece at capacities 0, 1 and 17 at both levels. Treating matching positions as empty failed at capacity one at both levels. Repeated runs with owned lists check cleanup against the runtime’s allocation totals and peak live bytes.

The [reserve test](../../src/nucleus/container_probe.npk) uses the actual block sizes for bit sets, IDs, the ring, the tree and the hash table. It checks refusal at the reserve, a failed second reservation for IDs, and the transfer of one owned list through all four value containers. All seven blocks return to the heap.

### M2.16 The PVH handoff

**After** M1.11, M1.12, M1.13, M2.1

**Files** `src/nucleus/boot.npk`, `src/formats/pvh.npk`, `src/floor/x86_64/floor.ll`, `tests/host/pvh_test.npk`, `tests/kernel/boot_test.npk`

**Read** [PVH direct boot](https://xenbits.xen.org/docs/unstable/misc/pvh.html), [the public header](https://xenbits.xen.org/docs/unstable/hypercall/x86_64/include%2Cpublic%2Carch-x86%2Chvm%2Cstart_info.h.html) and [the probe](../../research/2026-12-31-pvh.md)

**Do** Accept only a bounded start record with the PVH magic. Check the common 40 bytes before taking any version-dependent field. Version 1 and later add a physical map address at +40, a 32-bit count at +48 and four reserved bytes. The map is optional. Before allocating anything, issue a diagnostic and stop on a missing or unreadable map, including version 0.

Each map entry has two 64-bit words for address and size, a 32-bit type and a reserved word. A module descriptor has four 64-bit words for address, size, optional command line and reserved space. Decode little-endian fields without assuming an aligned pointer. Validate complete tables against the first GiB **before** reading them. Bound counts by division and by the storage available. A payload can lie above that mapping. Validate its physical extent now and read it only when mapped.

Use storage in the kernel image. Copy the map, module descriptors, command lines and the physical address of the ACPI root pointer. Keep the original extents for the reservations in M2.17. Keep the 2,048-byte command line contract. Make the copy once before publishing any borrowed view. No reference into the loader's memory may survive the switch. Keep allocation-free failure reporting available.

**Done when** fake records test missing and truncated fields, new versions, absent maps, bad pointers, oversized counts, an unterminated line at the mapping edge, multiple modules and a high payload. Overwrite the fake source after capture and verify every retained value. The real boot tests still see their command lines at both levels.

**Must catch** a table whose first record fits below 1 GiB but whose last record crosses the boundary. Reject it before the first out-of-range read.

**State** done (#26)

**As built** All kernels call [the startup check](../../src/kernel/startup.npk) before `main`. A missing or unreadable map stops the machine with status 2 and a serial diagnostic. [The decoder](../../src/formats/pvh.npk) checks both complete tables before reading the first row. The [nucleus](../../src/nucleus/boot.npk) publishes the copy once. The image holds up to 1,024 map entries, 32 module descriptors and 2,048 bytes per command line. Larger tables stop the boot.

Use `boot_info()` for the original extents, `boot_rsdp()` for the optional ACPI root address, `boot_entries()` and `boot_modules()` for the copied records. A line's source extent includes the zero when seen. Its text ends at the zero, the mapping edge or the 2,048-byte cap. The module payload stays in place. M2.17 checks it against RAM, the image and the address ceiling.

[Host tests](../../tests/host/pvh_test.npk) overwrite the source. [The boot test](../../tests/kernel/boot_test.npk) removes the low mapping, repeats the startup request, then checks the saved data with a module above 1 GiB.

### M2.17 Memory the loader and kernel occupy

**After** M2.16

**Files** `src/floor/x86_64/kernel.ld`, `src/nucleus/boot.npk`, `src/kernel/memory.npk`, `tests/kernel/memory_test.npk`, `scripts/boot-test.py`

**Do** Give M2.1 the complete reservations. Include the first MiB, the entire loaded image through the last byte of `.bss` including alignment gaps, the start record, map, command lines, module table and all payloads. Take image bounds from linker symbols. Check them against loaded memory sizes on both links. Keep unaligned boundary frames reserved. Reject payloads overlapping the kernel or outside known RAM. Bound the physical extent by the processor width and 16 TiB. Apply a smaller valid `mem=` before `--` as an address ceiling, following the [x86 boot parameter](https://docs.kernel.org/admin-guide/kernel-parameters.html). Keep excluded RAM classified as RAM so that a driver cannot map it as a device. Diagnose a limit that removes the image or a required module. Keep omitted memory out of circulation and log the total omitted, separating the address limit from the 512-run limit.

Give a boot case a reproducible `-initrd` file. Print the normalized ranges and account for every type 1 byte exactly once, including alignment loss, occupied RAM, omitted RAM and free frames. In the harness reconcile this with the configured 128 MiB, 3 GiB and 6 GiB using the [independent Q35 measurements](../../research/2026-12-31-pvh.md). Firmware holes are properties of a test machine. Never infer free RAM from `-m` or add all reserved addresses to a RAM total.

**Done when** all three sizes agree at both levels, with and without a module. Include synthetic metadata above 1 MiB, a module straddling two ranges and a boot with `mem=64M` on a larger guest. At 128 MiB, fill every free frame and compare every payload byte with the known file. At the larger sizes verify the excluded high range here and its contents after M2.3.

**Must catch** removing a module exclusion corrupts the file on the small guest. Also plant a rounded-down end that releases the partial last page.

**State** done (#27)

**As built** [The linker script](../../src/floor/x86_64/kernel.ld) defines `image_start` and `image_end`. [The image check](../../scripts/symbols.py) verifies both against the physical extent of the load segments, including zero-fill, on each link. [The reservations](../../src/formats/reservations.npk) take up to 70 slots for PVH alongside the 1,024 firmware entries. M12.23 moves the scratch space into kernel state and adds three slots for the EFI descriptors, system table and framebuffer. Each positive `mem=` before `--` can lower the exclusive ceiling. A failure stops boot before publication.

[The nucleus](../../src/nucleus/physical.npk) keeps the initial map in the image. After `prepare_memory` succeeds, use `memory_regions()` for byte ranges, `free_runs()` for whole frames and `summary()` for counts, ceiling and totals. Both slices are read-only. The [boot report](../../src/kernel/memory.npk) gives individual ranges at debug level and totals at info level. Limited bytes lie at or above the address ceiling. Omitted bytes belong to runs dropped at the 512-run cap.

[Host tests](../../tests/host/reservations_test.npk) put metadata above the first MiB and a module across two map entries. A full handoff uses all 1,024 entries and 32 modules and checks both limits together. [The Q35 checks](../../scripts/q35.py) reconcile the full map and RAM totals at all three sizes. [The 128 MiB test](../../tests/kernel/memory_test.npk) writes and reads every free frame before comparing all 12,345 module bytes. The larger guests check the high reservation now and its contents in M2.3.

### M2.18 Build the new root without switching

**After** M1.13, M2.2

**Files** `src/nucleus/tables.npk`, `src/floor/x86_64/kernel.ld`, `tests/kernel/tables_test.npk`

**Read** [Address space](../architecture.md#address-space) and [Intel SDM volume 3A](https://cdrdv2-public.intel.com/843856/253668-sdm-vol-3a-dec-24.pdf), chapter 5

**Do** Construct and walk an inactive four-level root using early frames. Give each of its 256 upper entries a permanent child so future program roots can share them. Leave the lower half empty.

- Map eligible RAM at `0xffff800000000000 + physical`. Keep holes and firmware out. The window is global and non-executable. Code and constants have read-only aliases there. Choose 1 GiB leaves only with `pdpe1gb`, then 2 MiB or 4 KiB. The whole leaf must be aligned and uniform in use, rights and cache type.
- Map the high image at its linked addresses with page-aligned permission boundaries. Text is read and run, constants including `.symbols` only read, data and zero-fill read and written. Omit the initial entry segment from the image mapping. Check every address against the processor width and refuse reserved bits.
- Preserve a distinction between installed RAM and the allocator's current free list. Table frames, the image, occupied RAM and the module still need their intended mappings.

**Done when** an independent walker checks every boundary, physical address, page size and effective right with and without 1 GiB pages. Include a small hole in a large aligned extent and a high module. Both linkers still agree.

**Must catch** using a writable large page across a single read-only image frame. The window check must find the writable alias.

**State** done (#29)

**As built** [The builder](../../src/nucleus/tables.npk) takes zeroed frames from M2.2 and maps the byte ranges from M2.17. The boot processor calls `build_root(@cpu)` after `prepare_memory`. It gets the physical address of the root or `NIL`. Failure keeps the early grants reserved and leaves no root visible. Repeated successful calls return the same address. The main kernel and the live tests switch to the finished root in M2.3.

`lookup(virtual)` returns the translated byte address, leaf size and effective write and execute permissions. It accepts only the flags the builder emits. [The linker](../../src/floor/x86_64/kernel.ld) provides three page-aligned section starts. [The image check](../../scripts/symbols.py) checks them against the load segments at both links.

[The test](../../tests/kernel/tables_test.npk) keeps the old root active. [Its assembly](../../tests/kernel/tables_test.asm) reserves one byte inside an aligned extent and places the last page of constants at a 2 MiB boundary. [The host walker](../../scripts/tables.py) reads guest RAM through a temporary sparse file after QEMU exits. It checks all entries against the ELF segments and [Q35 layout](../../research/2026-12-31-pvh.md), including the high module. The failure cases exhaust table frames and cut off the last partial module page.

M2.3 keeps the inactive checks strict. Hardware can set accessed and dirty bits after activation.

### M2.19 Page table operations on an inactive root

**After** M2.5

**Files** `src/nucleus/{tables,frames,edits,table_probe}.npk`, `tests/kernel/table_test.npk`, `scripts/frames.py`

**Read** [Intel SDM volume 3A](https://cdrdv2-public.intel.com/843856/253668-sdm-vol-3a-dec-24.pdf), sections 5.5, 5.8 and 5.10

**Do** Build `table_enter`, `table_remove`, `table_change` and `table_look` on the earlier walker. Accept only canonical, aligned addresses and representable frames. Give rights a type with explicit read, write, run, user and cache policy. Enforce the image and window policies at every alias. Reject a user mapping of kernel storage, writable executable pages and rights the hardware cannot represent.

Keep the raw edits private to the nucleus. Allocate missing tables on the way down. Count present entries in each table's record, including entries built at boot by M2.18. Keep the shared upper children forever. A single-page edit must preserve neighbouring mappings, including when splitting a large leaf. Preserve hardware access and dirty information. Return replaced frames and detached tables in a batch for M2.6. Until then exercise edits only on an inactive private tree.

**Done when** 50,000 random changes agree with a simple model, including duplicates, holes and permission changes. Inject allocation failure at each depth and require the previous mappings, counts and free space to survive. Dropping the root gives back every private table.

**Must catch** losing a sibling when the last leaf of an adjacent table is removed.

**State** done (#33)

**As built** [The frame inventory](../../src/nucleus/frames.npk) counts present entries after M2.4 has finished installing every backing leaf and directory. [The host](../../scripts/frames.py) reads the live root to check each count, including the 256 permanent upper children.

[The editor](../../src/nucleus/edits.npk) first supported private, never-installed roots. M2.6 adds live roots. It copies the upper half and edits only the usable lower half. The test fixture lends program pages and keeps them alive. The editor refuses addresses outside the loan, incompatible cache types, unreadable mappings and W+X. `table_look` returns a 4 KiB translation with flags, or zero. `table_enter` inserts or replaces. Removing or changing a hole fails. An identical edit succeeds without changing the tree.

New levels are zeroed and filled before attachment. Splitting a leaf distributes accessed and dirty bits to all children. Changing permissions keeps those bits. A replacement reports the old bits and starts the new frame clean. A batch holds the previous translation, the changed address and original page size, any detached data address and up to three empty tables. `inactive_finish` recycles empty tables and `table_drop` frees the remaining private levels. M2.6 extends both to owned data pages. Loans stay with the caller.

[The probe](../../src/nucleus/table_probe.npk) checks 50,000 edits against 256 slots in an array. It denies each allocation in turn and recounts entries and free space. Both guest sizes split a 2 MiB leaf. With 1 GiB pages the 6 GiB guest also removes one 4 KiB page from a supervisor-only view of high RAM. Erasing the adjacent directory entry on removal failed the sibling check on both guests at both optimization levels. Dropping the first child of a 1 GiB split failed only the high guest, as expected. The host rechecks every frame and both directions of the free lists after teardown.

### M2.20 Guarded kernel areas

**After** M2.6

**Files** `src/nucleus/{areas,area_probe,edits,tables,door}.npk`, `src/floor/x86_64/floor.ll`, `tests/kernel/areas_test.{npk,asm}`, `scripts/frames.py`

**Do** Reserve virtual ranges in the 32 TiB beginning at `0xffffc00000000000`. Give each power-of-two size class a disjoint region and a free list in dedicated frames. Include guard pages in the checked size calculation. Map exactly the requested pages, leaving an unmapped page on **both** sides and any padding inaccessible. Support the stacks, device mappings and tables larger than 4 MiB required by later cards.

`area_new(pages, what)` acquires frames individually. `area_of(address)` finds the live area and its purpose. Keep the returned address and ownership together inside the nucleus. Reject stale, interior and wrong-kind frees. On failure unwind every partial acquisition. On destruction finish the flush before recycling frames. Delay reuse of the virtual address until 256 other releases of its size have passed.

**Done when** 10,000 creations and releases recover the original frame count after draining caches. Check both guards, padding, delayed address reuse and failures on the first, middle and last allocation.

**Must catch** a present upper guard on a request one page short of a power of two.

**State** done (#35)

**As built** [The allocator](../../src/nucleus/areas.npk) divides 32 TiB into sixteen equal regions for slots of four through 131,072 pages. The request must fit with both guards before rounding up. The largest payload is 512 MiB less two pages. A device reservation claims only the address range. M2.21 sets the cache policy and M2.28 adds the physical mapping.

[The area editor](../../src/nucleus/edits.npk) runs on the boot CPU with the kernel root active. It shares the table-walk guard and leaves the 256 upper children in place. Each fresh page owns one zeroed frame. Only a supervisor, writable, non-executable global mapping can enter an empty area slot. Failure removes the mapped prefix and finishes the gather. The registry changes only after the last allocation succeeds.

Live and free descriptors occupy dedicated frames linked by their frame records. A lookup returns a view without the owner's generation. A release checks the exact address, purpose, size and generation, then finishes invalidation before making the address eligible for the delay queue. The 256 most recently released numbers in each class survive a drain. The sequential allocator skips them when it restarts. A generation never wraps.

[The guest](../../src/nucleus/area_probe.npk) exhausts the buddy lists and gives back one frame at a time to fail all ten acquisitions for a seven-page stack. It probes the guards and padding, writes all 1,025 pages of a large table, checks the shared mappings on a private root and fills all 4,096 slots of the last region with device reservations. It releases 50 batches of 200 areas in shuffled order. [The host](../../scripts/frames.py) checks the permanent directories, empty area trees, frame records and both directions of the free lists after the drain.

Mapping the upper guard of a seven-page request failed the fault probe. Clearing a permanent root entry after teardown failed the independent host inventory. Both changes were caught on both guest sizes at both optimization levels under emulation and KVM. At `-O2` under KVM both guests also caught a delay of only 255 releases and a missing generation check.

### M2.21 Page attribute table

**After** M1.13, M2.20

**Files** `src/nucleus/{pat,pat_probe,cpu,door,tables,edits}.npk`, `src/floor/x86_64/{floor.ll,pat.asm}`, `tests/kernel/pat_test.{npk,asm}`, `scripts/{check-pat,compare-cpu}.py`

**Read** [Intel SDM volume 3A](https://cdrdv2-public.intel.com/843856/253668-sdm-vol-3a-dec-24.pdf), section 13.12

**Do** Add `pat` to the processor feature table, its printed names and the Linux comparison. Follow the manual's cache and translation synchronization procedure when changing IA32_PAT. Set entry 0 to write-back, 1 to write-combining and 2 and 3 to uncached. Preserve unrelated entries. Use the PAT selector bit for the leaf size in question. When PAT is absent never touch the MSR and refuse unsupported cache policies. Keep the effective type consistent across all aliases and processors.

**Done when** the actual MSR and the selectors for all three leaf sizes agree on the boot CPU. Check the other four entries, control registers, interrupt state and the complete flush sequence. Test both a CPU without PAT and `clearcpuid=pat`. Compare the flag with a running Linux guest. [M2.28](#m228-device-mappings-and-firmware-reads) retains the live alias and firmware tests.

**Must catch** a PAT register access with `clearcpuid=pat` even if the emulator allows it. Also catch a missing flush with an unchanged register value.

**State** done (#36)

**As built** [The processor table](../../src/nucleus/cpu.npk) includes `pat` from CPUID leaf 1, EDX bit 16. All twelve [comparisons with Linux](../../research/2026-12-31-processor.md) matched, including the new flag.

[The boot CPU](../../src/nucleus/pat.npk) changes the low four bytes of IA32_PAT to `06 01 00 00` in increasing slot order. This happens after checking the bootstrap mappings and before installing the kernel root. The [floor](../../src/floor/x86_64/pat.asm) enters no-fill mode, flushes caches, clears PGE and reloads CR3. After WRMSR it flushes caches and translations again and restores CR0 and CR4. Interrupts stay off. The kernel verifies the register before publishing the policy. [M4.3](04-all-processors.md#m43-starting-the-others) must give each additional processor the same attributes.

The selector uses bits 3 and 4 with bit 7 on a 4 KiB leaf or bit 12 on a larger leaf. The boot policies use entries zero through two. When PAT is absent or masked the nucleus skips all PAT register accesses, refuses write-combining and selects uncached with PCD and PWT together. RAM aliases remain write-back in every configuration.

The [guest](../../tests/kernel/pat_test.asm) counts MSR operations, checks the actual value and samples the control registers. An interruptible switch must be refused before any PAT access. The [instruction check](../../scripts/check-pat.py) verifies the linked sequence independently. Adding one read under `clearcpuid=pat` failed under emulation and KVM at both levels. Replacing the second WBINVD with NOP failed the instruction check at both levels.

### M2.22 Single-frame slabs

**After** M2.5

**Files** `src/nucleus/{slabs,slab_probe,door}.npk`, `src/floor/x86_64/floor.ll`, `tests/kernel/slabs_test.{npk,asm}`, `scripts/{boot-test,frames}.py`

**Do** Implement the small-block allocator under the nucleus boundary, without connecting compiler entry points yet. One slab uses one frame. Block sizes are 32, 48, 64, 96, 128, 192, 256, 384, 512, 768, 1,024, 1,360, 2,048 and 4,096 bytes. Keep separate lists for ordinary blocks, shared cells, tokens and held-lock lists. Each kind and size takes from the first non-full slab or a fresh one.

Keep the bitmap in the two available words of the frame record. Mark only complete blocks as available, at most 128. Never read a header before the payload. Check kind, block boundary, index and occupancy before freeing. Poison the payload before publishing the free bit when requested. Keep at most two empty slabs per kind and size. Define the lock order so that a refill cannot call back into the heap under the frame lock.

**Done when** tests exhaust every size, return blocks in shuffled order, cross both bitmap words, reject the unused tail of a slab and check alignment, counts, poison and the return of excess empty frames.

**Must catch** changing the wrong bitmap bit. The model must see the same address handed to two owners.

**State** done (#39)

**As built** [The private allocator](../../src/nucleus/slabs.npk) uses the existing frame table and RAM window. Each of the 56 classes tracks its first non-full frame, empty frames and live blocks. A frame retains one buddy owner. Frame kinds 10 through 13 select ordinary blocks, shared cells, tokens and held-lock lists. The order byte selects the width, the flags count live blocks and each set bit in the two words offers a complete block.

`slab_take` rounds up, including zero to 32 bytes, and returns zero on exhaustion or a request above 4,096. `slab_size` reports capacity for a live block of the requested kind. `slab_give` checks the exact start and occupancy, optionally fills the block with `0xdd`, then sets the free bit. The third empty frame goes straight back to the buddy allocator. `slab_drain` releases cached frames in idle classes and returns false if any class still has live blocks. Local interrupts stay masked from taking the slab lock through any nested use of the frame lock.

[The probes](../../src/nucleus/slab_probe.npk) hold all 56 classes at once, fill three frames of each class in turn and check both ends of surviving blocks through shuffled releases. The small guest also exhausts physical memory. [The host](../../scripts/frames.py) compares every frame record and the free lists after the drain.

Setting the next bit on return gave allocation 129 an address still held by another owner. Poisoning one extra byte inside a 32-byte slab failed the neighbouring block check in class 1. Both faults were caught in both guests at both optimization levels on TCG and KVM.

### M2.23 Rules for owners and shared types

**After** M2.35

**Files** `scripts/check-repo.py`, `tests/`, `src/nucleus/shared/`

**Read** [The compiler's limits](../../research/2026-12-31-a-kernel-in-nitpick.md#three-rules-that-follow-from-the-compiler) and [the accessor form](../patterns.md#a-shared-object)

**Do** Cover the reassignment that the compiler accepts by refusing assignment to a local `Held` or `Ref` after its declaration. For `impl:X:Shared` allow only `fixed` fields, atomics, `Lock`, `SleepLock`, `Once` or `Published`. A `hidden dyn` field is allowed if its module never assigns it. Apply the same rules to each implementation behind a shared trait object. Record narrow single-thread exceptions such as `Job` with the function that ensures exclusive use.

Keep typed accessors inside the nucleus. Put the type and its accessor together where field privacy requires it. Match the reference type, return type and raw target, and require the branch tying the result to the reference's lifetime. Keep the current ban on raw pointer creation everywhere else.

**Done when** fixtures cover legal types and reject a plain mutable field, a reassigned hidden trait object, an unsafe implementation behind a trait, a second assignment to either local, a missing lifetime branch, mismatched types and a raw accessor outside the nucleus. Check for the intended diagnostic and a nearby positive case each time. Feed negative fixtures to the checker as data so every real source file still passes the ordinary boundary check.

**Must catch** a forbidden assignment split across lines with an intervening comment.

**State** done (#51)

**As built** [The repository check](../../scripts/check-repo.py) recognizes `Ref` alongside `Lock`, `Held` and `HeldPair`. [The shared type check](../../scripts/sharing.py) follows named imports and re-exports, including trait implementations in other modules. It checks the complete field type, permits method calls on a hidden trait field and rejects whole stores through named shared pointers or direct accessor results. The [accessor form](../patterns.md#a-shared-object) is private to the type's module in the nucleus. Comments and line breaks can separate the tokens.

The original model had no constructor. [M2.11](#m211-shared-objects) moved the [examples](../../src/nucleus/shared/samples.npk) to the real owners. The compiler checks a [legal use](../../tests/accept/references.npk) and [replacement through an alias](../../tests/refuse/overwrite_reference.npk). The [repository cases](../../tests/rules) supply invalid sources as data, including multiple modules in one case. There is no `Job` exception yet. [The design](../architecture.md#owners) records the proposed handoff and its proof obligation.

In a temporary nucleus module the pinned compiler accepted reassigning a reference with a live pointer. Splitting the assignment across a comment and a newline still produced the intended repository diagnostic at the equals sign. Removing the assignment restored a clean check. [N24](../../research/findings.md#n24-replacing-a-reference-or-a-whole-shared-object) records the compiler experiments.

### M2.24 The reserve and fallible allocations

**After** M2.11

**Files** `src/nucleus/{reserve,heap,frames}.npk`, `tests/kernel/reserve_test.npk`

**Read** [Running out](../architecture.md#memory) and [D05](../decisions.md#d05-every-small-allocation-succeeds-every-large-one-can-fail)

**Do** Keep 1/256 of RAM, at least 2 MiB and at most 64 MiB, for small slabs, reclaim and dying threads. Check the number of frames a request would leave under the allocator lock, including page tables for an area. Ordinary requests cannot cross that floor. Until reclaim exists, `reserve_check()` fails with `NoMemory` when it cannot continue. Never wait in an interrupt or under a spin lock.

`heap_keep(size)` acquires a real block or fails. An owner releases an unused reservation. Only the intended next allocation of that size in that execution context may consume it. Until M3.14 distinguish the boot context from interrupts, then move this state with the thread. Handle nested attempts explicitly. For reallocation keep the old block intact until the replacement is secured.

**Done when** on a 64 MiB guest fallible requests reach a refusal while 10,000 small shared objects can still be made. Inject an equal-size allocation in an interrupt between reserving and consuming. Check cancellation, failure and the return of every block.

**Must catch** setting the reserve to zero leaves too little for the small objects. The test must observe `HeapOom`.

**State** done (#53)

**As built** Normal boot calls `prepare_reserve` between `prepare_blocks` and `prepare_locks`. Low-level allocator tests can still exercise the last physical frame before that transition. The [buddy allocator](../../src/nucleus/buddy.npk) counts both zones together and checks every grant, including each new table and area descriptor. Only small compiler blocks and cells can refill slabs below the threshold.

[heap_keep](../../src/nucleus/reserve.npk) returns a `KeptBlock` or `NoMemory`. The sole boot slot belongs to the active lock list until the owner drops, even if consumed. Call `arm(@k)` immediately before the compiler operation, then check `spent(@k)`. An interrupt leaves the attempt alone. A wrong size in the same context disarms it. [Cleanup](../../src/nucleus/tokens.npk) returns an unused slab block, run or guarded area. [M3.14](03-threads-and-time.md#m314-a-lock-list-and-a-reservation-per-thread) must select a stable slot per thread so the token keeps its identity.

The [64 MiB test](../../src/nucleus/reserve_probe.npk) reaches 512 free frames, keeps 10,000 shared objects live and checks rollback at each step of mapping a guarded area. Setting the minimum to zero produced `HeapOom` in `cell_new`. Both this guest and the 6 GiB guest finish with a [host inventory](../../scripts/frames.py).

### M2.25 Bit sets and integer identifiers

**After** M1.8

**Files** `src/structures/{bits,ids}.npk`, `tests/host/`

**Do** Build `Bits` with words in a list, `first_free(from)` and `next_set(from)`. Mask unused bits in the last word. Use it for `Ids<T>`, a list of slots handing out the lowest available number at or above the requested minimum. Support owned values without duplicating or dropping them on failed insertion. Follow the [growth contract](#m215-containers). One call to `grow` may grow the bit set or the slots. A failed second reservation must leave the existing IDs valid.

**Done when** each passes one million random operations against a simple model at both levels. Check starts on word boundaries, a partial last word, a full set and reuse of a low number while higher numbers remain in use.

**Must catch** forgetting to mask an unused bit, which would return a number beyond the last slot.

**State** done (#55)

**As built** [Bits](../../src/structures/bits.npk) reserves whole words with `bits_grow`. Only `bits_extend` exposes new bits. The search masks both ends and shares [the low bit lookup](../../src/structures/word.npk) with the slab allocator.

[Ids](../../src/structures/ids.npk) grows to an exact exclusive bound. The first reservation can leave spare words. Until the slot block arrives, every search still uses the old bound. `ids_insert` takes a pointer to an optional value and clears it only on success. `ids_get` requires `Copy`. `ids_remove` transfers ownership.

The [bit set](../../tests/host/bits_test.npk) and [ID](../../tests/host/ids_test.npk) tests run on the host. Each compares one million operations with an array and checks the runtime's allocation totals. Two runs with owned lists also check peak live storage across scope exits. Removing the last-word mask failed the boundary test at both levels.

### M2.26 Ordered mappings

**After** M1.8

**Files** `src/structures/tree.npk`, `tests/host/tree_test.npk`

**Do** Build `Tree<T>` as a B+ tree with 64-bit keys, up to 32 keys per node and nodes in a list linked by index. Support `at_or_before(key)`, `after(key)` and ranges. Reserve enough nodes for an insertion that splits every level, including the root, under the [growth contract](#m215-containers). Return `Full` before changing the tree if there is too little room. Move owners between optional slots and clear vacated links. Reuse freed nodes.

**Done when** one million random steps agree with a sorted model at both levels. Include sequential insertion, replacement, deletion to an empty tree, repeated root splits and merges, keys 0 and 2⁶⁴ − 1 and failure before a multi-level split. Verify separators, leaf depth, reachability and the order of ranges.

**Must catch** a split at the wrong position. A lookup at the new boundary must disagree with the model or the occupancy check must fail.

**State** done (#56)

**As built** The [B+ tree](../../src/structures/tree.npk) stores up to 32 entries per node. Internal entries pair each child index with the minimum key in that child. Leaves own the values. Nodes at each level form a forward chain. Each non-root node has at least 16 entries. Deletion borrows from a sibling or merges, collapses a one-child root and puts unused nodes back on the free list.

`tree_required` predicts the total nodes needed after insertion, including a new root if every node on the path must split. `tree_grow` allocates one exact pool. An insertion returns the previous owner if present. `Full` leaves both the tree and the input alone. Both neighbor queries return keys. `tree_range` includes both endpoints and fills a caller's slice of keys.

The [sorted model](../../tests/host/tree_test.npk) checks a million operations. The same test forces a refusal one node short of a root split, retries with the original owner and checks cleanup with the runtime's heap counters. Splitting at 15 instead of 16 failed the occupancy check on the first ascending split at both levels. The [four-level case](../../tests/host/tree_depth.npk) checks the predicted pool usage on every permuted insertion and all the removals in another order.

### M2.27 Tables with colliding keys

**After** M1.8

**Files** `src/structures/table.npk`, `tests/host/table_test.npk`

**Do** Build `Table<T>` with open addressing and 64-bit keys under the [growth contract](#m215-containers). For names use SipHash-2-4 with a caller-supplied key. The kernel supplies a random key and tests use fixed ones. `first(key)` and `next(…)` enumerate every matching entry so the caller can compare the names. Bound probing even if every slot has been occupied. A deletion must leave other entries reachable. Rehash into one reserved block without allocating while moving entries.

**Done when** one million random steps agree with a model at both levels, including a run with only four different hash values. Verify the [published SipHash-2-4 vectors](https://github.com/veorq/SipHash/blob/master/vectors.h), duplicate keys, full-table probes, deletion and growth without losing owners.

**Must catch** clearing a slot in the middle of a collision chain makes a later element disappear.

**State** done (#57)

**As built** The [table](../../src/structures/table.npk) probes consecutive slots, wrapping once. Each `Hit` records how many slots are left. Deletion moves an entry back only if its search passed through the gap. Growth moves owners into a single new block. The caller supplies the two little-endian key words to [SipHash-2-4](../../src/structures/siphash.npk). Directory code will get them from [M5.11](05-first-programs.md#m511-random-numbers).

The [model](../../tests/host/table_test.npk) checks one million operations with distinct keys and another million with four keys at both levels. It checks every match against a set of labels. A separate case distinguishes eight names sharing one synthetic key and checks ownership through refusal, growth and removal. Leaving a gap at slot six hid the entry at slot zero and failed the test at both levels.

The [hash tests](../../tests/host/siphash_test.npk) cover all 64 published vectors and four longer messages with another key. No kernel caller uses a fixed test key.

### M2.28 Device mappings and firmware reads

**After** M2.21

**Files** `src/nucleus/{areas,edits,tables,external,firmware,area_probe,external_probe}.npk`, `tests/kernel/areas_test.npk`, `tests/boot/cases.toml`

**Read** [Intel SDM volume 3A](https://cdrdv2-public.intel.com/843856/253668-sdm-vol-3a-dec-24.pdf), section 13.12, and the firmware addresses in [the handoff](../../research/2026-12-31-pvh.md)

**Do** Apply the cache policy from [M2.21](#m221-page-attribute-table) to device and firmware leaves. Reject conflicting types across every alias. Keep these pages distinct from owned RAM during rollback and release.

`area_of_device(physical, size, caching)` requires an authorized device range. Check every touched frame, including both partial ends, against the complete RAM classification. Do not accept an address as a device just because it is absent from the free list.

`firmware_copy(physical, into)` maps firmware pages briefly, read-only and non-executable. Allow the firmware search below 1 MiB and validated firmware ranges such as the reserved top of low RAM. Refuse arbitrary device reads and reads of the kernel's own memory. Copy the requested bytes only, then unmap and flush on every exit.

**Done when** the kernel finds `RSD PTR ` in the first MiB, reads the referenced firmware table and rejects a probe in the middle of RAM. Cover unaligned and crossing requests, conflicting aliases and `clearcpuid=pat`. Verify the temporary mapping is gone.

**Must catch** a device request that begins outside RAM but ends one byte inside an occupied RAM frame.

**State** done (#37)

**As built** [The nucleus](../../src/nucleus/external.npk) admits the first four pages of the [QEMU framebuffer](https://www.qemu.org/docs/master/specs/standard-vga.html) at 00:03.0. It verifies the PCI identity, display class, memory enable and prefetchable 32-bit BAR 0. The complete page span must fit in a hole in the byte map. A hole alone grants no access. General PCI discovery belongs to [M9.1](09-devices.md#m91-finding-pci-devices).

[The registry](../../src/nucleus/areas.npk) compares physical page intervals across all classes before installing a single translation. The area and its view give the exact byte address and length. The [editor](../../src/nucleus/edits.npk) tags borrowed pages with bit 10. The gather invalidates them and releases detached tables. Only bit 9 authorizes returning a data page to the buddy lists.

[The copy](../../src/nucleus/firmware.npk) accepts nonempty requests in the BIOS search interval from `0xe0000` through `0xfffff` or the 128 KiB reserved above Q35's low RAM run. It checks entire pages against the original loader records below 1 MiB. Above that, both the PVH entries and the resolved map must agree on the reservation. The mapping is supervisor, read-only and non-executable. The existing door provides byte reads and invalidations.

[The probes](../../src/nucleus/external_probe.npk) scan for the root pointer and check both checksums through the RSDT, following [ACPI 6.5, section 5.2](https://uefi.org/specs/ACPI/6.5/05_ACPI_Software_Programming_Model.html). The location must agree with PVH. General ACPI decoding is [M4.1](04-all-processors.md#m41-the-firmwares-tables). The boots cover a missing display, `mem=64M`, `clearcpuid=pat`, conflicting and matching aliases, rollback with only two frames left, and faults after the temporary pages are gone. Checking just the first frame missed a one-byte crossing into occupied RAM and failed the edge test at both optimization levels. Comparing only equal starting frames failed the display test at both levels.

### M2.29 The compiler heap interface

**After** M2.8

**Files** `src/nucleus/{runtime,frames,slabs,spin,door,frame_errors,heap_probe}.npk`, `src/floor/x86_64/floor.ll`, `src/formats/words.npk`, `src/kernel/panic.npk`, `src/npkos.npk`, `tests/kernel/heap_test.npk`, `scripts/{check-heap,heap-cost}.py`

**Read** [The pinned runtime](https://github.com/alternative-intelligence-cp/nitpick/blob/2ab8d2c4b258d516400371dc8211d513b915d3cf/runtime/npkrt.ll) and [M2.22](#m222-single-frame-slabs)

**Do** Use the storage and resizing rules of [M2.8](#m28-the-heap). Connect `npk_alloc`, `npk_alloc_managed`, `npk_calloc`, `npk_ralloc` and `npk_dalloc` to the slabs and large allocations. Keep the panic path independent of the heap. Track live blocks for `heap_live()`.

- Above 4,096 bytes, try the smallest fitting power-of-two run of frames of kind `large`. If unavailable, map single frames in a guarded area. Unwind on partial failure. Validate size and both factors of `npk_calloc` before multiplication. A negative, overflowing or larger than 4 MiB request traps with `HeapBadRequest`. A request for zero gets a distinct block. Zero every requested byte of a calloc.
- `npk_ralloc` with a null pointer is a fresh request. Otherwise refuse a new size below one. Preserve the smaller of the old and new sizes. Check the old allocation first, secure the new one before releasing it and prevent stale padding from becoming initialized user data. Support the reserved replacement supplied by M2.24 when it arrives.
- Find the exact live block through its frame record or area. Reject null, unknown, interior, tail, already freed and wrong-kind addresses with `HeapBadHold`. Check ownership before touching payload bytes. Register `poison` in [the option table](../../src/formats/words.npk) so it stays out of the first program’s arguments. Under that option fill freed storage with `0xdd` before reuse.

**Done when** 200,000 model steps end with no live blocks. Exercise all invalid frees, including a stack address, one past the last complete block and a second free. Grow and shrink through all sizes. Test negative operands, multiplication overflow and zero requests. With every other frame taken, allocate 1 MiB and recover from a failed partial allocation. Under KVM an allocation and free take fewer than 150 cycles at `-O2`. Record the machine, date, workload and command.

**Must catch** freeing the old block before copying its bytes. Reallocation with poisoning must fail the content comparison.

**State** done (#41)

**As built** The [floor](../../src/floor/x86_64/floor.ll) converts pointers and checks the panic flag before entering [the Nitpick runtime](../../src/nucleus/runtime.npk). A root imports `HeapBadHold` from that module to link the allocator. The panic handler imports the error declaration separately. During panic, cleanup does nothing and an allocation stops with status 70. Two boots exercise those paths while the interrupted owner holds the slab lock.

The frame allocator reads the last `poison` word before `--` once, before publishing its free lists. A bare flag enables poisoning. The two allocation calls share a size check. For calloc both factors must be nonnegative and the count must fit the heap limit divided by the width when the width is positive. The product is safe to form after those checks. A failed resize of a live block means exhaustion. A missing old block means a bad owner.

[The guest](../../src/nucleus/heap_probe.npk) runs 200,000 model steps on private storage and another 200,000 through the compiler. A trait object exercises managed allocation and automatic cleanup. Resizes cross every class and order and use guarded areas under fragmentation. Separate boots check the panic name and source line for invalid requests, bad owners and exhaustion. Moving the release before the copy failed the content comparison with poisoning in both guests at both optimization levels on KVM and TCG.

Short slab padding is cleared with four aligned stores inside the fresh slot. Door operation 45 publishes an unlock with an atomic release store. [The IR check](../../scripts/check-heap.py) verifies both sides of the lock and all five compiler calls. Removing the managed call or changing either operation to monotonic ordering failed the check at both levels.

On 2026-12-31 an Intel Xeon Gold 6146 under KVM took a median 94.089 TSC ticks per warm 100-byte allocation and release with poisoning off. Run `scripts/build.sh -O2 tests/kernel/heap_test.npk` then `taskset -c 12 scripts/heap-cost.py` on that host. [The measurement](../../research/2026-12-31-heap.md) records all eleven batches of one million pairs. Reservation support awaits M2.24.

### M2.30 Deferred area release

**After** M2.9

**Files** `src/nucleus/{tokens,areas,edits}.npk`, `src/floor/x86_64/floor.ll`, `tests/kernel/hold_test.npk`

**Do** Queue the return of area tokens and guarded heap blocks while a private root is active. Keep all state required for cleanup available even when no frame can be allocated. Check the exact owner before accepting a return and reject duplicates while queued. Drain at the first safe point when the kernel root is restored. Guard against recursive draining.

Unmap areas in bundles, with one flush for a full gather. Never release a frame before its translation is gone. Keep the token slot and the virtual address out of circulation until invalidation has completed. Keep ordinary allocations and explicit area owners under the M2.9 rules.

**Done when** all cleanup paths of M2.9 still pass. A return with a private root active stays pending until the kernel root is restored. A batch of eight single pages has one flush for the batch. Check that frames and addresses cannot be reused while a translation survives. The host inventory must agree after draining.

**Must catch** returning a detached frame before invalidation. The flush probe must still see it owned.

**State** done (#43)

**As built** An [area descriptor](../../src/nucleus/areas.npk) links both kinds of pending return. This lets guarded heap blocks use the same queue without a token. The token's spare link remains available for other kinds. An accepted return keeps the mapping, exact owner, poison policy and any token slot alive. A second return fails. The private heap interface still refuses a direct release or resize under a private root.

[The root switch](../../src/nucleus/edits.npk) calls the registered Nitpick function on a nonempty queue. The table guard excludes reentry. With interrupts masked, the first pass detaches pages in groups of eight. A final global flush also evicts any private globals. The second pass looks up each predecessor again before retiring the descriptor and releasing the slot or decrementing the large allocation count.

[The hold tests](../../src/nucleus/hold_probe.npk) warm a private global mapping and queue 1, 8, 17 and 65 single-page returns. The flush observer sees 1, 1, 3 and 9 operations respectively. It samples frame ownership at both ends of the eight-page batch. All old addresses fault after the switch. [The heap test](../../src/nucleus/heap_probe.npk) consumes the last free frame before dropping a guarded block and checks its poison on reacquisition.

Moving recycling before invalidation failed the single-page probe in both memory sizes at both levels under KVM and emulation. Replacing the final global flush with a per-page flush failed the same checks. Interrupts and spin locks follow in M2.31.

### M2.31 Releases in interrupts and under locks

**After** M2.30

**Files** `src/nucleus/{tokens,areas,spin}.npk`, `src/floor/x86_64/{entry.asm,floor.ll}`, `tests/kernel/hold_test.npk`

**Do** The end of a hold can come anywhere, including under a lock and in an interrupt. Extend the deferred area returns of M2.30 to these contexts. Keep the exact ownership checks even on reentry. Never wait or allocate during enqueue. Only the innermost locks (level 9000 and up) may be taken and none may be taken recursively. Guard against recursive draining and preserve interrupt state.

Until there are threads, drain deferred work at the first safe point outside interrupts, spin locks and the table guard, with the kernel root active. From M3.32 on, hand work that can wait to a kernel thread.

**Done when** all M2.9 and M2.30 checks still pass. A drop in a nested interrupt or under a spin lock stays pending through the inner return. At the first safe point the mappings disappear, a batch of eight single pages has one flush and the host inventory agrees after draining. Cover guarded heap blocks as well as area tokens. Check interruptions of a registry operation and of a drain.

**Must catch** draining at an inner return. The outer handler or lock holder must still see all pending mappings.

**State** done (#44)

**As built** [The queue](../../src/nucleus/areas.npk) accepts area token and guarded heap returns with IF clear. The registry publishes and unlinks chain entries with interrupts masked, so an interrupted walk or unmap can accept a return without taking the table guard again. [The drain](../../src/nucleus/deferred.npk) requires the kernel root, no interrupt, no spin lock and no table guard. The issued serial bounds the work, including new returns queued during a drain.

[The outermost device interrupt](../../src/floor/x86_64/entry.asm) finishes on the interrupt stack after decrementing the depth. [Unlock](../../src/nucleus/spin.npk) checks for work before restoring IF. The root switch and table guard release check the same conditions. The queue and spin depth are for the boot CPU. The allocator's own critical sections and non-maskable handlers still cannot drop owners.

[The tests](../../src/nucleus/hold_probe.npk) cover nested interrupts, nested locks with IF initially clear or set, an interrupt during ordinary removal and during a drain, and an interrupt under both a lock and a private root. Eight releases use a single global flush. [The heap test](../../src/nucleus/heap_probe.npk) repeats the three return paths without a free frame.

In disposable builds, forcing a drain at the inner interrupt return stopped the outer handler at the pending-owner check. Allowing a drain with one lock left failed the IF-clear case. Both faults were caught under KVM and emulation in both guest sizes at both levels.

### M2.32 Held locks on entry and return

**After** M2.10

**Files** `src/floor/x86_64/`, `src/nucleus/`, `tests/kernel/`

**Read** [Locks](../architecture.md#locks), M1.6 and M2.31

**Do** Store held locks in a 512-byte list with a 32-byte header and fifteen 32-byte entries. An entry has the level and the word's address, and the guard's hold points to it. The header has a bitmap of the entries in use, the highest level among them, and the interrupt flag from before the first lock that turned interrupts off. The list is in a slab of kind `locks`, one for each thread and one for the interrupts of each processor. The pointer at `%gs:0x38` says which is in use. Use the generated CPU offsets. Switch held-lock lists on interrupt entry and restore the interrupted list on return. Keep nesting and non-maskable entries distinct. Provide a boot context before M3.14 supplies separate contexts.

**Done when** a boot test sees separate live lists on the boot CPU and in a handler. A nested device interrupt keeps the handler list. The interrupted list returns intact. Test allocation failure and refuse to end a context with live locks.

**Must catch** restoring the interrupted list after the inner interrupt.

**State** done (#46)

**As built** [Boot](../../src/nucleus/lock_context.npk) installs a pair of zeroed 512-byte slabs before leaving the original stack. The [header and entries](../../src/nucleus/lock_list.npk) are private to the nucleus. The active list is at `%gs:0x38` and the device list at `%gs:0x80`. Installation and removal need the boot CPU with IF clear. Only the tests remove the pair.

[Entry](../../src/floor/x86_64/entry.asm) saves the interrupted pointer in RBX across the outer handler. Nested device interrupts keep the handler's list. Dedicated entries save and clear the pointer. [Return](../../src/nucleus/trap.npk) checks the outgoing interrupt list for live locks and restores the interrupted context before cleanup. A fresh interrupt during cleanup switches lists on the same stack.

[The probes](../../src/nucleus/list_probe.npk) mark entries independently of guard acquisition. They exercise both allocation failures, occupied lists, both initial IF states, a breakpoint, the NMI entry via `int 2`, a leaked interrupt entry and reuse after poisoning. The host checks the final frame records. [The area test](../../tests/kernel/hold_test.asm) interrupts a flush during return cleanup.

In disposable builds, restoring the boot list at the inner return failed both memory sizes at both levels under KVM and emulation. Skipping the fresh switch during cleanup failed the same four area boots on each backend. Omitting the outgoing list check lost the expected panic. The probes also caught a missing rollback and a visible list on NMI entry. A failed probe still publishes the root and free heads for the host inventory.

### M2.33 Spin lock guards

**After** M2.32

**Files** `src/nucleus/lock.npk`, `src/kernel/levels.npk`, `scripts/{test.sh,check-repo.py}`, `tests/refuse/`, `tests/kernel/lock_test.npk`

**Read** [Locks](../architecture.md#locks); `git show prototype-2:src/nucleus/lock.npk`

**Do** `Lock<T>` has a level, a word and the value. `lock_take(@l)` returns `Held<T>`, and `data(@h)` a pointer to the value that lives as long as the guard. Use the lists from M2.32. Remove the compile-only model from M2.10 and run all guard checks against the kernel types.

- The level must be higher than the highest in the list, or the kernel stops with `LockOrder`, and the report names both levels.
- While a spin lock is held, the thread isn't switched (the count at `%gs:0x20`). With a level from 5000 on, interrupts are off as well.
- In an interrupt handler, a level below 5000 stops the kernel.
- Guards may end in any order, because they can be moved. The entry becomes free, and the highest level is found again. The interrupt flag comes back when the last lock that needs it ends, whichever that is.
- A guard ends in the thread that took it, because its entry is in that thread's list. If another thread ends it, the kernel stops. It also stops if a thread ends while it holds a lock, and at the 16th lock.

Use the generated CPU offsets. Keep each 32-byte guard entry distinguishable from its enclosing 512-byte list during hold dispatch. Stop if a context ends with live guards.

**Done when** the M2.10 checks pass against the kernel implementation. Wrong order, the same lock twice, a low level in an interrupt and a 16th lock must panic. Release four locks in all 24 orders and check IF after each release. Leave no held locks after 500 failing calls.

**Must catch** restoring IF as soon as the first interrupt-masking guard ends while another such guard is still live.

**State** done (#47)

**As built** [Single guards](../../src/nucleus/lock.npk) use one live entry each and the compiler's [hold cleanup](../../src/nucleus/tokens.npk). Acquisitions pin the CPU before reading the active list. Levels 5000 through 8999 also take the raw spin lock with IF clear. [Release](../../src/nucleus/unlock.npk) uses the list's saved IF only when the last such guard ends. A slot can be reused out of order. The last guard gives deferred area returns a chance to finish.

[The probes](../../src/nucleus/lock_probe.npk) check 500 error exits, all 24 orders with IF initially clear and set, reuse after filling the list, invalid entry addresses, interrupted code and deferred cleanup. Six misuse boots check the panic reports. The device handler stands in for a second context until threads exist. The two words for the panic report must become per-CPU before SMP. The guard API stays inside the nucleus and compiler tests because [N21](../../research/findings.md#n21-assigning-a-new-guard-while-its-data-is-borrowed) still applies to containing objects.

In disposable builds, restoring IF on the first masking release failed the 24 orders with IF set. Omitting the preemption check drained the pending area too soon. Leaving the count elevated failed the error exits. Replacing the maximum with the last occupied level initially passed. The test now refills two holes and leaves the highest level in slot 1 with slot 13 still occupied. All four faults failed both memory sizes at both optimization levels under KVM and emulation. [The IR check](../../scripts/check-holds.py) also caught weakened atomic ordering on both acquisition and release.

### M2.34 Two locks at the same level

**After** M2.33

**Files** `src/nucleus/lock.npk`, `tests/kernel/lock_test.npk`, `tests/refuse/`

**Do** `lock_two(@a, @b)` takes two of the same level, the lower address first. The same lock twice is refused. Tie both protected pointers to the guard and both locks to its lifetime. Preserve the level, preemption and interrupt checks for single guards.

**Done when** take a pair in both argument orders. Check the order of acquisition, both protected values, automatic cleanup and rejection of equal addresses or different levels. The compiler tests cover both lifetimes.

**Must catch** acquiring the larger address first when it is the first argument.

**State** done (#48)

**As built** [`lock_two`](../../src/nucleus/lock.npk) checks for distinct words, equal levels and room for both entries. It takes the lower word first. Each word uses the single acquisition path with its own slot, preemption count and cleanup. Only the second acquisition may match the highest level. The [accessors](../../tests/accept/paired.npk) follow argument order. The compiler checks both lifetimes. The repository guards `HeldPair` bindings against reassignment. [N22](../../research/findings.md#n22-a-copied-number-can-make-a-returned-borrow-fail) explains the scalar copies in the constructor.

[The probes](../../src/nucleus/lock_probe.npk) check both entry addresses in acquisition order and inspect both words through [assembly](../../tests/kernel/lock_test.asm). They cover both starting IF states at levels 4999 and 5000, error exits, a higher guard that outlives a pair, a pair in an interrupt and the last two slots. Repeated addresses and unequal levels give `InvalidLockPair`. Order and capacity violations give `LockOrder`.

In disposable builds, acquiring in argument order and swapping the protected pointers each failed the pair test at both memory sizes. Omitting the capacity check reported the first word as held when only one slot was free. Allowing equal levels on the first acquisition lost the expected panic. Each fault failed at both optimization levels under KVM and emulation.

### M2.35 Interrupt contention and the cost of a spin guard

**After** M2.34

**Files** `tests/kernel/lock_test.npk`, `src/nucleus/lock.npk`, `scripts/`, `research/`

**Do** Arrange for a timer interrupt that takes the same lock as the interrupted code. The pending interrupt must run only after the last masking guard ends. Verify progress and the final protected value. Measure an uncontended take and release under KVM.

**Done when** the timer and the interrupted code both make progress and the M2.33 and M2.34 checks still pass. A take and release cost fewer than 100 cycles at `-O2` under KVM. Record the measurement.

**Must catch** an interrupt handler that takes the lock which the interrupted code holds: with interrupts left on, the test hangs.

**State** done (#49)

**As built** [The test](../../src/nucleus/lock_probe.npk) publishes a level 5010 lock to [the interrupt handler](../../tests/kernel/lock_test.asm) while IF is clear. The first delivery starts the counter at one. The handler masks IRQ0 between turns and leaves accounting and acknowledgement to the PIC code. Each of 64 turns unmasks the line under two guards, observes a pending request, drops the lower guard and checks the pending bit and IF again. The last release lets the handler take the same lock. The 64 main-loop increments and 65 interrupt increments must alternate and end at 129. The lock stays live until the timer stops and the pointer is cleared.

In disposable builds, leaving interrupts enabled on acquisition and restoring IF on the first release each hung the timer boot until the 30-second timeout at both optimization levels on KVM and in emulation. The ordinary guard boots also run short batches through both benchmark paths.

On 2026-12-31 on an Intel Xeon Gold 6146, `scripts/build.sh -O2 tests/kernel/lock_test.npk` then `taskset -c 12 scripts/guard-cost.py` measured median costs of 72.548 TSC ticks at level 1000 and 77.846 at level 5010 under KVM. [The measurement](../../research/2026-12-31-spin-guards.md) includes the protected increment and compiler cleanup, with all eleven batches for each level.
