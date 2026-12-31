# M2: Memory

The kernel owns all of the machine's memory and hands it out in pieces that can't be lost, given back twice, or used after they are gone. Text and lists of the language work.

**Ends with**: a kernel that prints its memory map, survives writes to its own code as a report, builds and drops a chain of 100,000 shared objects, and has every byte back at the end.

**Read first**: [Address space](../architecture.md#address-space), [Memory](../architecture.md#memory), [Owners](../architecture.md#owners) and [Locks](../architecture.md#locks) in the design; in Intel's manual, volume 3A, "Paging". The prototype: `git show prototype-2:src/nucleus/hold.npk`, `lock.npk`, `ref.npk`, `tokens.npk`, `heap.npk`.

### M2.1 The map of memory

**After** M1.8

**Files** `src/formats/memory_map.npk`, `src/nucleus/boot.npk`, `tests/host/memory_map.npk`

**Read** the [PVH boot protocol](https://xenbits.xen.org/docs/unstable/misc/pvh.html); `hvm_start_info` in Xen's public headers

**Do** Version 1 of the start info has at +40 the physical address of a table of memory ranges, and at +48 their number. Each has 24 bytes: address, size, type, unused. Type 1 is memory, 3 is ACPI's tables, 4 is ACPI's own storage; everything else is not ours.

From that, make a sorted list of ranges without overlaps. Where two overlap, the one that is not memory wins. Round memory inwards to whole frames. Then take away: the first 1 MiB (firmware, and later the start of other processors), the kernel's image, the start info itself, the command line and the modules. Copy the command line and the list of modules first.

Join neighbours of the same kind first. The list has room for 512 ranges. If there are still more, keep the largest pieces of memory and say so in the log.

**Done when** host tests cover ranges out of order, touching, overlapping, empty, one that goes past 2⁶⁴, and 1,000 of them; and a boot with `-m 128M`, `-m 3G` and `-m 6G` (memory on both sides of 4 GiB) prints maps that add up to these sizes.

**Must catch** a module that isn't taken away: the test loads a file of known content and compares it after all memory was written.

**State** open

### M2.2 The first frames

**After** M2.1

**Files** `src/nucleus/early.npk`

**Do** Page tables need frames before there is an allocator. `early_take()` gives one zeroed frame after the other, and `early_run()` a zeroed piece of 2 MiB that begins at a multiple of 2 MiB.

- Until M2.3 has switched the page tables, both take from the largest range below 1 GiB, which `boot.asm` has mapped. After that, they take from all of memory, largest range first. The frame table needs this: it takes 1/128 of memory, which is 8 GiB on a machine with 1 TiB.
- Whatever lies above 16 TiB is cut off here, before anything is counted or mapped, and the log says so.
- Each piece is noted with its purpose, so that M2.4 can mark it as `table` or `reserved`. From then on, both functions stop the kernel.

**Done when** a kernel takes 1,000 frames and three pieces of 2 MiB, all different, aligned and zeroed, before and after the switch; and a call after the end of early boot panics.

**Must catch** a frame that isn't zeroed (fill memory with `0xa5` before, in the test).

**State** open

### M2.3 The final address space

**After** M1.5, M1.13, M2.2

**Files** `src/nucleus/tables.npk`, `src/floor/x86_64/{kernel.ld,boot.asm}`, `tests/kernel/space.npk`

**Do** Build new page tables, then switch `cr3` once.

- The window at `0xffff800000000000`: every range of memory, with 1 GiB pages if the processor has `pdpe1gb`, else 2 MiB, and 4 KiB at the edges. Writable, not executable, global. The firmware's tables are not in it, because they lie in ranges that are not memory. M2.7 has a way to read them.
- The image, with the rights of each part, from symbols that `kernel.ld` provides: code read and run, constants read, data read and written. The same frames are in the window, too. There, code and constants are only read. Otherwise the window would be a way around the protection.
- All 256 upper entries of the root table get a table right away, empty or not, 1 MiB in all. So every address space of a program can copy them once and never has to follow a change.
- Nothing at low addresses, and not the start code either.

Turn on `smep`, `umip` and `pge` where they exist, and `CR0.WP`. The switch is over when the instruction after `mov cr3` runs in the image's mapping, so the old tables can be ordinary memory afterwards.

**Done when** reading address 0, writing to code, writing to constants, writing to code through the window, and running a byte of the data area each end in the right report; and the whole memory can be written and read through the window at `-m 6G`.

**Must catch** a missing "not executable" on the window.

**State** open

### M2.4 The frame table

**After** M2.3

**Files** `src/nucleus/frames.npk`

**Do** One record of 32 bytes for each frame up to the last address of memory, at `0xffffe00000000000`, mapped with 2 MiB pages, and only where there is memory. The parts:

| Bytes | |
| :--- | :--- |
| 0–3 | owners, atomic |
| 4 | kind |
| 5 | order of the block, or class of the slab |
| 6–7 | flags |
| 8–15, 16–23 | depend on the kind: a slab's bitmap; the lock of a page table and its number of entries; or a file and the number of a page in it. This number has at most 51 bits, and the 13 above it count how many devices use the page at the moment ([M9.16](09-devices.md)) |
| 24–31 | neighbours in a list, as two frame numbers of 32 bits |

`frame_of(address)` answers for an address in the window, and fails for any other. A frame number has 32 bits, which is enough for 16 TiB. If a machine has more, use the first 16 TiB and say so.

**Done when** the numbers of frames per kind add up to the memory map, at `-m 128M` and `-m 6G`.

**Must catch** a hole between two ranges that is counted as memory.

**State** open

### M2.5 Blocks of frames

**After** M2.4

**Files** `src/nucleus/{frames,spin}.npk`, `tests/kernel/frames_test.npk`

**Read** Knowlton, "A Fast Storage Allocator", 1965, or any description of buddy allocation

**Do** `frames_take(order, zone)` gives 2^order frames, for orders 0 to 10, or 0 if there are none. `frames_give(first, order)` takes them back and joins free halves. Two zones, `low` for the first 4 GiB and `any`, which takes from high memory first. Free blocks are in one list for each order, linked by the records.

`spin.npk` has the simplest lock, for the inside of the nucleus: a word, taken with interrupts off, given back with the old interrupt flag. Frames use one lock. It is the innermost of all, so nothing is called while it is held.

Giving back a frame that is free, or with another order than it was taken with, stops the kernel with `FrameBadGive`.

**Done when** a test takes and gives blocks in 100,000 random steps and compares with a simple model, then gives everything back and finds only blocks of order 10 and the edges; both mistakes above are refused.

**Must catch** two halves that aren't joined.

**State** open

### M2.6 Changing page tables

**After** M2.5

**Files** `src/nucleus/tables.npk`

**Do** `table_enter(root, address, frame, rights)`, `table_remove`, `table_change`, `table_look`. Rights are a type of their own, made from names: read, write, run, user, uncached, write-combining. Entries of tables that aren't there yet are made on the way. Each table counts its entries in its frame's record, so an empty one can be given back. The tables of the 256 upper entries of the root stay forever, even when they are empty, because every address space has a copy of these entries.

What was removed may still be in the processor's memory of translations (TLB). So `table_remove` doesn't return the frame. It puts it into a `Gather`, and only `gather_finish` flushes, and then gives the frames back. The same goes for:

- a table that became empty, because the processor remembers parts of the way through the tables, too;
- a right that was taken away, or a frame that was replaced by another.

Kernel addresses are global, and a write to `cr3` leaves them alone. They are flushed one by one with `invlpg`, or all together by turning `CR4.PGE` off and on again. With one processor all this is a detail. With several, the wrong order is a hole, so do it right from the start.

Set up the page attribute table: entry 1 is write-combining instead of write-through, entry 0 stays write-back, 2 and 3 uncached.

**Done when** a random sequence of 50,000 changes agrees with a simple model, all tables are given back at the end, and an address that was removed faults.

**Must catch** a flush that is left out: the test reads the address right after removing it, once with a global page and once with an ordinary one.

**State** open

### M2.7 Areas

**After** M2.6

**Files** `src/nucleus/areas.npk`

**Do** An area is a range of kernel addresses from `0xffffc00000000000` on, whose pages need not lie together in memory: for stacks, for registers of devices, for tables of more than 4 MiB. There is an unmapped page before and after each. `area_new(pages, what)` gets frames for it, `area_of_device(physical, size, caching)` maps a device's registers and refuses any range that is memory.

Addresses are handed out in sizes of powers of two, each with its own part of the 32 TiB and a list of free places. There is no heap yet, so this list lies in frames taken for it. `area_of(address)` says to which area an address belongs. An address isn't used again before 256 others of its size were, so that a stale pointer hits nothing.

`firmware_copy(physical, into)` reads what firmware left behind, such as ACPI's tables: it maps the pages for a moment, only for reading, and copies them. It refuses memory of our own above 1 MiB, so it is no way around the rights of the window. With QEMU 10.2.1 the first table is at `0xf5290` and the next one in the last 128 KiB of memory, both in ranges that the map calls reserved. So the type of the range says nothing about what is in it.

Move the boot stack, the interrupt stack and the four stacks of [M1.2](01-machine.md) into areas.

**Done when** a stack that runs past its end, with a frame that skips the limit check (assembly in the test), ends in a report that says "past the end of a stack"; 10,000 areas can be made and dropped; and `firmware_copy` finds the letters `RSD PTR ` in the first MiB, and refuses an address in the middle of memory.

**Must catch** a missing guard page.

**State** open

### M2.8 The heap

**After** M2.5, M2.7

**Files** `src/nucleus/heap.npk`, `src/floor/x86_64/floor.ll`, `tests/kernel/heap_test.npk`

**Do** The compiler calls `npk_alloc`, `npk_alloc_managed`, `npk_calloc`, `npk_ralloc` and `npk_dalloc`. Behind them are slabs: one frame each, full of blocks of one size. The sizes are 32, 48, 64, 96, 128, 192, 256, 384, 512, 768, 1,024, 1,360, 2,048 and 4,096. No slab has more than 128 blocks, so two words of the frame's record are the bitmap of the free ones. Nothing is stored in the blocks or before them.

Even the largest size has slabs of one frame. So the heap never needs several free frames in a row, which are the first thing to go when memory gets scarce.

- Taking: the first slab of the size that has a free block, else a new one. Slabs are of the kinds `blocks`, `cells`, `tokens` or `locks`, each with lists of its own.
- Above 4,096 bytes: 2ⁿ frames of kind `large` in a row, up to 4 MiB. If there are none in a row, an area of single frames. More than 4 MiB, a negative size, or an overflow in `npk_calloc` stops the kernel (`HeapBadRequest`).
- Giving back: an address in the window leads to the frame's record, and the record to the size. One in the areas leads to its area ([M2.7](#m27-areas)), which must be one of the heap's, and the address its beginning. Then all of this is checked: the kind, that the address is the beginning of a block, that the block's number is below the number of blocks, and that it isn't free already. If anything is wrong, the kernel stops (`HeapBadHold`). So does giving back address 0.
- The compiler counts on the rest of its own runtime's behaviour: a request for 0 bytes gets a block of its own. `npk_ralloc` of address 0 is a plain request, a new size below 1 is refused, and otherwise it keeps the smaller of the two sizes in bytes. `npk_calloc` gives zeros.
- An empty slab is given back if its size has more than two of them.
- `heap_live()` counts blocks for tests.

A freed block is filled with `0xdd` when the command line says `poison`.

**Done when** random work against a model, 200,000 steps, ends with nothing alive; a second `dalloc`, one with address 0, one with an address in the middle, one behind the last block of a slab, one with an address that isn't in the heap, and one with the address of a stack are refused; a block that grows and shrinks through all sizes with `npk_ralloc` keeps what was in it; with every second frame taken, a block of 1 MiB is still possible; at `-O2` a pair of alloc and free takes less than 150 cycles under KVM (the prototype needed 96).

**Must catch** a bitmap that marks the wrong block, which the model finds as two owners of one address.

**State** open

### M2.9 Holds

**After** M2.7, M2.8

**Files** `src/nucleus/{hold,tokens}.npk`, `src/floor/x86_64/floor.ll`, `tests/kernel/hold_test.npk`

**Read** [Owners that give something back](../../research/2026-12-31-a-kernel-in-nitpick.md#owners-that-give-something-back); `git show prototype-2:src/nucleus/hold.npk`

**Do** A hold is a `string` that owns: its text is the address of the thing, its capacity is 1, and its length is the address without the top bit, so that it can be read back. When it goes away, the compiler calls `npk_dalloc` with the address. The floor passes that to `let_go(address)` in `tokens.npk`, which looks up the kind of the frame and calls the module it belongs to. An address outside of the window is a large block of the heap, which lies in an area.

For rare things there are **tokens**: blocks of 48 bytes in a slab of that kind, with a number that says what it is, and four words. `token_new(what, a, b, c, d)` returns the hold. Areas are the first users; ports, interrupts, timers and memory for devices follow. The list of what a token can be is in `tokens.npk`, in one place.

The end of a hold can come anywhere: under a lock, in an interrupt, in the middle of a failure. So `let_go` takes only the innermost locks (level 9000 and up) and never waits. What needs more is put on a list for later, and a thread of the kernel does it, from M3.10 on. Areas are the first example. Their addresses are unmapped in bundles, with one flush for all of them, and are used again only after that. Until there are threads, `let_go` does this work at once.

Holds are only made in the nucleus. The types that contain one keep it `hidden`.

**Done when** each kind is given back once: at the end of a block, on `fail`, on `relay`, when it is overwritten in a field, when a `List` that has it goes away, and when it is moved into a function; `heap_live` is the same as before each time.

**Must catch** a capacity of 0: nothing is given back, and the count says so.

**State** open

### M2.10 Locks that end by themselves

**After** M1.6, M2.9

**Files** `src/nucleus/lock.npk`, `src/kernel/levels.npk`, `scripts/check-repo.py`, `tests/kernel/lock_test.npk`

**Read** [Locks](../architecture.md#locks); `git show prototype-2:src/nucleus/lock.npk`

**Do** `Lock<T>` has a level, a word and the value. `lock_take(@l)` returns `Held<T>`, and `data(@h)` a pointer to the value that lives as long as the guard. Who holds what is in a list of 512 bytes: a header and 15 entries, 32 bytes each. An entry has the level and the word's address, and the guard's hold points to it. The header has a bitmap of the entries in use, the highest level among them, and the interrupt flag from before the first lock that turned interrupts off. The list is in a slab of kind `locks`, one for each thread and one for the interrupts of each processor. The pointer at `%gs:0x38` says which is in use.

- The level must be higher than the highest in the list, or the kernel stops with `LockOrder`, and the report names both levels.
- While a spin lock is held, the thread isn't switched (the count at `%gs:0x20`). With a level from 5000 on, interrupts are off as well.
- In an interrupt handler, a level below 5000 stops the kernel.
- `lock_two(@a, @b)` takes two of the same level, the lower address first. The same lock twice is refused.
- Guards may end in any order, because they can be moved. The entry becomes free, and the highest level is found again. The interrupt flag comes back when the last lock that needs it ends, whichever that is.
- A guard ends in the thread that took it, because its entry is in that thread's list. If another thread ends it, the kernel stops. It also stops if a thread ends while it holds a lock, and at the 16th lock.

`check-repo.py` refuses an assignment to a local of type `Held` or `Ref` after its declaration.

**Done when** the misuses in the research note have a test each that must not compile: `tests/refuse/*.npk`, with the expected code of the compiler in the first line, and a new stage of `test.sh` that tries them all; wrong order, twice the same, a low level in an interrupt handler, and a 16th lock panic; four locks end in each of the 24 possible orders, and the interrupt flag is right after every step; 500 functions that fail while holding a lock leave none behind; a pair costs less than 100 cycles at `-O2` under KVM.

**Must catch** an interrupt handler that takes the lock which the interrupted code holds: with interrupts left on, the test hangs.

**State** open

### M2.11 Shared objects

**After** M2.10

**Files** `src/nucleus/ref.npk`, `scripts/check-repo.py`, `tests/kernel/ref_test.npk`

**Read** [a shared object](../patterns.md#a-shared-object); `git show prototype-2:src/nucleus/ref.npk`

**Do** `Kept<T>`, `Ref<T>`, `ref_new`, `ref_copy`, `ref_from`, `keep`, `owners`, `none`, as in the prototype, with cells in slabs of their own.

When the last owner goes, the cell joins the thread's list of dying objects, whose head is in the header of its list of locks. If no spin lock is held and this is no interrupt, a loop takes them apart, one after the other. Otherwise that happens when the last spin lock ends. So a long chain needs no deep stack, and taking apart never happens under a spin lock. The list belongs to the thread, so nobody else sees it half done, even if the thread is interrupted or moves to another processor. An interrupt has a list, too, and hands it to a thread of the kernel (M3.10).

A count that would pass 2³¹ stops the kernel, so it can't wrap to zero.

New rules for `check-repo.py`:

- A type with `impl:X:Shared` has only fields that are `fixed`, `atomic<…>`, `Lock<…>`, `SleepLock<…>`, `Once<…>` or `Published<…>`. A `hidden dyn` field is allowed, too, if its module never assigns it ([why it isn't `fixed`](../patterns.md#a-trait-object)).
- What is behind a `dyn` is shared as well. So each type that implements such a trait obeys the first rule itself. The exceptions are traits whose objects only one thread uses, such as `Job`. They are in a short list in the script, with the function that makes sure of it.
- The accessor line has exactly its form, with one type name in all three places, and is the only place with `#wild_ptr` outside of the nucleus.

**Done when** the prototype's test passes with the new heap: 3,000 random look-ups, all blocks back, a chain of 100,000; an object whose last owner goes under a lock is still there until the lock ends, and gone right after; the rules refuse a shared type with a plain `int64` field, a `hidden dyn` field that is assigned, a type with a plain field behind a `dyn`, and an accessor with two different names.

**Must catch** the loop replaced by a recursion: the chain ends in `StackExhausted`.

**State** open

### M2.12 When memory runs out

**After** M2.11

**Files** `src/nucleus/reserve.npk`, `src/nucleus/heap.npk`, `tests/kernel/reserve_test.npk`

**Read** [Running out](../architecture.md#memory), decision [D05](../decisions.md#d05-every-small-allocation-succeeds-every-large-one-can-fail)

**Do** The last frames are kept for small blocks of the heap. `min` is 1/256 of memory, at least 2 MiB and at most 64 MiB. Below `min`, `frames_take` answers 0 to everybody except the heap's slabs, the thread that reclaims memory, and threads that are being killed.

- `reserve_check()` compares the number of free frames with `min`. It is called before each system call, before each page fault is handled, and in every loop that allocates for each item of a list a user controls. If there is too little, it wakes the thread that reclaims, waits, and in the end kills a program. Reclaiming and killing come later ([M10.2](10-storage.md), [M10.21](10-storage.md)). Until then it fails with `NoMemory`: a system call answers `ENOMEM`, and a page fault ends the program.
- The heap makes the same check by itself when it needs a new slab, if the thread holds no lock and this is no interrupt. So a loop that somebody forgot waits, too, and doesn't eat the reserve.
- `heap_keep(size)` takes a block of this size, or fails with `NoMemory`. The thread's next request for this size gets exactly this block. To ask first and take later would leave a gap, in which another thread takes the last one. What it returns is an owner: if nobody has asked for the block when that goes away, the heap gets it back.
- `list_try::<T>(count)` keeps a block, and only then calls `list_init`, which allocates exactly once (tried with `2ab8d2c4`). `list_grow_try(@list, count)` does the same before `list_reserve`. It has to compute the size that `list_reserve` will ask for: nothing if there is room; exactly `count` elements if the list has no block yet; else the capacity, doubled until it is enough. Both refuse a size that overflows, and fail instead of stopping.
- `Bytes` is a block of up to 4 MiB with an owner, from `bytes_new(size)`, which can fail. It has a slice view.

**Done when** a kernel with `-m 64M` asks for `Bytes` until it is refused, and can then still make 10,000 small shared objects; asking for a list of 2⁶⁰ elements is refused, not a panic; a list that keeps growing by `list_grow_try` is refused at some point, and is still whole; and no kept block is left over after 100,000 random requests.

**Must catch** `min` set to 0: the small objects end in `HeapOom`.

**State** open

### M2.13 Text and lists

**After** M2.8

**Files** `scripts/{build.sh,toolchain.sh}`, `src/floor/strings.txt`, `tests/kernel/text_test.npk`

**Do** Text functions like `npk_string_concat` are in the compiler's runtime, under the same license as npkos. Don't copy them. The build takes the functions named in `strings.txt` out of the pinned compiler's `runtime/npkrt.ll` with `llvm-extract`, and links them. If an extracted function calls something that the kernel must provide itself, the linker names it, and the build stops.

Text in backquotes, `string_concat`, `string_slice`, comparisons and `List` then work, and stop the kernel only when the reserve is empty.

**Done when** the test covers each function in `strings.txt`, and a compiler update that adds a new dependency is noticed by the build.

**Must catch** a name missing in `strings.txt`.

**State** open

### M2.14 Pages with an owner

**After** M2.6, M2.9

**Files** `src/nucleus/page.npk`, `tests/kernel/page_test.npk`

**Do** `Page` is 2ⁿ frames with one owner: `page_new(order, zone)` can fail, and the frames are zeroed. There are two views, because the difference matters to the compiler:

- `page_bytes(@p)` is a slice, for memory that only the kernel changes.
- `page_read(@p, offset, into)` and `page_write(@p, offset, from)` copy. For memory that a program or a device can change at the same time, only these are right. A slice would let the compiler read a byte twice and get two answers. `SharedPage` is the type that has only these.

`page_share(move p)` turns a `Page` into a `SharedPage`. It never goes back.

**Done when** the slice can't outlive the page (tests in `tests/refuse/`), offsets at and past the end are refused, and dropping the page gives the frames back.

**Must catch** a frame given out twice while its page is still owned.

**State** open

### M2.15 Containers

**After** M1.8

**Files** `src/structures/{ids,tree,table,ring,bits}.npk`, `tests/host/`

**Do** Safe containers without raw memory, for the whole kernel:

| | For | How |
| :--- | :--- | :--- |
| `Bits` | sets of small numbers | words in a list; `first_free(from)`, `next_set(from)` |
| `Ids<T>` | descriptors, process numbers | a `Bits` and a list; the lowest free number, as Linux gives them |
| `Tree<T>` | mappings, timers, runnable threads, pages of a file | a B+ tree with keys of 64 bits, 32 per node; nodes in a list, linked by their index; `at_or_before(key)`, `after(key)`, ranges |
| `Table<T>` | names, sockets | open addressing with keys of 64 bits; names are hashed with SipHash-2-4 and a random key, so that nobody can choose names that collide. It can still happen, so `first(key)` and `next(…)` hand out every entry with a key, and the caller compares the names |
| `Ring<T>` | queues | fixed size, chosen when it is made |

An owner can be moved from one place of a `T?[32]` into the next, also in generic code, so nodes can keep their values in arrays (tried with `2ab8d2c4`).

These modules import nothing from the nucleus, so they can't ask whether there is memory. Instead, `room(@c)` says how many bytes the next growth takes, always as one block, and 0 if there is still a free place. `grow(@c)` allocates them. An insertion into a full container fails with `Full`. The kernel calls `room`, `heap_keep` ([M2.12](#m212-when-memory-runs-out)) and `grow`, in this order, and again until `room` says 0: `Ids<T>` has two lists, and each call of `grow` lets one of them grow.

**Done when** each container passes 1,000,000 random steps against a simple model on the host, at both levels, with a hash that gives only four different values in one of the runs; no container allocates outside of `grow`; and SipHash passes the vectors of its paper.

**Must catch** a node of the tree that is split at the wrong place.

**State** open
