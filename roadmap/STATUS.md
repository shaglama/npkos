# Where we are

Whoever stops working brings this page up to date. It is for the one who comes next, and it is short: what is finished is in the cards and in the history.

**2026-12-31.** [M1.1 through M1.6 and M1.8](steps/01-machine.md) are done. All 256 gates lead to Nitpick. A processor exception gets a register dump and the interrupted error trail, even in the test with an unusable stack. Device vectors use the processor’s own stack. The tests enter them with software interrupts. Maskable interrupts are still off.

The goal is the first preview, [version 0.0.1](README.md#versions), which runs static programs for Linux. Take M1.7 next for the interrupt controller and timer. Run `scripts/roadmap.py next` for the full list.

## In work

Nothing.

## Good to know

- **The prototype.** Before the plan was written, its riskiest parts were tried out: interrupts, page tables, threads, a heap, owners that free themselves, system calls, and three unchanged Linux programs. This code isn't in `main`. It was written quickly, only some of its mistakes were looked for, and the plan does several things differently. But it runs, and it answers the question "how do I say this in Nitpick?". Look at a file with `git show prototype-2:src/nucleus/ref.npk`, or try it all in a second folder: `git worktree add ../npkos-prototype prototype-2`. [PROTOTYPE.md](https://github.com/shaglama/npkos/blob/prototype-2/PROTOTYPE.md) says what is where.
- **CI** has to be green before GitHub allows a merge, for everybody.
- **Linux drivers** will live in [npkos-linux-drivers](https://github.com/shaglama/npkos-linux-drivers), including the file system drivers. The repository has its README and GPLv2 license. The DMA allocation problem from the [experiment](../research/2026-12-31-linux-drivers.md#linux-as-a-process) is reported in [LKL issue 662](https://github.com/lkl/linux/issues/662).
