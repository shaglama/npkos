# Working on npkos

For everyone who changes this repository, human or not. The [README](README.md) says what npkos is.

## Rules

1. **Change only this repository.** The compiler, npkasm, npkld and all other projects are read-only from here. Write down what you find out about them in [research/findings.md](research/findings.md).
2. **Every change comes by pull request,** and CI must pass before it is merged. Nobody pushes to `main`.
3. **Safety, then correctness, then speed.** Never trade one of the first two for the third.
4. **Never make a check weaker to get past it.** A test that fails has found something. If the test itself is wrong, say why in the commit.
5. **Do not carry anything over from Linux's source.** It is under the GPL, version 2, and npkos is under the Apache License 2.0. Work from manual pages, processor and device manuals, published standards, the constants and structures of the user-space headers, and from what a running Linux does.
6. **Say what is true.** The README and the comments describe what the code does today. A measurement comes with the machine, the command and the date.

## What to do

The work is divided into cards in [roadmap/](roadmap/README.md). [STATUS.md](roadmap/STATUS.md) says where we are, and [how to take a card](roadmap/README.md#how-to-take-a-card) goes through it step by step. Before you write code, read [patterns.md](roadmap/patterns.md): it has forms that are known to compile and work.

## Commands

| | |
| :--- | :--- |
| `scripts/roadmap.py next` | the cards that can be started now; `show M1.1` prints one, `progress` counts |
| `scripts/layout.py` | regenerate the assembly, IR and Nitpick layouts after editing `src/floor/x86_64/layout.toml` |
| `scripts/abi.py` | regenerate the Linux ABI modules from `abi/*.toml` and verify with `scripts/abi.py --check` |
| `scripts/failsafe.py ROOT…` | update the marked error arms after `scripts/toolchain.sh`. Add `--check` to report stale roots without writing |
| `scripts/test.sh` | all checks, as in CI |
| `scripts/plant.py [NAME]` | replay one [planted fault](tests/faults/) or the whole nightly set. Use `--check` to check definitions and edit sites without building |
| `scripts/stack-sizes.py` | recheck the last full kernel build and compare its largest frames with `origin/main` or local `main` |
| `scripts/build.sh -O2 src/npkos.npk` | one kernel, as `build/O2/npkos.elf` |
| `scripts/build.sh --setup -O2 src/npkos.npk` | also build and check `build/O2/bzImage` |
| `scripts/make-image.py -O2 --setup --boot` | repackage the built kernel and run all three setup entries in Q35 |
| `scripts/build.sh --efi -O2 src/npkos.npk` | also build and check `build/O2/BOOTX64.EFI` |
| `scripts/make-image.py -O2 --boot` | repackage the built kernel and check the fallback path and returns in OVMF |
| `scripts/make-image.py -O2 --boot-managers` | run just GRUB EFI and systemd-boot with the pinned OVMF |
| `scripts/make-image.py -O2 --boot-compare` | compare PVH, setup and EFI handoffs and the first physical allocations |
| `scripts/run.sh WORDS` | build and boot, with the serial port on the terminal |
| `scripts/boot-test.py -O2 stack` | only the boots at `-O2` whose names contain "stack" |
| `scripts/boot-test.py --cpu qemu64,-nx selectors` | check the setup of a processor without NX |
| `scripts/boot-test.py --kvm --repeat 5 stack` | run each matching boot five times with the host CPU |
| `scripts/boot-test.py --kvm --full-sweep` | check every free frame on a host with room for a 6 GiB guest |
| `scripts/heap-cost.py` | time the built `-O2` heap test on KVM, with one million allocation and release pairs per sample |
| `scripts/guard-cost.py` | time the built `-O2` lock test on KVM, with one million guarded increments per sample at each level |
| `scripts/turn-share.py` | measure three busy workers in the built `-O2` preemption test on KVM for two seconds |
| `scripts/host-test.sh` | build and run the host tests at both levels |
| `scripts/host-test.sh -O2 tests/host/efi_map_test.npk` | build and run one host test at one level |
| `scripts/compile-test.py` | check the pinned compiler's acceptances and refusals |
| `scripts/toolchain.sh` | build or verify the pinned compiler, assembler and linker in `.tools/` |

LLVM 20.1.8 is expected in `/usr/lib/llvm-20/bin`; set `LLVM_BIN` for another place. All versions are pinned in [.github/ci/pins.env](.github/ci/pins.env).

## Where code belongs

- **`src/floor/`** is assembly and LLVM IR, trusted by everything. Put something here only if Nitpick cannot express it.
- **`src/nucleus/`** is Nitpick that may use `wild`, `sys`, `#wild_ptr` and their relatives. Every function it offers outside the nucleus must preserve memory for every call that compiles. Fields that a caller must not touch are `hidden` or `sealed`.
- **Everything else** uses only what the nucleus offers. `scripts/check-repo.py` checks this.

A new operation of the machine gets a number in `src/nucleus/door.npk`, a case in `npk_sys6` in `src/floor/x86_64/floor.ll`, and a function in the nucleus. The check compares the numbers. Only the nucleus may import from the door, except for the error `DoorMismatch`. Drivers use [ports.npk](src/nucleus/ports.npk). Add a range there only for a known device, with its permitted widths and a check that every byte belongs to the claim.

[Raw frame operations](src/nucleus/buddy.npk), [spin locks](src/nucleus/spin.npk), [page table edits](src/nucleus/edits.npk) and [guarded areas](src/nucleus/areas.npk) are private to the nucleus. The repository check rejects imports from outside and public re-exports. A frame number alone cannot authorize a public release. Keep the frame lock innermost and never call an allocator or another subsystem while holding it.

[Owned pages](src/nucleus/page.npk) require `prepare_blocks`. Import `Zone` from the page module. End the scope of every `page_bytes(@p)` slice before `raw page_share(move(p))`. Only the private page can lend a slice. Keep the shared owner alive until all external access has stopped. Its checked copies sample each byte once and can observe changes between bytes. Only token cleanup may return the head record. Run `scripts/boot-test.py 'owned pages'` and `scripts/compile-test.py`.

[Spin guards](src/nucleus/lock.npk) stay in the nucleus while N21 is open. Take strictly increasing [levels](src/kernel/levels.npk) after `prepare_locks`. For two distinct locks at one level use `lock_two(@a, @b)`. It takes two slots. `left_data(@h)` refers to `a` and `right_data(@h)` to `b` regardless of address order. Only levels 5000 through 8999 may run in a device interrupt. Dedicated fault stacks have no list. Keep the guard for the full use of every pointer from `raw data(@h)`. Never sleep or change contexts with a live guard. Only [token cleanup](src/nucleus/tokens.npk) may release one. Run `scripts/boot-test.py 'spin guard'`.

[Sleeping guards](roadmap/patterns.md#a-sleeping-guard) use levels 1 through 999. On the boot CPU after `prepare_locks`, `sleep_try` gives `NIL` for a busy lock. Use `sleep_take` to park an eligible worker. Handle `NIL` on cancellation or a refused wait. A stop after selection leaves the worker's grant intact. Leave two of the fifteen slots for the scheduler. Keep `sleep_data(@h)` and its guard in the acquiring context. A worker may park with the guard if its producer can run without that lock. End all guards before exit or group retirement. Run `scripts/boot-test.py 'sleeping guards' 'spin guards' 'registered waits'`, `scripts/boot-test.py --kvm 'sleeping lock handoff'` and `scripts/compile-test.py`.

For [one-time initialization](roadmap/patterns.md#initializing-once), keep `Once<T>` in the nucleus. Give `T` the `OnceValue` marker and shared fields without borrowed storage. Only a worker that can park can start a maker. A returned error permits another attempt. Check `once_view` for an empty slice before reading. Use a field pointer for the wait list (N16). Run `scripts/boot-test.py 'initialize once'` and `scripts/compile-test.py`.

Keep IF clear from a failed claim through parking and from selection through atomic transfer. Only the owner may dereference the lock word during cleanup ([N31](research/findings.md#n31-passing-a-reconstructed-pointer-to-a-callback)). Under a spin guard transfer ownership immediately and leave the wake for the final spin release.

The [timer probe](src/nucleus/lock_probe.npk) lends its local lock to the interrupt handler. Publish and clear the pointer with IF clear. Keep it live until the last interrupt returns. Only the test kernel masks IRQ0 between deliveries. Run `scripts/boot-test.py 'pending timer'` for this case.

[Shared types](roadmap/patterns.md#a-shared-object) have one private typed accessor in their declaring module in the nucleus. Keep the lifetime branch. Use the checked field forms even in a separate implementation of a shared trait. Only call methods through a `hidden dyn` field. Never replace a whole shared object. Keep [references](src/nucleus/ref.npk) in the nucleus while N24 is open. Use `Kept` in fields and lists and `Ref` for locals after `prepare_locks`. Name a borrowed pointer before taking a field address ([N25](research/findings.md#n25-an-inline-dereference-can-lose-the-borrow)).

Only token cleanup may decrement a [cell](src/nucleus/cells.npk). Link the last release to the active lock list with IF clear. A drain can drop more cells. Keep `dropping` set until both lists are empty. Run `scripts/boot-test.py 'shared objects'` and `scripts/compile-test.py`.

[Slabs](src/nucleus/slabs.npk) are also private. Only the current owner may return a block. `slab_size` gives the block capacity. Refill and reclamation take the slab lock before the frame lock. Neither lock may be taken in a non-maskable handler.

Keep interrupts masked from `spin_take` through `spin_give`. The successful compare-and-exchange acquires the writes published by the previous atomic release store. Only `spin_give` uses `OP_SPIN_UNLOCK`. Leave the frame lock innermost.

Keep [heap storage](src/nucleus/heap.npk) private. An owner may write only the bytes requested. `heap_extent` includes zeroed padding on slabs and guarded areas so a resize can safely copy through the end of the extent. Only the heap uses `large_area` and `large_access`. These need the boot CPU and kernel root outside interrupt context.

Call `prepare_reserve` after `prepare_blocks` and before `prepare_locks` in normal boot. Only small compiler blocks and shared cells may refill slabs from the last frames. Keep [reservations](src/nucleus/reserve.npk) in the nucleus. Hold one `KeptBlock` per context on the boot CPU, outside interrupts. Call `arm(@k)` immediately before the intended compiler allocation and verify `spent(@k)` afterwards. Keep its slot and list alive until cleanup, even after consumption. Drop the owner only in its original context. Run `scripts/boot-test.py 'memory reserve'`.

Use [fallible storage](src/nucleus/storage.npk) for sizes chosen outside the kernel. `list_try::<T>(count)` makes an empty list. `list_grow_try(@items, extra)` makes room for **additional** elements. End every element borrow before growth. Growth from a block larger than one page needs the kernel root and a free table guard. `bytes_new(length)` gives a zeroed `Bytes` owner. Keep `bytes_view(@b)` within its owner's lifetime. Run `scripts/boot-test.py 'memory reserve'` and `scripts/compile-test.py`.

[Containers](roadmap/patterns.md#growing-a-container) grow one reserved block at a time. Use an exclusive bound and call `bits_extend` only when the words are ready. For [IDs](src/structures/ids.npk) declare the optional input alongside the table or pass both pointers into the helper. Clear a moved optional slot explicitly for scalar values ([N26](research/findings.md#n26-moving-a-generic-optional-slot)). Run `scripts/host-test.sh`. A `// heap: allocated=… peak_live=… count=…` line in a host test checks the pinned runtime's totals at both levels.

For the [tree](roadmap/patterns.md#an-ordered-map), `tree_required` gives a total node count. Use `tree_room` to get the byte count. A successful insertion empties the input and returns any previous owner. Pass the tree and input pointers together as in [ordered.npk](tests/accept/ordered.npk). Use indices to move values within a list and read node counts through field pointers (N16). Run `scripts/compile-test.py` and `scripts/host-test.sh`.

For a [hash table](roadmap/patterns.md#a-table-with-colliding-keys), compare name bytes at every matching key. Keep a `Hit` in the same unchanged table. End [`table_view`](src/structures/table.npk) before mutation. Run `scripts/host-test.sh` and `scripts/compile-test.py`.

For a [ring](src/structures/ring.npk), choose the capacity in `ring_new`. Reserve the positive size from `ring_room` before `ring_grow`. A ring never resizes. Use `ring_get` only for copyable values. `ring_pop` transfers the oldest owner. Run `scripts/host-test.sh`, `scripts/compile-test.py` and `scripts/boot-test.py 'memory reserve'`.

[Thread keys](roadmap/patterns.md#a-thread-key) belong to one table. Validate the key under exclusion before using its index. A ready thread may still have a busy stack. Only the incoming context can acknowledge `Leave` for the outgoing one. Run `scripts/host-test.sh` and `scripts/compile-test.py`.

[Thread contexts](src/nucleus/threads.npk) pair a 512-byte lock list with a stable heap slot. The boot slot stays in kernel state. New slots use the 32-byte token class. With IF clear select the list and slot together. Keep the interrupt list on its processor. Only the [reserve test](tests/kernel/reserve_test.npk) can exercise selection on the boot stack. Reject retirement while the outgoing stack is busy, a reservation owner lives or the list holds guards or dying cells.

[Holds](src/nucleus/hold.npk) hide a string that must never be read as text. Only [tokens.npk](src/nucleus/tokens.npk) can create one. Each lock in a guard names a live entry in the active list. An area token stays live until the registry validates the ticket and finishes unmapping. Create area holds only in the test kernel on the boot CPU with the kernel root active. Area tokens can drop under a private root, under a spin lock or in a maskable interrupt. Keep cleanup out of the allocator’s own slab and frame critical sections and all non-maskable handlers. Run `scripts/boot-test.py 'area hold'` for the ownership and rejection cases.

[Compiler cleanup](src/nucleus/tokens.npk) queues area tokens and guarded heap blocks through their descriptors. [finish_pending](src/nucleus/deferred.npk) drains only on the boot CPU with the kernel root active, outside interrupts, spin locks and the table guard. Keep the live chains searchable by interrupt handlers. Publish and unlink with IF clear. Release the table guard with `walk_done` so any interrupted return gets a chance to finish.

Use `spin_take` and `spin_give` as a pair. They count lock depth while interrupts are masked. The outer interrupt return uses the interrupt stack until cleanup finishes. The queue and lock depth will need per-CPU storage before another CPU can use them.

Install the [boot and device lock lists](src/nucleus/lock_context.npk) after `prepare_blocks` with IF clear. Keep [list access](src/nucleus/lock_list.npk) private to the nucleus. A zero `current_locks()` forbids taking a guard. Device interrupts share one list across nesting. On the outer return the interrupted list is active again before deferred cleanup. Dedicated fault stacks have no active list. Run `scripts/boot-test.py 'held lock lists' 'area holds'` for these transitions.

While a private root is active, finish its gather before accessing changed addresses or reusing loaned pages. `inactive_finish` is only for edits made while the root is inactive. The editor owns pages from `table_fresh`. Only supervisor mappings can be global.

Create and free areas on the boot CPU with the kernel root active. Retain the whole `Area` until its last use. The view from `area_of` neither authorizes a release nor keeps the area alive. For a device, `address` can be unaligned. Access only `length` bytes through the door. The page count includes both partial ends.

`device_reserve` leaves the range empty. Use `area_of_device` for mappings. Add device authorizations in [external.npk](src/nucleus/external.npk) and check every touched page against the full map. Only the area registry can check other aliases. Read firmware with [firmware_copy](src/nucleus/firmware.npk).

For [boot records](roadmap/patterns.md#a-boot-record) check the capacities before copying and call `fits` before publishing. Count copied rows independently of physical reservations. Keep the snapshot and all boot arrays in kernel state. Only `NIL` from `boot_rsdp()` selects the BIOS search. Run `scripts/host-test.sh`, `scripts/plant.py boot-count` and `scripts/boot-test.py 'PVH handoff' 'memory at' 'frame table' 'ACPI directory'` with and without `--kvm` for the boots.

For [firmware map captures](roadmap/patterns.md#replaying-a-firmware-memory-map) preserve all raw rows and their inclusive ends. Record provenance and redactions. Only verified physical computers count toward M12.1. Run `scripts/test-firmware-map.py`, `scripts/host-test.sh` and `scripts/plant.py inclusive-end`.

For [x86 zero pages](roadmap/patterns.md#reading-an-x86-zero-page) keep each input record in one physical span. On `Ready` give `reserve` the same `taken` array with the setup prefix intact. Discard all scratch output on failure. Run the boot record checks above and `scripts/plant.py setup-cycle`. For 6,000 generated cases run `scripts/check-boot-params.py --batches 60 build/host/boot_params_test.O{0,2}`.

For [protected setup](roadmap/patterns.md#using-the-protected-entries) measure both entries from the protected payload. Keep the copied page and command inside the image and preserve the original physical spans. Keep the bootstrap root page aligned. Run the setup commands above at both levels, repeat the boots with `--kvm` and run `scripts/plant.py setup-offset` and the zero page checks above.

For [real-mode setup](roadmap/patterns.md#entering-in-real-mode) keep the entire workspace below the command and firmware data. Check every E820 result before using the continuation. Publish the count only after the last successful reply and the A20 check. Run the protected setup checks above and `scripts/plant.py e820-last`.

For [GRUB under SeaBIOS](roadmap/patterns.md#checking-the-grub-bios-entry) check the protected entry width and real-mode workspace independently of the menu. Keep the original page intact. Only the separate ROM control changes the signature. Run the real-mode checks above and `scripts/plant.py grub-entry`.

For [kernel placement](roadmap/patterns.md#placing-the-kernel) give `place` the complete normalized map with every active reservation, the same address ceiling, the source file span and all four loads in order. Keep `footprint` reserved through the end of its last page. Only use the transfers on success. Run `scripts/host-test.sh` and `scripts/plant.py placement-tail`. The full suite also checks each linked image.

For a [kernel copy](roadmap/patterns.md#copying-a-kernel) use the whole file and keep the source stable until the last transfer. Preserve the setup prefix across both surveys. Only the loader test may claim the unpublished map for a copy. Run the placement and boot record checks above, `scripts/plant.py kernel-tail` and `scripts/boot-test.py 'kernel copy'` with and without `--kvm` for the boots.

For the [64-bit handoff](roadmap/patterns.md#running-the-copy) only the loader test may run a checked copy of itself. That image and the EFI-capable kernel export `image_delta` and `moved_root` to assembly. Keep IF clear through the stack copy and CR3 write. Check every temporary entry before switching. Use `image_offset()` for the high image and `WINDOW` for the RAM alias. Run `scripts/plant.py moved-alias` and `scripts/boot-test.py 'kernel handoff' 'live root' 'frame table' 'program copy'` with and without `--kvm` for the boots.

For [ACPI tables](roadmap/patterns.md#reading-an-acpi-table) keep the directory and child copies separate. Check the returned lengths before slicing. Use `scripts/host-test.sh` and `scripts/boot-test.py 'ACPI directory' 'guarded areas'`. Repeat the boots with `--kvm`. To reproduce the Q35 fixtures run `research/pvh.py --acpi` after building the optimized kernel.

For the [MADT](src/formats/madt.npk) use only the successful item prefix. Preserve both processor IDs at full width. Do not match disabled slots. Keep GSI bases separate from ISA source numbers. Run `scripts/host-test.sh` and `scripts/boot-test.py 'ACPI MADT' 'ACPI directory' 'guarded areas'` with and without `--kvm` for the boots.

For [platform tables](src/formats/platform.npk) pass the processor's physical width to `read_platform`. Only use the first `windows` ranges. Each address includes the first bus offset. Keep device authorization separate. Run `scripts/host-test.sh` and `scripts/boot-test.py 'ACPI platform' 'ACPI directory' 'guarded areas'` with and without `--kvm` for the boots.

For [locality](roadmap/patterns.md#reading-an-acpi-table) keep the affinity output and SLIT scratch bytes alive for the whole view. Use only enabled APIC IDs. Firmware proximity cannot authorize RAM. Run `scripts/host-test.sh`, `scripts/compile-test.py` and `scripts/boot-test.py 'ACPI' 'guarded areas'` with and without `--kvm` for the boots.

[enter_stacks](src/nucleus/stacks.npk) returns only on failure. Its continuation cannot use pointers or pending cleanup from the old stack. Keep all six owners in kernel state. The panic unwinder must read bounds without taking the area guard.

[Thread stacks](src/nucleus/stacks.npk) keep the area owner and name above the usable top. A name takes 1–32 printable ASCII bytes. With IF clear call `show_context` after dispatch and before moving RSP. Call `leave_context` on the incoming stack before reusing the outgoing one. The [panic reader](src/nucleus/unwind.npk) may inspect only published copies and must never wait for the interrupted writer. Run `scripts/boot-test.py 'thread stacks' 'guarded stack'`.

The [voluntary switch](src/nucleus/switching.npk) uses stable records outside all thread stacks. A suspended caller can resume via a third thread. Read the predecessor on arrival and release its atomic claim only after `leave_context`. Both first entry and resumption need IF clear until then. Run `scripts/boot-test.py 'voluntary switch'` and check the optimized call to `floor_switch`.

[Jobs](src/nucleus/jobs.npk) must own their input. A moved box can still borrow its caller's stack ([N28](research/findings.md#n28-moving-a-job-between-threads)). Check nested types and aliases. Keep `thread_start` inside the nucleus. Use `box_job` before submission and reserve the wrapper separately. A rejected start consumes the job. Save the trail immediately after `run` and publish the result only after cleanup. Run `scripts/boot-test.py 'owned jobs'` and `scripts/compile-test.py`.

A [join handle](roadmap/patterns.md#a-join-handle) keeps the result alive across key and stack reuse. Drop it to detach. Use `thread_join(@j)` for a local or `join_shared` for a fixed field ([N29](research/findings.md#n29-returning-a-popped-owner-through-a-guard)). Keep all guards out of the wait. Collect only on the incoming stack after `arrive`. Run `scripts/boot-test.py 'thread joins' 'owned jobs' 'voluntary switch'`.

The [ready queue](roadmap/patterns.md#a-ready-queue) reserves one entry per worker at group creation. Size the records and registrations for 1–100 workers plus boot. Keep boot off the queue. Keep all slices inside the same group allocation until callbacks are disabled and all workers have retired. With IF clear check the proposed key against the table and queue before selecting a saved record. Commit only after a successful transition. A singleton yield renews the budget in place. Run `scripts/host-test.sh` and `scripts/boot-test.py 'ready queue' 'larger group' 'thread joins'`.

For [timer switches](roadmap/patterns.md#an-interrupted-thread), keep IF clear and the request pending until a safe turn. Finish the return hook on the device stack before calling `floor_switch` on the thread stack. On timer resumption, borrow the empty device stack for `arrive`. Preserve the entire trail around both calls into Nitpick. Run `scripts/boot-test.py 'timer preemption' 'voluntary switch' 'held lock lists' 'area holds'`.

For [deferred switches](roadmap/patterns.md#deferred-switches-and-idle), release the final pin, walk or interrupt mask only when shared state is consistent. A pending turn can run a peer before the call returns. Keep `%gs:0x98` set throughout `give_back` and restore its prior value on return. Reserve vector `0xfb` for the local retry. Only boot may call `idle_once()` with IF clear. Run `scripts/boot-test.py 'deferred switch' 'idle sleep' 'timer preemption'`.

For a [registered wait](roadmap/patterns.md#a-registered-wait), call `wait_begin` before checking the condition. End the predicate guard before `wait_sleep(move(ticket))` or dropping the ticket. A worker needs a fresh registration after each wake. Keep the wait list at 8000 and the ready queue at 8500. Release both guards before moving RSP. Only the incoming stack may clear the outgoing claim. Run `scripts/boot-test.py 'registered waits' 'thread joins'` and `scripts/compile-test.py`. Add `--kvm` to the boot command for the million-value channel at both levels.

Keep wait links in insertion order under the registry guard. A broadcast visits at most four links per context. Unlink individual links only during token cleanup.

For [several wait lists](roadmap/patterns.md#several-wait-lists), `wait_add(move(t), list)` returns the whole registration or drops it on refusal. Register every list before checking all conditions. Send a copied `WakeId` to a delayed producer. Keep a persistent condition visible even when another event wins. Use `wait_interruptible` and `wait_event` for stop requests. Run `scripts/boot-test.py 'several wait' 'registered waits' 'thread joins'` and `scripts/compile-test.py`.

For [clock deadlines](roadmap/patterns.md#a-clock-deadline), check the sample status and keep every `Instant` finite. Preserve the phase across origins with `clock_rebase`. Use `divide_wide` for an unsigned wide quotient that must fit 64 bits ([N27](research/findings.md#n27-wide-division-needs-runtime-helpers)). Run `scripts/host-test.sh` and `scripts/boot-test.py 'clock arithmetic'`.

[Native calibration](src/nucleus/clock.npk) needs the boot CPU with IF clear before counter 0 starts. Use `native_rate(@cpu, false)` for automatic selection. Handle a missing rate. Keep both the cycle and iteration bounds. The [PIC](src/nucleus/pic.npk) and calibration share `timer_goal` to serialize port 43h. Run `scripts/host-test.sh` and `scripts/boot-test.py 'counter calibration'`.

For [KVM calibration](src/nucleus/kvm.npk) use `counter_rate(@cpu)` after `prepare_blocks` on the boot CPU, with the kernel root active, IF clear and counter 0 idle. Keep the shared page alive until MSR disable even on refusal. Use aligned volatile words between matching even versions. Keep the numeric address inside the private callbacks ([N32](research/findings.md#n32-repeating-a-call-through-a-function-parameter)). Run `scripts/boot-test.py 'KVM clock' 'owned pages'` with and without `--kvm`, `scripts/host-test.sh` and `scripts/compile-test.py`.

For [civil time](roadmap/patterns.md#reading-wall-time), sample the RTC on the boot CPU with IF clear after installing the monotonic clock and before starting a timer. Keep NMI enabled on each index write. Only the clock test may change the offset. Run `scripts/host-test.sh` and `scripts/boot-test.py 'civil time' 'monotonic time'` with and without `--kvm` for the boots.

For [monotonic time](src/nucleus/timekeeper.npk) install the successful survey once on the boot CPU before counter 0 starts. Check `Health.Ready` before using a reading for elapsed time or deadlines. On failure only the log may reuse the last published time. Never reset the unsigned maximum. Run `scripts/host-test.sh`, `scripts/boot-test.py 'monotonic time' 'npkos starts' 'log during'` and `scripts/clock-second.py --kvm` on an otherwise idle host.

Only the [APIC test](tests/kernel/apic_test.npk) starts the [local controller](src/nucleus/apic.npk). Use the boot CPU with IF clear, the kernel root active and IRQ0 idle. Keep the xAPIC area owner for the whole boot. Only use x2APIC MSRs after checking the live mode. A spurious `0xff` must leave the ISR intact. Run `scripts/boot-test.py 'local APIC'` with and without `--kvm` and `scripts/host-test.sh`.

For [countdown calibration](roadmap/patterns.md#calibrating-the-local-countdown) resample only a valid read wider than 50 µs, with a fresh count between fresh clock readings. Keep the timer running and masked. Check both endpoints before publishing a rate. Run `scripts/plant.py count-width`, `scripts/plant.py count-retry` and the local deadline boots below.

For [local deadlines](src/nucleus/apic_timer.npk) install the clock and APIC before `timer_start`. The handler acknowledges vector `0xf1` before checking the live target. Keep IF clear through clearing the expired arm and calling its callback. Zero disarms both hardware modes. Keep the xAPIC memory fence before writing the deadline MSR. Run `scripts/boot-test.py 'local APIC timer'` with and without `--kvm`. On idle KVM run `scripts/timer-latency.py` and repeat with `--classic`.

Keep [page attributes](src/nucleus/pat.npk) inside the nucleus. For new mappings use `cache_bits` with the actual leaf size. A missing value means the policy is unavailable. RAM aliases must match the window. The boot CPU programs IA32_PAT once during activation.

For the [EFI application](roadmap/patterns.md#building-the-efi-application) keep every absolute pointer in the checked relocation inventory. A new test caller can shift file offsets while virtual addresses stay the same. Preserve the x64 home space and the nonvolatile registers. Keep Nitpick off the firmware stack ([N40](research/findings.md#n40-a-separate-entry-for-firmware)). Run both EFI commands above at both levels and `scripts/plant.py efi-fixup`.

For [EFI commands](roadmap/patterns.md#keeping-the-efi-command) use the span of the private copy. Its count covers UTF-16 input bytes. The decoded length counts UTF-8 bytes. Keep the source stable and separate from the destination for both passes. Run the EFI checks above and `scripts/plant.py efi-borrow`.

For [EFI tables](roadmap/patterns.md#reading-efi-tables-and-graphics) give the decoder only the published bytes. Keep the copied system table and the configuration array together. Use the physical system table span for reservations and the byte pitch for every row. A framebuffer description grants no device access. Run the EFI checks above and `scripts/plant.py efi-pitch`.

For an [EFI initramfs](roadmap/patterns.md#loading-an-efi-initramfs) keep the original page count separate from both provider replies. Only decode a successful preparation. Use `efi_finish` on every return to firmware, including failures. On exit retain the record and reserve the full pages. Run the EFI checks above, `scripts/plant.py efi-growth` and `scripts/plant.py efi-path`.

For [EFI maps](roadmap/patterns.md#reading-an-efi-memory-map) keep the original bytes and the translated entries alive. Use the reported stride. Count the entries and live reservations together before calling `normalize`. Run `scripts/host-test.sh`, `scripts/compile-test.py` and `scripts/plant.py efi-stride`. The [captures](tests/data/efi/) include a map that changed before exit.

For [EFI exit](roadmap/patterns.md#leaving-boot-services) use a fresh workspace. Finish every allocation and protocol call before `efi_exit`. Keep its continuation in the loaded application and check the status before reading the map. After the first exit attempt never return to firmware or call `efi_finish`. Run the EFI checks above and `scripts/plant.py efi-key`.

For [EFI kernel placement](roadmap/patterns.md#staging-the-efi-kernel) call `efi_stage` after successful preparation and before the first map read. It uses the unused map buffer as scratch. Retain the entire claim through exit. Only use `efi_unstage` on a live claim before the first attempt. `ExitStack` is a physical top inside the image with no low alias. Run the EFI checks above and `scripts/plant.py efi-frame`.

For [EFI boot records](roadmap/patterns.md#an-accepted-efi-record) require a successful exit first. Give `efi_record` the independently known image, root and physical stack top. After validation lend `efi_capture` exactly `INPUT_BYTES` starting at `.data` and only the accepted map bytes. On `Ready` pass the same `taken` array to `reserve` with its prefix intact. Run the EFI and boot record checks above and `scripts/plant.py efi-tail`.

For [EFI kernel entry](roadmap/patterns.md#entering-from-efi) keep the preparatory work on the firmware stack and finish all firmware calls before `efi_enter`. Use the high stack and kernel descriptors before invoking Nitpick. Check every temporary table slot before final activation. Keep the old exit probes alongside `scripts/make-image.py -O2 --boot-entry`. Repeat at `-O0` and run `scripts/plant.py efi-stale` and the EFI boot record checks above.

For [EFI boot managers](roadmap/patterns.md#testing-efi-boot-managers) keep the manager at the fallback path. Give each guest a fresh volume and variables. Match the full command in all cases. Check the module and its entire allocation independently of the `initrd=` option. Run the EFI checks at both levels and `scripts/plant.py efi-option`.

For [loader comparisons](roadmap/patterns.md#comparing-loader-handoffs) use one checked ELF and one archive. Check each loader's physical spans before rounding. Predict the root from that guest's free runs before following any of its entries. Run `scripts/test-loader.py`, the comparison above at both levels with and without `--kvm`, and `scripts/plant.py first-root`.

For [Linux structures](roadmap/patterns.md#a-linux-structure) keep the C names in TOML. Use `scripts/abi.py add linux/fcntl.h 'O_*'` to import numeric macros. Their Nitpick names start with `LINUX_` ([N34](research/findings.md#n34-linux-constants-in-the-prelude)). Use the generated encoder for a structure and keep its gaps out of the output. Run `scripts/abi.py --check`, `scripts/host-test.sh` and `scripts/compile-test.py`.

For [Linux errors](roadmap/patterns.md#an-error-becomes-a-number) use `scripts/abi.py add errno.h 'E*'` and regenerate both declarations and mapping with `scripts/abi.py`. Handle `Restart` before `errno_of`. Only the system call boundary negates its answer. Check `scripts/abi.py --check` and `scripts/boot-test.py 'Linux errno'`.

For [program copies](roadmap/patterns.md#copying-program-bytes) check the entire interval with `outside` and handle the count **left** on both paths. Keep the [fixed source cast](research/findings.md#n36-a-fixed-slice-at-the-door) at the door. Only the copy probe may create program roots. Run `scripts/compile-test.py` and `scripts/boot-test.py 'program copy' 'live page tables'` with and without `--kvm` for the boots.

For [records and names](roadmap/patterns.md#records-and-names) use the generated layout and check both directions for `EFAULT`. In generic code pass the layout constructor ([N37](research/findings.md#n37-reusing-a-generic-layout)). Keep `text_bytes` within the lifetime of its owner. Count the zero in the bound. Run `scripts/abi.py --check`, `scripts/host-test.sh` and the program copy checks above, including boots with `--cpu qemu64`.

For [atomic program words](roadmap/patterns.md#an-atomic-program-word), keep the address aligned and the whole word within the checked range. Only `outside_peek` and `outside_exchange` may access program memory under a spin lock. Unlock before resolving a fault. An exchange needs write access even on a mismatch. Run the program copy checks above on `max`, `qemu64` and KVM.

For [SMAP](roadmap/patterns.md#the-access-flag) keep every flag site in the [patch table](src/floor/x86_64/copy.asm). Only root activation may patch text. A short transfer must resume at the clear. Preserve the interrupted AC in the saved frame and clear it in every handler. Run the program copy boots above and repeat with `--cpu qemu64`. The masked cases exercise `clearcpuid=smap`.

For [ELF images](roadmap/patterns.md#reading-an-elf-image) keep the program header table and interpreter bytes alive for their borrowed views. Check the interpreter before acting on `map_fault`. Run `scripts/compile-test.py`, `scripts/host-test.sh` and `scripts/make-elf.py --system build/host/elf_test.O{0,2}`.

For [interpreters](roadmap/patterns.md#following-an-interpreter) keep the script prefix alive until both byte strings have been saved. Relay lookup errors at the caller ([N38](research/findings.md#n38-a-provider-that-receives-a-borrowed-name)). Continue with the returned depth for a script and require ELF for a loader. Run the ELF checks above and `scripts/make-scripts.py --system build/host/script_test.O{0,2}`. Run `tests/fuzz/programs.py` for an hour of generated inputs.

For [USB descriptors](roadmap/patterns.md#reading-a-usb-configuration) use a stable copy of exactly the returned bytes. Keep four `uint64` words per interface in separate storage. Check every optional before use. Only look up endpoints within the selected setting. Run `scripts/host-test.sh`, `scripts/compile-test.py` and `scripts/plant.py usb-zero`.

For [USB pipes](roadmap/patterns.md#checking-usb-pipes) pass the negotiated link speed separately. Check all settings with `usb_pipes` before calling `usb_pipe`. Keep the configuration copy unchanged while the view lives. Use `bytes` for the periodic budget and `period_us` for the requested interval. Run the USB descriptor checks above and `scripts/plant.py usb-transactions`.

For [USB binding](roadmap/patterns.md#binding-a-usb-configuration) pass the negotiated speed and available port current in milliamps to `usb_bind`. Keep the configuration copy unchanged while `Binding` or `usb_bound_setting` lives. Check `usb_string_indices` for `NIL` before reading `out` and pass descriptor zero to `usb_choose_language` before decoding strings. Run the USB descriptor checks above and `scripts/plant.py usb-power`.

For [USB strings](roadmap/patterns.md#reading-usb-strings) keep descriptor zero for language IDs. Pass the requested index with each text reply. Use separate input and output slices. Keep the returned count through every consumer because the text can contain zero bytes. Run `scripts/host-test.sh`, `scripts/compile-test.py` and `scripts/plant.py usb-terminator`. Changes to [UTF-16 conversion](src/formats/utf16.npk) need the EFI command checks too.

For [HID report descriptors](roadmap/patterns.md#reading-a-hid-report-descriptor) supply caller-owned `Report`, `Field` and `UsageRange` slices and keep all three live and unchanged while `Layout` exists. Check both `report_size` and `report_count` against the remaining bit budget before multiplying. For [HID reports](roadmap/patterns.md#reading-and-writing-hid-reports) pass the `Direction` with every read or write, check `in_range` and `null_state`, and initialize Output/Feature buffers with `hid_init_report`. Run `scripts/host-test.sh`, `scripts/compile-test.py`, `scripts/plant.py hid-multiply` and `scripts/plant.py hid-sign`.

## Tests

- Save each reproducible fault in [tests/faults/](tests/faults/). Match one site, pick a specific diagnostic and run `scripts/plant.py NAME`. For a boot use the full case name from [cases.toml](tests/boot/cases.toml). The runner checks the clean kernel first. See [verification](roadmap/verification.md#the-rule-of-the-planted-fault).
- Run `scripts/test.sh` for fresh [frame sizes](scripts/stack-sizes.py) across all images. Check the caller when a helper gets inlined, even in a test. Above 1 KiB at `-O2` or 3 KiB at `-O0`, look for unnecessary copies first. An unavoidable frame needs an exact name, a byte limit per affected level and a reason in [stack-sizes.toml](tests/stack-sizes.toml). Remove an exception when the frame fits again.
- Every kernel and host program needs a [generated error arm](roadmap/patterns.md#a-kernel-for-a-test). Keep special cases and dynamic raises above the marks. Use the module's name for a declared error. Preserve the [runtime import](src/nucleus/runtime.npk) when the kernel needs the heap. Run `scripts/test-failsafe.py` and check the affected roots with `scripts/failsafe.py --check ROOT…`.
- A kernel in `tests/kernel/` can use [check.npk](tests/kernel/check.npk). Start with `Checks:t = raw checks_start();` and end with `exit raw checks_finish(@t);`. Put the names in order in `checks` in [cases.toml](tests/boot/cases.toml). Use `serial` for exact output such as a panic. Use `{symbol: NAME}` for an instruction address. [faults.asm](tests/kernel/faults.asm) sends values that vary between builds or processors through a separate debug port for comparison.
- Use `check(@t, "name", condition)`, `check_equal(@t, "name", expected, actual)` for signed numbers and `check_equal_text` for strings. The compiler refuses overloading by argument type (`NITPICK-RESOLVE-001`).
- A test kernel can supply `test_sys6` and `test_trap` in its own assembly file. [interrupts.asm](tests/kernel/interrupts.asm) shows both. Only return 1 from `test_trap` when the frame is ready to resume. An unhandled trap reaches `failsafe` as `MachineFault`.
- Each `.npk` under `tests/host/` is a program that exits with zero for success. Host tests, `src/formats/` and `src/structures/` must keep the nucleus out of all their imports, including indirect ones.
- Use `tests/accept/` for modules that must compile. In `tests/refuse/`, put the diagnostic on the first line, such as `// NITPICK-BORROW-001`, and mark the offending line with `// refused`. One error per file. If the compiler also names the declaration, put `// note ../../src/nucleus/page.npk` with the expected path on line two. Exercise the same [guards](src/nucleus/lock.npk) that run in the kernel.
- Repository refusals are data in `tests/rules/*.case`. Put the expected message after `// ` on the first line and mark the offending line with `// refused`. Use `// file src/nucleus/shared/item.npk` to set a virtual module path. A case may contain multiple such modules. Always include a legal use in `tests/accept/`.

## How Nitpick behaves here

- **There is no system under the program.** The floor provides the compiler's `npk_*` functions. The [text functions](src/floor/strings.txt) come from the pinned runtime. Check their imports before optimization and pin each extracted file. Run `scripts/toolchain.sh` and `scripts/boot-test.py 'owned text'`.
- **`failsafe` is the panic handler.** Every failed check goes there, on its own stack. A processor exception gets its report on that stack first, then `failsafe` receives `MachineFault`. Name every error that can reach it. The compiler lists missing names with `NITPICK-REACH-002` but can miss a dynamic `!!! e` ([N35](research/findings.md#n35-raising-an-error-through-a-parameter)). An uncalled function in an imported module can add to that list. Keep shared error declarations separate from the code that raises them when the panic handler needs only their names ([N17](research/findings.md#n17-an-uncalled-function-can-add-an-error-to-failsafe)).
- **There are no global variables.** A module's bindings are all `fixed`. State lives in `main` or behind a pointer that starts there.
- **Every function checks its stack** against the limit word at `%gs:0x70`, before it uses any. Code in the floor does not, and has 8 KiB of reserve.
- **Compiler heap calls need a ready allocator.** Import `HeapBadHold` from [runtime.npk](src/nucleus/runtime.npk) in a kernel using them, name it in `failsafe` and wait for `prepare_blocks`. Keep startup and panic independent of the heap. Backquotes, integer conversion, `+` on strings and nonempty `string_slice` can allocate. Use [fallible storage](src/nucleus/storage.npk) for sizes chosen outside the kernel.
- **The kernel uses no vector or floating-point registers.** They belong to user programs.
- Ask [the processor table](src/nucleus/cpu.npk) with `raw has(@cpu, Feature.Smap)` before using an optional feature. Extend the table for new features so that `clearcpuid` still works.

## Nitpick pitfalls

- `f()` gives a `Result`. For a function that is `never fails`, write `raw f()` for the value, `drop f();` if it returns `NIL`, and `discard(raw f());` to ignore a value. Otherwise handle it with `relay`, `?|` or `?!`.
- An optional value, `T?`, has its own signs: `a ?? 0i64` for a default, and `a ??! NoSuchFile` to stop the kernel if there is none.
- Every `while` needs `decreases` with a number that shrinks on each trip, or `unbounded` and a comment that says why.
- `+`, `-` and `*` stop the kernel on overflow. `+%`, `-%` and `*%` wrap. Say which one you mean. Numbers that come from a user program or a device must never reach the ones that stop.
- Running out of memory stops the kernel too, in `List`, `+` on strings, text in backquotes and trait objects ([N10](research/findings.md#n10-memory-that-runs-out-is-always-the-end)).
- A variable `int128` or `uint128` division or remainder can call a helper missing from the kernel ([N27](research/findings.md#n27-wide-division-needs-runtime-helpers)). Test with runtime operands at both levels.
- Hexadecimal is `0FFhex`, and must begin with a digit. There is no `0x`. A literal is at most 2⁶³ − 1.
- `==` does not compare strings: use `raw a.eq(b)`.
- `=>` widens, `=>!` cuts off. It binds tighter than `<-`: write `(<-p) =>! int8`.
- Both sides of a shift need the same type. Text in backquotes has no `\n`.
- Import by name, `use "../nucleus/ports.npk".{read8};`. A wildcard makes the compiler slow ([N04](research/findings.md#n04-a-wildcard-import-costs-time-that-grows-with-the-square-of-the-names)), so a check refuses it.
- A file starts with `mod:` and the file's own name. Many short words are taken, among them `acquire`, `buffer`, `defer`, `end`, `fail`, `fd`, `give`, `Handle`, `hidden`, `in`, `limit`, `move`, `old`, `on`, `open`, `pid`, `raw`, `Reader`, `release`, `result`, `stack`, `thread`, `unit`, `use` and `where`.
- The pinned compiler accepts `noinline` but omits it from LLVM IR ([N15](research/findings.md#n15-noinline-is-missing-from-the-llvm-output)). When the call itself matters, check the optimized assembly.
- Initialize a local `Held`, `HeldPair`, `Lock`, `SleepHeld`, `SleepLock`, `Once` or `Ref` at its declaration. Never replace one, including through a parameter or an enclosing object. The compiler can accept assignment with a live borrow ([N21](research/findings.md#n21-assigning-a-new-guard-while-its-data-is-borrowed)). The repository check recognizes explicitly typed locals and parameters.
- A `fixed` field does not prevent replacing the entire object through a pointer ([N24](research/findings.md#n24-replacing-a-reference-or-a-whole-shared-object)). Follow aliases and generic calls when reviewing shared types. The checker covers stores through explicitly typed pointers and direct accessor results.
- When a mutable slice parameter backs a returned view, pass `data[0i64...data.len]` to the reader. Passing `data` directly can leave writes through the parameter unchecked while the view lives ([N43](research/findings.md#n43-forwarding-a-mutable-slice-to-a-reader)).
- When a returned structure contains a borrowed pointer and a number from a local field, copy the number into a scalar first ([N22](research/findings.md#n22-a-copied-number-can-make-a-returned-borrow-fail)).
- When exposing a slice backed by a raw address, tie it to the owner as in [page_bytes](src/nucleus/page.npk). Without the lifetime branch the compiler accepts a slice escaping its owner ([N23](research/findings.md#n23-tying-a-raw-slice-to-its-owner)).
- A zero-filled array cannot create a value whose fields another module sealed. Use that module’s constructor for each element or start with an array of optionals like `Area?[200]:held = [];` ([N18](research/findings.md#n18-zeroed-arrays-respect-sealed-fields)).
- A structure holding two mutable slices can fail at a write through its pointer ([N30](research/findings.md#n30-writing-through-one-of-two-slices)). The queue uses a single slice of entries with two fields.
- Keep large tables in caller-owned storage. Pass slices to the code that counts and fills them. Reading a count beside an inline array can load the entire table in LLVM IR ([N16](research/findings.md#n16-reading-a-field-can-load-the-whole-structure-in-llvm-ir)).
- Read individual scalar fields of `KernelState` through a field pointer. A whole-structure load can crash LLVM at `-O0` (N16). Passing the address of a function value to a generic can also fail type checking ([N19](research/findings.md#n19-a-pointer-to-a-function-value-in-a-generic-call)).
- Registers of devices are read and written only by operations of the door. The compiler may drop or join ordinary loads ([N06](research/findings.md#n06-a-read-from-a-device-can-disappear)).
- An operation of the door that returns a number below zero has failed. A result that can be negative goes through a pointer, except that `address_of` checks and removes the high bit of a kernel pointer and the caller restores it ([N11](research/findings.md#n11-a-machine-operation-cannot-return-a-number-below-zero)).
- Use at most one `_` in an enum pattern and never read it as a value ([N33](research/findings.md#n33-underscores-in-an-enum-pattern)).
- Generic functions can't be called with a dot ([N12](research/findings.md#n12-a-generic-function-cannot-be-called-with-a-dot)), and can't be values ([N05](research/findings.md#n05-a-generic-function-used-as-a-value-has-no-code)).
- `npkc FILE --reach OUT` lists the errors that the compiler requires in `failsafe`. Keep explicit arms for dynamic raises and test them separately from the wildcard.
- The [cheat sheet](https://github.com/alternative-intelligence-cp/nitpick-docs/blob/main/02_CHEAT_SHEET.md) has an example of almost everything. If it and the compiler disagree, the compiler is right: note it in the findings.

## Style

- Four spaces, and lines that are easy to read in a split window: about 100 characters.
- Comments say what the code cannot: why, which limit, which rule of the hardware. They don't repeat it.
- Whole words for names. A register or a field that a manual names keeps the manual's name.
- A commit's first line says what changes for the reader, in the imperative: "Stop a processor that takes a second fault". The text below it gives the reason, if it isn't obvious.
- A pull request says what changed, how it was tested, and what is still open.
