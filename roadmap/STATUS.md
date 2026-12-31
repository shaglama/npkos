# Where we are

Whoever stops working brings this page up to date. It is for the one who comes next, and it is short: what is finished is in the cards and in the history.

**2026-12-31.** The repository, CI, the research and the plan are there. The plan has been read a second time, by three reviewers who hadn't written it, and corrected. Then three more checked the corrections. No card has been started.

The goal is the first preview, [version 0.0.1](README.md#versions): static programs for Linux. M1.1, M1.8 and M5.1 wait for nothing. Begin with M1.1 and M1.8, because nearly all others wait for them. M1.9 and M1.15 can start as well, and belong to version 0.1. M15.16, the experiment for graphics cards, needs no line of npkos, only a computer with two graphics cards.

## In work

Nothing.

## Good to know

- **The prototype.** Before the plan was written, its riskiest parts were tried out: interrupts, page tables, threads, a heap, owners that free themselves, system calls, and three unchanged Linux programs. This code isn't in `main`. It was written quickly, only some of its mistakes were looked for, and the plan does several things differently. But it runs, and it answers the question "how do I say this in Nitpick?". Look at a file with `git show prototype-2:src/nucleus/ref.npk`, or try it all in a second folder: `git worktree add ../npkos-prototype prototype-2`. [PROTOTYPE.md](https://github.com/shaglama/npkos/blob/prototype-2/PROTOTYPE.md) says what is where.
- **CI** has to be green before GitHub allows a merge, for everybody.
- **Linux drivers** will live in [npkos-linux-drivers](https://github.com/shaglama/npkos-linux-drivers), including the file system drivers. The repository has its README and GPLv2 license. The DMA allocation problem from the [experiment](../research/2026-12-31-linux-drivers.md#linux-as-a-process) is reported in [LKL issue 662](https://github.com/lkl/linux/issues/662).
