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

The list has room for 128 ranges. If there are more, keep the largest and say so in the log.

**Done when** host tests cover ranges out of order, touching, overlapping, empty, one that goes past 2⁶⁴, and 200 of them; and a boot with `-m 128M`, `-m 3G` and `-m 6G` (memory on both sides of 4 GiB) prints maps that add up to these sizes.

**Must catch** a module that isn't taken away: the test loads a file of known content and compares it after all memory was written.

**State** open

### M2.2 The first frames

**After** M2.1

**Files** `src/nucleus/early.npk`

**Do** Page tables need frames before there is an allocator. `early_take()` gives one zeroed frame after the other from the largest range below 1 GiB, which `boot.asm` has mapped, and counts them. When M2.4 builds the frame table, these frames are `reserved` or `table`, and `early_take` stops the kernel from then on.

**Done when** a kernel takes 1,000 frames, all different and zeroed, and a call after the end of early boot panics.

**Must catch** a frame that isn't zeroed (fill memory with `0xa5` before, in the test).

**State** open

### M2.3 The final address space

**After** M2.2, M1.5, M1.13

**Files** `src/nucleus/tables.npk`, `src/floor/x86_64/{kernel.ld,boot.asm}`, `tests/kernel/space.npk`

**Do** Build new page tables, then switch `cr3` once.

- The window at `0xffff800000000000`: every range of memory and of ACPI's tables, with 1 GiB pages if the processor has `pdpe1gb`, else 2 MiB, and 4 KiB at the edges. Writable, not executable, global.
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
| 8–15, 16–23 | depend on the kind: a slab's bitmap, or a file and a page number |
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

**Do** `table_enter(root, address, frame, rights)`, `table_remove`, `table_change`, `table_look`. Rights are a type of their own, made from names: read, write, run, user, uncached, write-combining. Entries of tables that aren't there yet are made on the way. Each table counts its entries in its frame's record, so an empty one is given back.

What was removed may still be in the processor's memory of translations (TLB). So `table_remove` doesn't return the frame. It puts it into a `Gather`, and only `gather_finish` flushes, and then gives the frames back. With one processor this is a detail. With several, the wrong order is a hole, so do it right from the start.

Set up the page attribute table: entry 1 is write-combining instead of write-through, entry 0 stays write-back, 2 and 3 uncached.

**Done when** a random sequence of 50,000 changes agrees with a simple model, all tables are given back at the end, and an address that was removed faults.

**Must catch** a flush that is left out: the test reads the address right after removing it.

**State** open

### M2.7 Areas

**After** M2.6

**Files** `src/nucleus/areas.npk`

**Do** An area is a range of kernel addresses from `0xffffc00000000000` on, whose pages need not lie together in memory: for stacks, for registers of devices, for tables of more than 4 MiB. There is an unmapped page before and after each. `area_new(pages, what)` gets frames for it, `area_of_device(physical, size, caching)` maps a device's registers and refuses any range that is memory.

Addresses are handed out in sizes of powers of two, each with its own part of the 32 TiB and a list of free places. An address isn't used again before 256 others of its size were, so that a stale pointer hits nothing.

Move the boot stack, the interrupt stack and the three fault stacks into areas.

**Done when** a stack that runs past its end, with a frame that skips the limit check (assembly in the test), ends in a report that says "past the end of a stack"; and 10,000 areas can be made and dropped.

**Must catch** a missing guard page.

**State** open

### M2.8 The heap

**After** M2.5

**Files** `src/nucleus/heap.npk`, `src/floor/x86_64/floor.ll`, `tests/kernel/heap_test.npk`

**Do** The compiler calls `npk_alloc`, `npk_alloc_managed`, `npk_calloc`, `npk_ralloc` and `npk_dalloc`. Behind them are slabs: one frame, or up to eight for large blocks, full of blocks of one size. The sizes are 32, 48, 64, 96, 128, 192, 256, 384, 512, 768, 1,024, 1,360, 2,048 and 4,096. No slab has more than 128 blocks, so two words of its first frame's record are the bitmap of the free ones. Nothing is stored in the blocks or before them.

- Taking: the first slab of the size that has a free block, else a new one. Slabs are of the kinds `blocks`, `cells`, `tokens` or `locks`, each with lists of its own.
- Above 4,096 bytes: 2ⁿ frames of kind `large`, up to 4 MiB. More, a negative size, or an overflow in `npk_calloc` stops the kernel (`HeapBadRequest`).
- Giving back: the address leads to the record, the record to the size. A block that is already free, or an address that isn't the beginning of a block, stops the kernel (`HeapBadHold`).
- An empty slab is given back if its size has more than two of them.
- `heap_live()` counts blocks for tests.

A freed block is filled with `0xdd` when the command line says `poison`.

**Done when** random work against a model, 200,000 steps, ends with nothing alive; a second `dalloc`, one with an address in the middle, and one with an address that isn't in the heap are refused; at `-O2` a pair of alloc and free takes less than 150 cycles under KVM (the prototype needed 96).

**Must catch** a bitmap that marks the wrong block, which the model finds as two owners of one address.

**State** open

### M2.9 Holds

**After** M2.8

**Files** `src/nucleus/{hold,tokens}.npk`, `src/floor/x86_64/floor.ll`, `tests/kernel/hold_test.npk`

**Read** [Owners that give something back](../../research/2026-12-31-a-kernel-in-nitpick.md#owners-that-give-something-back); `git show prototype-2:src/nucleus/hold.npk`

**Do** A hold is a `string` that owns: its text is the address of the thing, its capacity is 1, and its length is the address without the top bit, so that it can be read back. When it goes away, the compiler calls `npk_dalloc` with the address. The floor passes that to `let_go(address)` in `tokens.npk`, which looks up the kind of the frame and calls the module it belongs to.

For rare things there are **tokens**: blocks of 48 bytes in a slab of that kind, with a number that says what it is, and four words. `token_new(what, a, b, c, d)` returns the hold. Areas are the first users; ports, interrupts, timers and memory for devices follow. The list of what a token can be is in `tokens.npk`, in one place.

Holds are only made in the nucleus. The types that contain one keep it `hidden`.

**Done when** each kind is given back once: at the end of a block, on `fail`, on `relay`, when it is overwritten in a field, when a `List` that has it goes away, and when it is moved into a function; `heap_live` is the same as before each time.

**Must catch** a capacity of 0: nothing is given back, and the count says so.

**State** open

### M2.10 Locks that end by themselves

**After** M2.9, M1.6

**Files** `src/nucleus/lock.npk`, `src/kernel/levels.npk`, `scripts/check-repo.py`, `tests/kernel/lock_test.npk`

**Read** [Locks](../architecture.md#locks); `git show prototype-2:src/nucleus/lock.npk`

**Do** `Lock<T>` has a level, a word and the value. `lock_take(@l)` returns `Held<T>`, and `data(@h)` a pointer to the value that lives as long as the guard. Who holds what is in a list of 16 entries of 32 bytes: level, the word's address, the interrupt flag from before, unused. The guard's hold points to its entry. The list is in a slab of kind `locks`, one for each thread and one for the interrupts of each processor. The pointer at `%gs:0x38` says which is in use.

- The level must be higher than the one of the last entry, or the kernel stops with `LockOrder`, and the report names both levels.
- While a spin lock is held, the thread isn't switched (the count at `%gs:0x20`). With a level from 5000 on, interrupts are off as well.
- In an interrupt handler, a level below 5000 stops the kernel.
- `lock_two(@a, @b)` takes two of the same level, the lower address first. The same lock twice is refused.
- Guards may end in any order, because they can be moved. The entry is cleared, and the list gets shorter when its last entries are clear. The interrupt flag comes back when the last lock of that kind ends.

`check-repo.py` refuses an assignment to a local of type `Held` or `Ref` after its declaration.

**Done when** the misuses in the research note have a test each that must not compile: `tests/refuse/*.npk`, with the expected code of the compiler in the first line, and a new stage of `test.sh` that tries them all; wrong order, twice the same, and a low level in an interrupt handler panic; 500 functions that fail while holding a lock leave none behind; a pair costs less than 100 cycles at `-O2` under KVM.

**Must catch** an interrupt handler that takes the lock which the interrupted code holds: with interrupts left on, the test hangs.

**State** open

### M2.11 Shared objects

**After** M2.10

**Files** `src/nucleus/ref.npk`, `scripts/check-repo.py`, `tests/kernel/ref_test.npk`

**Read** [a shared object](../patterns.md#a-shared-object); `git show prototype-2:src/nucleus/ref.npk`

**Do** `Kept<T>`, `Ref<T>`, `ref_new`, `ref_copy`, `ref_from`, `keep`, `owners`, `none`, as in the prototype, with cells in slabs of their own.

When the last owner goes, the cell joins the processor's list of dying objects. If no spin lock is held and this isn't an interrupt, a loop takes them apart, one after the other. Otherwise that happens when the last spin lock ends, or at the end of the interrupt. So a long chain needs no deep stack, and taking apart never happens under a lock.

A count that would pass 2³¹ stops the kernel, so it can't wrap to zero.

New rules for `check-repo.py`: a type with `impl:X:Shared` has only fields that are `fixed`, `atomic<…>`, `Lock<…>`, `SleepLock<…>`, `Once<…>` or `Published<…>`; the accessor line has exactly its form, with one type name in all three places, and is the only place with `#wild_ptr` outside of the nucleus.

**Done when** the prototype's test passes with the new heap: 3,000 random look-ups, all blocks back, a chain of 100,000; an object whose last owner goes under a lock is still there until the lock ends, and gone right after; the rules refuse a shared type with a plain `int64` field and an accessor with two different names.

**Must catch** the loop replaced by a recursion: the chain ends in `StackExhausted`.

**State** open

### M2.12 When memory runs out

**After** M2.11

**Files** `src/nucleus/reserve.npk`, `src/nucleus/heap.npk`, `tests/kernel/reserve_test.npk`

**Read** [Running out](../architecture.md#memory), decision [D05](../decisions.md#d05-every-small-allocation-succeeds-every-large-one-can-fail)

**Do** The last frames are kept for small blocks of the heap. `min` is 1/256 of memory, at least 2 MiB and at most 64 MiB. Below `min`, `frames_take` answers 0 to everybody except the heap's slabs.

- `reserve_check()` compares the number of free frames with `min`. It is called before each system call, before each page fault is handled, and in every loop that allocates for each item of a list a user controls. If there is too little, it wakes the thread that reclaims, waits, and in the end kills a program. Reclaiming and killing come later ([M10.2](10-storage.md)); until then it stops the kernel with a clear message.
- `heap_can(size)` says whether a block of this size is possible without touching the reserve.
- `list_try::<T>(count)` checks that, and only then calls `list_init`. It fails with `NoMemory` instead of stopping.
- `Bytes` is a block of up to 4 MiB with an owner, from `bytes_new(size)`, which can fail. It has a slice view.

**Done when** a kernel with `-m 64M` asks for `Bytes` until it is refused, and can then still make 10,000 small strings; asking for a list of 2⁶⁰ elements is refused, not a panic.

**Must catch** `min` set to 0: the small strings end in `HeapOom`.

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

**After** M2.9, M2.6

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
| `Table<T>` | names, sockets | open addressing with keys of 64 bits; names are hashed with SipHash-2-4 and a random key, so that nobody can choose names that collide |
| `Ring<T>` | queues | fixed size, chosen when it is made |

An owner can be moved from one place of a `T?[32]` into the next, also in generic code, so nodes can keep their values in arrays (tried with `2ab8d2c4`).

Every function that can grow has a form that can fail, built on `list_try`. For host tests the same function comes from a small module that always says yes.

**Done when** each container passes 1,000,000 random steps against a simple model on the host, at both levels, and SipHash passes the vectors of its paper.

**Must catch** a node of the tree that is split at the wrong place.

**State** open
