# The first prototype

Code to try things out, not the kernel. It answers whether the hard parts can be done in Nitpick at all, before there is a plan that counts on them. It has no error handling to speak of, one processor, and a fixed memory layout. Take ideas and tested lines from here, not whole files.

What it found out is in [research/2026-12-31-a-kernel-in-nitpick.md](https://github.com/shaglama/npkos/blob/main/research/2026-12-31-a-kernel-in-nitpick.md).

| | |
| :--- | :--- |
| `src/floor/x86_64/boot.asm` | Descriptor tables with Linux's selectors, 256 traps, system calls, the way into user mode and back, the switch between threads |
| `src/floor/x86_64/floor.ll` | 18 machine operations, the compiler's error trail saved around interrupts, the heap's entry points |
| `src/floor/x86_64/strings.ll` | String functions taken from the compiler's own runtime with `llvm-extract` |
| `src/nucleus/hold.npk`, `lock.npk`, `ref.npk`, `tokens.npk` | Owners that give back what they hold: guards and counted references |
| `src/nucleus/heap.npk`, `memory.npk`, `threads.npk`, `trap.npk` | A small heap, page tables, threads that a timer interrupts, the traps' first Nitpick function |
| `src/kernel/elf.npk`, `linux.npk` | A loader for static programs and 30 system calls |

Build with `scripts/build.sh -O2 tests/kernel/NAME.npk` and boot with

```sh
qemu-system-x86_64 -nodefaults -machine q35 -m 256M -display none -serial stdio -no-reboot \
    -device isa-debug-exit,iobase=0x501,iosize=4 -accel kvm -cpu host \
    -kernel build/O2/NAME.elf -append "WORDS" [-initrd PROGRAM]
```

| Test | What it does |
| :--- | :--- |
| `ticks` | 4,000 timer interrupts, handled in Nitpick, while the interrupted code checks its own sums and errors; it ends with a panic on purpose |
| `threads_test` | Four threads and 4,000 forced switches |
| `heap_test` | Strings, lists, trait objects, a lock whose guard is released on every way out; `-append order` takes two locks in the wrong order |
| `refs_test` | Shared objects in lists, locks inside shared objects, a chain of 100,000 owners |
| `patterns` | Every pattern of the plan's [patterns.md](https://github.com/shaglama/npkos/blob/main/roadmap/patterns.md) in one kernel: owners, locks, shared objects, traits, tables, sums that can overflow |
| `user` | Runs the static program given with `-initrd`: `/bin/busybox` with `-append "uname -a"`, for example |

QEMU leaves with 1 after `exit 0`, and with 3 after a panic.
