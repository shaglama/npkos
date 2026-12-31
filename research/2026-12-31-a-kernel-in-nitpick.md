# The hard parts of a kernel, tried in Nitpick

**Question.** Can Nitpick, as it is today, do what only kernels do: take interrupts, switch threads, share objects safely, and run a program that was made for Linux?

**Answer.** Yes, all of it, with 860 lines of assembly and LLVM IR underneath. Three things need a detour, and the detours work: values that give something back when they go away, shared objects that hold lists, and registers of devices.

Tried on 2026-12-31 with npkc `2ab8d2c4`, LLVM 20.1.8 and QEMU 10.2.1 on an Intel Xeon Gold 6146 with Linux 7.0. That machine is a virtual machine itself, so the kernels ran two levels deep under KVM. The code is the tag [`prototype-1`](https://github.com/shaglama/npkos/tree/prototype-1), and `PROTOTYPE.md` in it says how to run each test. Every test passed at `-O0` and `-O2`, with KVM and with QEMU's emulated processor.

## Interrupts and errors

A handler written in Nitpick can run in the middle of any other Nitpick code, even code that is just passing an error up. The test let a timer interrupt a busy loop 4,000 times. The handler used `fail` itself every second time. Three things had to be right:

- **The error trail is saved.** The compiler's code keeps the places an error has passed in two words of its runtime (`npk_chain_push` and its relatives). The trap entry saves and clears them, and puts them back at the end.
- **An interrupt gets its own stack**, with its own limit word at `%gs:0x70`. Otherwise it would need room on every kernel stack.
- **The stack is aligned again.** An interrupt can hit when the stack pointer is only 8-byte aligned.

An access to an address that isn't mapped now ends in a report with the address, not in a reset.

## Threads

Four kernel threads, switched by the timer wherever they happened to be: 4,000 switches, and each thread checked its own sums and its own errors all the time. A switch has to change the stack pointer, the limit word and the error trail together.

## Programs made for Linux

With a loader for static programs, page faults and 30 system calls (600 lines of Nitpick), these ran without changes:

| Program | System calls | Page faults |
| :--- | --: | --: |
| A static Nitpick program, compiled for Linux | 31 | 8 |
| A static C program with glibc: `printf`, `malloc`, floating point | 19 | 78 |
| Ubuntu's `/bin/busybox`: `uname -a`, `echo`, `sh -c`, `factor` | 17 to 27 | 5 to 7 |

`uname -a` answers `Linux npkos 6.18.0-npkos #1 Nitpick on the bare machine x86_64 GNU/Linux`.

## What it costs

In processor cycles, under KVM, the mean of a million in a loop unless noted:

| | `-O2` | `-O0` |
| :--- | --: | --: |
| Take a lock and give it back | 49 | 264 |
| Allocate and free 100 bytes | 96 | 198 |
| Copy a counted reference, look at the object, drop the copy | 39 | 143 |
| `getppid()` from a user program | 116 | 177 |

`getppid()` takes 2,016 cycles on the Linux that hosts these machines. This is not a fair race: that Linux isolates its page tables and guards against several faults of this processor, and npkos does none of that yet. A page fault costs about the same in both, 9,000 cycles, and nearly all of it is the two levels of virtualization.

## Owners that give something back

A kernel lives from pairs: lock and unlock, take and give back. Forgetting the second half on some path is the classic mistake. Languages with destructors let a value do it when it goes away. Nitpick has none, but it does free the text of a `string` that goes away, on every way out of a block, by calling `npk_dalloc`. That function belongs to the floor, so it is ours.

So a **hold** is a `string` whose text is the thing that is held. Two words before the thing say what it is: a block of the heap, a shared object or a taken lock. `npk_dalloc` looks there and does the right thing. A function that fails in the middle gives its locks back without a line of code for it. The test had 500 failures of this kind and found no lock taken afterwards.

Three types are built on it:

- **`Held<T>`**, the right to use what a `Lock<T>` protects, until the end of the block.
- **`Kept<T>`**, one of the owners of a shared `T`, for fields and lists.
- **`Ref<T>`**, the same for a local variable. Only through a `Ref` is the object reached.

What matters is what the compiler then refuses. These were tried, one small program each:

| Mistake | Answer |
| :--- | :--- |
| Return the protected value, or a pointer into it, after the guard is gone | `BORROW-001` |
| Keep such a pointer in a variable outside of the guard's block | `BORROW-002` |
| Give the guard away and use the pointer | `BORROW-013` |
| Move the lock while it is held | `BORROW-013` |
| Return a guard for a lock that dies with the function | `BORROW-001` |
| Keep a guard in a structure that lives longer | `BORROW-002` |
| Drop the reference to an object while a guard inside it is alive | `BORROW-013` |
| Take a string out of the protected value | `TYPE-104` |
| Make a reference out of a number, or change one | `TYPE-079` |
| Reach an object through a `Kept` | `TYPE-007` |

One mistake gets through: assigning a new object to a local `Ref` while a pointer into the old one is in use. The compiler can't know that the old object goes away. So `scripts/check-repo.py` will refuse to assign to such a variable.

An owner may own the next owner, and so on. The test dropped a chain of 100,000. They are given back in a loop, so the stack doesn't grow.

### Three rules that follow from the compiler

1. **One line per shared type.** A generic function may not turn an address into a pointer to a type that holds a `List` ([N08](findings.md#n08-generic-code-cannot-point-to-a-type-that-holds-a-list)). So each shared type has its own accessor, always the same line with another name in it. It looks like it does more than it does: the first branch never runs, and only tells the compiler what the pointer depends on.

   ```nitpick
   func:file = File->(Ref<File>->:r) never fails { if (r.place == 0i64) { pass raw none(r); } pass #wild_ptr<File>(r.place) =>! File->; };
   ```

2. **Trait objects and enums with a payload live behind a `Kept`**, not directly in a locked or shared type. Otherwise the compiler has to assume that they may hold anything, and refuses changes to every list nearby.
3. **Types stay shallow.** The compiler looks a few levels deep, and refuses what is deeper ([N09](findings.md#n09-a-type-that-is-nested-too-deeply-is-refused-as-if-it-held-a-list)). A function that works on the state of an object takes the lock or the state as its parameter, which starts the count again.

## Other things worth knowing

- **385 system calls are one jump table.** A `pick` over all of Linux's numbers compiles in 0.6 seconds.
- **Stack frames are small.** Without optimization the mean is 110 bytes. The largest belong to functions that build big structures from literals: up to 5 KB.
- **The prover works on kernel code, but it needs help.** `npkc --obligations` wrote 48 questions about `refs_test` in 4 seconds. z3 4.16.0 proved 13 of them. For 33 it found values that would break the rule, which means that the function has to state what it expects of its caller. It had no answer to 2 within 15 seconds.
- **npkasm and npkld have what a kernel needs beyond today**: 16-bit code for starting other processors, macros for 256 trap entries, shared objects with symbol versions for the vDSO, relocations for loading a kernel at a random address.
