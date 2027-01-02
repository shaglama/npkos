# Where we are

Whoever stops working brings this page up to date. It is for the one who comes next, and it is short: what is finished is in the cards and in the history.

**2027-01-02.** [M1.1 through M1.8 and M1.11 through M1.14](steps/01-machine.md) are done. All 256 gates reach Nitpick. The kernel reports processor exceptions even on a broken stack and names the functions it can trace safely. Devices start masked. The timer test takes 4,000 hardware interrupts on the processor's own stack while the main loop checks arithmetic and error handling. The 256 KiB log keeps messages even when `quiet` or `loglevel=` hides them on the console. The command line parser separates options, arguments and environment for the first program. The kernel identifies the processor and reports missing required features before continuing.

[M1.9](steps/01-machine.md#m19-the-list-of-errors-in-failsafe-writes-itself) generates [error arms](patterns.md#a-kernel-for-a-test). With [M1.16](steps/01-machine.md#m116-the-remaining-error-lists) every kernel and host build checks its own list before using the compiler output.

[M1.10](steps/01-machine.md#m110-planted-faults) replays [ten faults](../tests/faults/) from M1.1 through M1.9 each night. Pull requests check the edit sites and the runner, including a harmless change that the runner must reject.

[M1.15](steps/01-machine.md#m115-no-function-with-a-huge-frame) checks [stack frames](../scripts/stack-sizes.py) in every kernel at both optimization levels. The ten largest at each level show the change since `main`.

[M2.16](steps/02-memory.md#m216-the-pvh-handoff) saves the PVH map, command lines and module descriptors before `main`. [M2.17](steps/02-memory.md#m217-memory-the-loader-and-kernel-occupy) uses [M2.1](steps/02-memory.md#m21-the-map-of-memory) to reserve the image and loader data and publish the physical map.

[M2.2](steps/02-memory.md#m22-the-first-frames) supplies zeroed early frames. [M2.18](steps/02-memory.md#m218-build-the-new-root-without-switching) builds the kernel root. [M2.3](steps/02-memory.md#m23-the-final-address-space) activates it and moves table walks and early allocation to the RAM window. A host walker checks the inactive tables. Live boots check faults, high allocations and the high module.

[M2.4](steps/02-memory.md#m24-the-frame-table) maps records for populated chunks and closes early allocation. [The host inventory](../scripts/frames.py) checks every record on the 128 MiB and 6 GiB guests. The original free runs include early allocations. Use the published records for current ownership.

[M2.5](steps/02-memory.md#m25-blocks-of-frames) seeds both zones and supplies blocks of 1 to 1,024 frames. The raw operations in [buddy.npk](../src/nucleus/buddy.npk) use frame numbers. They are private to the nucleus and leave the contents untouched.

[M2.19](steps/02-memory.md#m219-page-table-operations-on-an-inactive-root) counts every boot table and edits private inactive roots. Data pages stay with the caller. Only the test image currently lends them to the editor.

[M2.6](steps/02-memory.md#m26-changing-page-tables) edits a live private root on the boot CPU. The root owns fresh data pages and the gather keeps detached pages and tables until invalidation. The live model, fault probes and host inventory cover ordinary and global mappings.

[M2.20](steps/02-memory.md#m220-guarded-kernel-areas) maps guarded RAM areas on the kernel root. The boot tests check rollback, ownership, delayed reuse and the entire last region. `device_reserve` reserves a guarded range without mapping any physical pages.

[M2.21](steps/02-memory.md#m221-page-attribute-table) sets up PAT during activation. The boot processor publishes the cache selectors after readback. With PAT absent or masked, write-combining is unavailable.

[M2.28](steps/02-memory.md#m228-device-mappings-and-firmware-reads) maps the start of the Q35 Bochs framebuffer and copies firmware through temporary read-only areas. The guest checks cache aliases and follows the ACPI root pointer even with the table above `mem=`.

[M2.7](steps/02-memory.md#m27-areas) moves the boot CPU to six guarded stacks. The panic stack stays independent. Replay the interrupt, timer, fault and trace tests with `scripts/boot-test.py 'guarded stack'`.

[M2.22](steps/02-memory.md#m222-single-frame-slabs) supplies private single-frame slabs. Run `scripts/boot-test.py slabs` to check all 56 classes in low and high memory, including the host inventory after the drain.

[M2.8](steps/02-memory.md#m28-the-heap) adds heap storage, resizing and the fallback to guarded areas. Run `scripts/boot-test.py 'heap storage'` for the model, fragmentation and rollback tests.

[M2.29](steps/02-memory.md#m229-the-compiler-heap-interface) connects the five compiler allocation calls and handles `poison`. Run `scripts/boot-test.py heap` to include the trap cases. The KVM timing command is in the card.

[M2.13](steps/02-memory.md#m213-text-and-lists) brings [owned text and lists](../tests/kernel/text_test.npk) to the kernel heap. Keep allocating text out of startup, panic and paths with externally chosen sizes.

[M2.9](steps/02-memory.md#m29-holds) checks the compiler's string layout and releases guarded areas automatically at safe points. Run `scripts/boot-test.py 'area hold'` for all six cleanup paths and the invalid returns.

[M2.30](steps/02-memory.md#m230-deferred-area-release) queues area tokens and guarded heap returns under a private root. Run `scripts/boot-test.py 'area holds' 'heap storage'` for batched invalidation and cleanup without free memory.

[M2.31](steps/02-memory.md#m231-releases-in-interrupts-and-under-locks) keeps pending area returns through nested interrupts, spin locks and reentry into the table guard. The same two tests include the combined case and the checks for a recursive drain.

[M2.10](steps/02-memory.md#m210-locks-that-end-by-themselves) checks guard lifetimes against the kernel types. Run `scripts/compile-test.py` and `scripts/check-repo.py` for the two kinds of refusal. [N21](../research/findings.md#n21-assigning-a-new-guard-while-its-data-is-borrowed) explains why both are needed.

[M2.32](steps/02-memory.md#m232-held-locks-on-entry-and-return) installs boot and device lock lists and switches them on outer entry and return. Run `scripts/boot-test.py 'held lock lists' 'area holds'` to include reentry from the return hook.

[M2.33](steps/02-memory.md#m233-spin-lock-guards) gives the nucleus single spin guards with automatic cleanup and checked levels. Run `scripts/boot-test.py 'spin guard'` for release order, interrupt state, error exits and misuse.

[M2.34](steps/02-memory.md#m234-two-locks-at-the-same-level) adds `lock_two` for two distinct locks at one level. The same guard boots exercise both argument orders, capacity, cleanup and invalid pairs. The compiler tests cover both borrows.

[M2.35](steps/02-memory.md#m235-interrupt-contention-and-the-cost-of-a-spin-guard) checks a pending timer against the same lock as the interrupted code. Run `scripts/boot-test.py 'pending timer'` or [measure the two guard paths](../research/2026-12-31-spin-guards.md) under KVM.

[M2.14](steps/02-memory.md#m214-pages-with-an-owner) gives a zeroed frame block one owner. Run `scripts/boot-test.py 'owned pages'` and `scripts/compile-test.py` for cleanup and slice lifetimes. The shared owner permits only checked copies.

[M2.23](steps/02-memory.md#m223-rules-for-owners-and-shared-types) checks reference assignment, shared fields and typed accessors. Run `scripts/check-repo.py` and `scripts/compile-test.py` for both sets of cases.

[M2.11](steps/02-memory.md#m211-shared-objects) supplies counted references and drains shared objects outside guards and interrupts. Use `scripts/boot-test.py 'shared objects'` for the lookup, chain and overflow tests.

[M2.24](steps/02-memory.md#m224-the-reserve-and-fallible-allocations) protects the last frames and supplies one owned heap reservation in the boot context. Run `scripts/boot-test.py 'memory reserve'` for pressure, rollback, cancellation and interrupt isolation.

[M2.12](steps/02-memory.md#m212-when-memory-runs-out) gives kernel code [fallible lists and byte storage](../src/nucleus/storage.npk). The same memory reserve tests cover list growth, 100,000 random requests and 10,000 shared objects after byte storage runs out.

[M2.25](steps/02-memory.md#m225-bit-sets-and-integer-identifiers) supplies bit sets and lowest-free IDs. Run `scripts/host-test.sh` for both million-step models and their allocation checks.

[M2.26](steps/02-memory.md#m226-ordered-mappings) adds a B+ tree. The host tests include the sorted model, a failed root split with owned lists and a four-level tree.

[M2.27](steps/02-memory.md#m227-tables-with-colliding-keys) adds open addressing and caller-keyed SipHash-2-4. Host tests cover two million operations per level, equal hashes and the published vectors.

[M2.15](steps/02-memory.md#m215-containers) adds a fixed-capacity ring. Run `scripts/host-test.sh` for the models and `scripts/boot-test.py 'memory reserve'` for the transfers between containers.

[M3.1](steps/03-threads-and-time.md#m31-threads) adds the thread state table. Run `scripts/host-test.sh` for a million transitions and attempts, including stack claims and key reuse.

[M3.14](steps/03-threads-and-time.md#m314-a-lock-list-and-a-reservation-per-thread) gives each context its own lock list and heap reservation. Run `scripts/boot-test.py 'memory reserve' 'held lock lists' 'layout'` for selection on the boot stack, pressure and interrupt isolation.

[M3.15](steps/03-threads-and-time.md#m315-stacks-and-panic-bounds) adds guarded thread stacks and keeps both names and bounds available to a panic during handover. Run `scripts/boot-test.py 'thread stacks'` for synthetic frame chains and allocation rollback.

[M3.16](steps/03-threads-and-time.md#m316-switching-stacks-voluntarily) switches between boot and two fixed workers on the boot processor. Run `scripts/boot-test.py 'voluntary switch'` for the round trip, checked overflow and double fault.

[M3.17](steps/03-threads-and-time.md#m317-starting-and-finishing-a-job) runs owned jobs on the guarded stacks. Run `scripts/boot-test.py 'owned jobs'` and `scripts/compile-test.py` for rejection, cleanup, returned errors and the bounds panic.

[M3.35](steps/03-threads-and-time.md#m335-joining-and-reclaiming-a-thread) joins and detaches workers and reclaims them on the incoming stack. Run `scripts/boot-test.py 'thread joins'` for a peer join, 10,000 starts and the host frame inventory.

[M3.2](steps/03-threads-and-time.md#m32-taking-turns) schedules jobs cooperatively on the boot processor. Run `scripts/boot-test.py 'ready queue' 'thread joins'` for rotation, parking, wake, stale selection and peer joins.

[M3.18](steps/03-threads-and-time.md#m318-preempting-on-interrupt-return) switches workers on timer return. Run `scripts/boot-test.py 'timer preemption'` for 4,000 switches between four busy workers at the checked stack limit.

[M3.19](steps/03-threads-and-time.md#m319-deferred-switches-and-idle) serves pending turns at the end of an exclusion and sleeps on the boot stack when the queue empties. Run `scripts/boot-test.py 'deferred switch' 'idle sleep'` and [measure the three shares](../research/2027-01-01-preemption.md) under KVM.

[M3.3](steps/03-threads-and-time.md#m33-waiting) registers workers before testing a condition and parks joiners until completion. Run `scripts/boot-test.py 'registered waits' 'thread joins'` for the wake races and channel. With `--kvm` the million-value test runs at both levels.

[M3.20](steps/03-threads-and-time.md#m320-several-wait-lists-and-interruption) lets one worker wait on four lists. Run `scripts/boot-test.py 'several wait'` for rollback, stale notifications, stop requests and the interrupt races.

[M3.36](steps/03-threads-and-time.md#m336-larger-thread-groups) reserves space for up to 100 workers plus boot. Run `scripts/boot-test.py 'larger group'` for failed reservations, FIFO broadcast, full groups, slot reuse and recovery of storage.

[M3.4](steps/03-threads-and-time.md#m34-locks-that-can-be-held-while-waiting) adds ordered sleeping guards with nonblocking acquisition. Run `scripts/boot-test.py 'sleeping guards'` for switches, a registered wait, stale and foreign releases and order violations.

[M3.37](steps/03-threads-and-time.md#m337-sleeping-lock-handoff) adds blocking acquisition and FIFO handoff. Run `scripts/boot-test.py --kvm 'sleeping lock handoff'` for stop races, delayed wakes and two million grants at both levels.

[M3.21](steps/03-threads-and-time.md#m321-initialize-once) lets one worker publish a value to all readers. Run `scripts/boot-test.py 'initialize once'` to check recursion, an error followed by a retry and twenty readers on the boot CPU.

[M3.5](steps/03-threads-and-time.md#m35-what-time-it-is) converts samples to nanoseconds and finite deadlines back to ticks. Run `scripts/host-test.sh` for the integer oracle and `scripts/boot-test.py 'clock arithmetic'` for runtime operands.

[M3.22](steps/03-threads-and-time.md#m322-measuring-the-cycle-counter) measures the boot counter in a test kernel. Run `scripts/boot-test.py 'counter calibration'` for the PIT fallback and refusals. [Measurements](../research/2027-01-01-calibration.md) include the KVM guest using the PIT.

[M3.38](steps/03-threads-and-time.md#m338-the-kvm-clock) adds the [KVM clock](../research/2027-01-01-kvm-clock.md) in the test kernel. Run `scripts/boot-test.py 'KVM clock'` with and without `--kvm` to check the page lifetime, version protocol and native fallback.

[M3.39](steps/03-threads-and-time.md#m339-monotonic-time-on-the-boot-processor) installs the clock in normal boot. Check `Health.Ready` before using a [reading](patterns.md#reading-monotonic-time). The [serial markers](../research/2027-01-01-monotonic.md) compare one guest second with host time.

[M3.23](steps/03-threads-and-time.md#m323-civil-time-and-the-battery-clock) reads the battery clock at boot. [Wall time](patterns.md#reading-wall-time) is optional and uses a separate UTC offset. The [tests](../research/2027-01-01-civil-time.md) cover a midnight rollover and a backward step across the Unix epoch.

[M4.1](steps/04-all-processors.md#m41-the-firmwares-tables) finds ACPI tables through PVH or the BIOS search in the area tests. [The captures](../research/2027-01-01-acpi.md) cover one and two sockets and ACPI off.

[M4.11](steps/04-all-processors.md#m411-processors-and-interrupt-wiring) lists the processors and interrupt wiring of a [two-socket guest](../research/2027-01-01-madt.md). Only enabled entries can run. [M4.2](steps/04-all-processors.md#m42-interrupt-lines-and-vectors) needs the I/O APIC input count from hardware before routing any line.

[M4.13](steps/04-all-processors.md#m413-platform-timer-configuration-space-and-console) reads [HPET, MCFG and SPCR](../research/2027-01-01-platform.md) in the area tests. No new device mappings are authorized. The console and clock selection are unchanged.

[M4.14](steps/04-all-processors.md#m414-processor-and-memory-locality) decodes SRAT and SLIT in the area tests. [Two-node and fallback guests](../research/2027-01-01-locality.md) check the results. Normal boot still runs only on the first processor.

[M3.6](steps/03-threads-and-time.md#m36-the-processors-own-interrupt-controller-and-timer) starts the local APIC in its test kernel. [Both register interfaces](../research/2027-01-01-local-apic.md) delivered self interrupts with a nested spurious vector. Setup masks all local sources.

[M3.41](steps/03-threads-and-time.md#m341-resample-a-delayed-apic-counter-read) allows a fresh [countdown sample](patterns.md#calibrating-the-local-countdown) after a slow register read. The 50 µs calibration bound and the 100 µs delivery check are independent.

[M3.24](steps/03-threads-and-time.md#m324-one-interrupt-at-a-deadline) adds local one-shot timers in the APIC test. The [strict timing check](../research/2027-01-01-local-timer.md) found late deliveries under nested KVM. The scheduler still uses IRQ0.

Start [M3.40](steps/03-threads-and-time.md#m340-hand-the-scheduler-tick-to-the-local-timer) with the old timer claim and a pending reschedule across handoff. Keep the 100 µs bound for every request on idle KVM. Preserve the PIC path for serial input and reserve vector 0xfb for deferred switches. Keep the device stack clear of suspended continuations. Keep the [job lifetime checks](../research/findings.md#n28-moving-a-job-between-threads) and the test of all eight error sites before handling a new error. For clock arithmetic see [N27](../research/findings.md#n27-wide-division-needs-runtime-helpers).

[M5.1](steps/05-first-programs.md#m51-linuxs-structures-and-constants) checks the first four Linux layouts against x86-64 headers. Use [the generator](patterns.md#a-linux-structure) for new constants. [M5.2](steps/05-first-programs.md#m52-errors-with-their-names) maps [Linux errors](patterns.md#an-error-becomes-a-number) and `NoMemory`. [M5.3](steps/05-first-programs.md#m53-copying-to-and-from-a-program) checks [program ranges](patterns.md#copying-program-bytes) and stops at the first inaccessible byte. Only the copy test creates these roots. [M5.18](steps/05-first-programs.md#m518-smap-and-the-access-flag) enables SMAP and checks [AC across a timer switch](patterns.md#the-access-flag). M5.4 still needs to mask AC on syscall entry. M5.6 will switch program roots with the thread.

[M5.19](steps/05-first-programs.md#m519-complete-structures-and-terminated-text) copies [complete records and bounded names](patterns.md#records-and-names). [M5.20](steps/05-first-programs.md#m520-atomic-words-in-a-program) adds [atomic words](patterns.md#an-atomic-program-word) under a spin lock. M5.21 will let ordinary copies wait for a page and check the retry on shared pages.

[M5.10](steps/05-first-programs.md#m510-reading-a-program) reads [ELF images](patterns.md#reading-an-elf-image) on the host. [M5.22](steps/05-first-programs.md#m522-scripts-and-interpreter-lookup) follows [script and ELF interpreter requests](patterns.md#following-an-interpreter) with a test file provider. M5.12 still needs to map the images and start the program.

[M12.22](steps/12-native-drivers.md#m1222-uefi-memory-descriptors) decodes [OVMF maps](../tests/data/efi/) and checks the free runs on the host. [M12.23](steps/12-native-drivers.md#m1223-one-boot-record-for-every-loader) separates the copied entry counts from the physical spans reserved for the source tables. [M12.24](steps/12-native-drivers.md#m1224-the-x86-zero-page) reads a [zero page](patterns.md#reading-an-x86-zero-page) into the same boot record.

[M12.25](steps/12-native-drivers.md#m1225-choose-a-physical-home-for-the-kernel) checks placement against every linked image. [M12.50](steps/12-native-drivers.md#m1250-copy-the-kernel-into-reserved-ram) copies a kernel from a PVH module. [M12.51](steps/12-native-drivers.md#m1251-boot-the-kernel-at-a-different-physical-address) runs the [same test image](patterns.md#running-the-copy) at 1 MiB and at 9 MiB plus one page. Only the PVH loader test moves a running kernel. EFI chooses the destination before entry.

[M12.26](steps/12-native-drivers.md#m1226-a-relocatable-efi-application) builds an [EFI application](patterns.md#building-the-efi-application) that checks the embedded kernel. [M12.27](steps/12-native-drivers.md#m1227-keeping-the-efi-command) saves the caller's command. [M12.52](steps/12-native-drivers.md#m1252-efi-configuration-tables-and-display) copies the system and configuration tables and the current graphics mode. The host tests [convert the command](patterns.md#keeping-the-efi-command) and [read the ACPI pointer and display fields](patterns.md#reading-efi-tables-and-graphics) from the saved bytes.

[M12.53](steps/12-native-drivers.md#m1253-an-initramfs-from-efi) loads an optional [EFI initramfs](patterns.md#loading-an-efi-initramfs) and releases its pages on return. The OVMF probe keeps them through [firmware exit](patterns.md#leaving-boot-services) in [M12.28](steps/12-native-drivers.md#m1228-leaving-boot-services). [M12.54](steps/12-native-drivers.md#m1254-reserving-the-efi-kernel-destination-and-page-tables) [stages the kernel and temporary tables](patterns.md#staging-the-efi-kernel) before the final map. The exit tests retain a stop on the workspace stack for inspection before entry.

[M12.55](steps/12-native-drivers.md#m1255-reading-the-accepted-efi-boot-record) checks the [accepted record](patterns.md#an-accepted-efi-record) and its full reservation prefix in Nitpick on the host. [M12.56](steps/12-native-drivers.md#m1256-entering-the-kernel-after-efi-exit) [boots the ordinary kernel](patterns.md#entering-from-efi) under OVMF. It reaches guarded stacks and the normal startup message with stable and refreshed memory maps.

[M12.29](steps/12-native-drivers.md#m1229-the-setup-header-and-two-protected-entries) starts the same kernel through both [protected entries](patterns.md#using-the-protected-entries) in Q35. [M12.30](steps/12-native-drivers.md#m1230-real-mode-setup) adds [16-bit setup](patterns.md#entering-in-real-mode) under SeaBIOS. The disk test and QEMU's `-kernel` loader both reach the normal boot report.

[M12.57](steps/12-native-drivers.md#m1257-grub-on-a-bios-machine) boots through GRUB's `linux16` and `initrd16` under SeaBIOS. The direct `linux` route supplies a page with a missing signature. [Two ROM replays](../research/2027-01-02-setup.md#checking-both-grub-commands) isolate the refusal.

[M12.58](steps/12-native-drivers.md#m1258-efi-boot-managers) starts the EFI application through [GRUB and systemd-boot](../research/2027-01-02-efi.md#efi-boot-managers). Only the systemd-boot entry with an `initrd` directive supplies the archive.

[M12.59](steps/12-native-drivers.md#m1259-comparing-loader-handoffs) compares the [published records and first allocations](../research/2027-01-02-handoffs.md) across PVH, setup and EFI.

[M12.60](steps/12-native-drivers.md#m1260-capturing-and-replaying-firmware-memory-maps) [captures and replays](../tests/data/memmap/README.md) the raw ranges from `/sys/firmware/memmap`. The KVM control passes at both levels. [M12.1](steps/12-native-drivers.md#m121-started-by-the-firmware) still needs memory maps from five physical computers. Keep the original inclusive ends, types, provenance and any redactions.

[M12.61](steps/12-native-drivers.md#m1261-usb-configuration-structure-and-alternate-settings) checks complete USB configurations and [selects one setting](patterns.md#reading-a-usb-configuration) in host tests.

[M12.62](steps/12-native-drivers.md#m1262-usb-language-ids-and-counted-strings) reads [language IDs and counted strings](patterns.md#reading-usb-strings).

[M12.63](steps/12-native-drivers.md#m1263-usb-packet-sizes-and-service-intervals) checks [pipe limits](patterns.md#checking-usb-pipes) at the negotiated speed, including SuperSpeed companions.

[M12.64](steps/12-native-drivers.md#m1264-usb-power-associations-feedback-and-string-references) connects the USB readers into a [binding check](patterns.md#binding-a-usb-configuration) covering attributes, speed-scaled power budgets, Interface Association Descriptors, isochronous feedback pairs, deduplicated string indices and language selection. [M12.39](steps/12-native-drivers.md#m1239-usb-configurations-from-bytes) still needs 100 physical device captures and an hour of generated input before driver binding.

[M12.65](steps/12-native-drivers.md#m1265-hid-report-descriptor-items-state-and-bounded-layout) decodes [HID 1.11 report descriptors](patterns.md#reading-a-hid-report-descriptor) into bounded caller-owned `Report`, `Field` and `UsageRange` slices without heap allocation.

[M12.66](steps/12-native-drivers.md#m1266-hid-report-value-extraction-and-encoding) adds [HID report value extraction and encoding](patterns.md#reading-and-writing-hid-reports) across unaligned 1- to 32-bit fields, signed extension, Null State, Array usage resolution and report initialization. [M12.40](steps/12-native-drivers.md#m1240-hid-report-layouts) still needs 50 real device descriptions and an hour of generated input.

The goal is the first preview, [version 0.0.1](README.md#versions), which runs static programs for Linux. Run `scripts/roadmap.py next` for the full list.

## In work

Nothing.

## Good to know

- **The prototype.** Before the plan was written, its riskiest parts were tried out: interrupts, page tables, threads, a heap, owners that free themselves, system calls, and three unchanged Linux programs. This code isn't in `main`. It was written quickly, only some of its mistakes were looked for, and the plan does several things differently. But it runs, and it answers the question "how do I say this in Nitpick?". Look at a file with `git show prototype-2:src/nucleus/ref.npk`, or try it all in a second folder: `git worktree add ../npkos-prototype prototype-2`. [PROTOTYPE.md](https://github.com/shaglama/npkos/blob/prototype-2/PROTOTYPE.md) says what is where.
- **CI** has to be green before GitHub allows a merge, for everybody.
- **Linux drivers** will live in [npkos-linux-drivers](https://github.com/shaglama/npkos-linux-drivers), including the file system drivers. The repository has its README and GPLv2 license. The DMA allocation problem from the [experiment](../research/2026-12-31-linux-drivers.md#linux-as-a-process) is reported in [LKL issue 662](https://github.com/lkl/linux/issues/662).
