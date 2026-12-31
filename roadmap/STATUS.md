# Where we are

Whoever stops working brings this page up to date. It is for the one who comes next, and it is short: what is finished is in the cards and in the history.

**2026-12-31.** [M1.1 through M1.8 and M1.11 through M1.14](steps/01-machine.md) are done. All 256 gates reach Nitpick. The kernel reports processor exceptions even on a broken stack and names the functions it can trace safely. Devices start masked. The timer test takes 4,000 hardware interrupts on the processor's own stack while the main loop checks arithmetic and error handling. The 256 KiB log keeps messages even when `quiet` or `loglevel=` hides them on the console. The command line parser separates options, arguments and environment for the first program. The kernel identifies the processor and reports missing required features before continuing.

[M2.16](steps/02-memory.md#m216-the-pvh-handoff) saves the PVH map, command lines and module descriptors before `main`. [M2.17](steps/02-memory.md#m217-memory-the-loader-and-kernel-occupy) uses [M2.1](steps/02-memory.md#m21-the-map-of-memory) to reserve the image and loader data and publish the physical map. The tests check the free frames and the low module. [M2.3](steps/02-memory.md#m23-the-final-address-space) will check the high module through the window.

[M2.2](steps/02-memory.md#m22-the-first-frames) supplies zeroed early frames below 1 GiB. [M2.18](steps/02-memory.md#m218-build-the-new-root-without-switching) builds the inactive kernel root. The test kernel and a separate host walker check the RAM window and image permissions.

Start [M2.3](steps/02-memory.md#m23-the-final-address-space) with the checks before changing `cr3`. The walker and early allocator still use the identity mapping. Move them to the window at the switch and account for hardware access and dirty bits in live entries.

The goal is the first preview, [version 0.0.1](README.md#versions), which runs static programs for Linux. Run `scripts/roadmap.py next` for the full list.

## In work

Nothing.

## Good to know

- **The prototype.** Before the plan was written, its riskiest parts were tried out: interrupts, page tables, threads, a heap, owners that free themselves, system calls, and three unchanged Linux programs. This code isn't in `main`. It was written quickly, only some of its mistakes were looked for, and the plan does several things differently. But it runs, and it answers the question "how do I say this in Nitpick?". Look at a file with `git show prototype-2:src/nucleus/ref.npk`, or try it all in a second folder: `git worktree add ../npkos-prototype prototype-2`. [PROTOTYPE.md](https://github.com/shaglama/npkos/blob/prototype-2/PROTOTYPE.md) says what is where.
- **CI** has to be green before GitHub allows a merge, for everybody.
- **Linux drivers** will live in [npkos-linux-drivers](https://github.com/shaglama/npkos-linux-drivers), including the file system drivers. The repository has its README and GPLv2 license. The DMA allocation problem from the [experiment](../research/2026-12-31-linux-drivers.md#linux-as-a-process) is reported in [LKL issue 662](https://github.com/lkl/linux/issues/662).
