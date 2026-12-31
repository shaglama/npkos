# Nitpick without a system under it

**Question.** The Nitpick compiler makes programs for Linux. Can the same compiler, unchanged, make a kernel whose safety checks still work?

**Answer.** Yes. All checks tried here stop the kernel as they stop a program, at `-O0` and at `-O2`, and the panic names the line.

Tried on 2026-12-31 with npkc `2ab8d2c4`, LLVM 20.1.8, npkasm `8f6366eb`, npkld `899f075a` and QEMU 10.2.1, on an Intel Xeon Gold 6146 with Linux 7.0.

## What the compiler expects of a system

`npkc` writes LLVM IR that calls functions named `npk_*`. In a Linux program they come from the compiler's own runtime. A kernel can define them itself, and needs only those it uses. The first kernel here gets by with ten: the trap and raise entries, four for the origin of an error, two for strings, a refusal to free memory, and `npk_sys6`.

`npk_sys6` is what `sys(NUMBER, …)` calls. In a kernel there is no one to call, so npkos gives the numbers a new meaning: they are the machine's own operations. The function is always inlined. With a constant number, only the instruction is left. This is `port_out8(1017, 0)` in the finished kernel, checks included:

```text
xorl  %eax, %eax
movw  $0x3f9, %dx
outb  %al, %dx
```

## What had to change

| The compiler's output | In a kernel | How |
| :--- | :--- | :--- |
| The stack limit is at `%fs:0x70` | `%fs` belongs to user programs | the build changes it to `%gs:0x70`: [N01](findings.md#n01-a-program-cannot-say-where-its-stack-limit-is) |
| Functions keep data below the stack pointer | an interrupt would overwrite it | `noredzone` on every function, set by `opt` |
| Vector registers for ordinary copies | they hold the user's data | `llc` runs without SSE and x87 |
| Addresses near 0 | the kernel runs in the top 2 GiB | the `kernel` code model |

Null pointers need nothing: the compiler already marks every function with `null_pointer_is_valid`.

## What was tried

`tests/kernel/traps.npk` makes one mistake per boot. The results are in [tests/boot/cases.toml](../tests/boot/cases.toml), and CI repeats them: division by zero, an index past the end, an overflow, a million nested calls on a stack of 64 KiB, an error that passes two callers, and a trap inside `failsafe`.

A mistake that this kernel cannot catch yet is one that the processor reports, such as an access to an address that is not mapped. There is no interrupt table, so the machine resets.

## Sizes and times

| | |
| :--- | :--- |
| Code and constants at `-O2` | 3,536 bytes |
| Compiling the kernel's Nitpick code | 0.5 s |
| QEMU from start to end, emulated processor | 0.17 s, median of 15 (0.13 to 0.24) |
| QEMU from start to end, KVM | 0.26 s, median of 15 (0.15 to 0.57) |

The times are those of `scripts/boot-test.py`'s QEMU command with `-accel tcg -cpu max` and `-accel kvm -cpu host`. Nearly all of it is QEMU itself.

npkasm and npkld build the same kernel as NASM 3.01 and LLD 20.1.8. The segments that the boot loader puts into memory are equal in every byte.
