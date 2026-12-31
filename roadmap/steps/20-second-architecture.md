# M20: Other processors

npkos on 64-bit ARM, later on RISC-V, and programs for 32-bit x86 on the machines it already runs on.

**Ends with**: the same tests pass on ARM in QEMU and on one board; Steam's 32-bit programs and old games start on x86-64.

**Read first**: decision [D02](../decisions.md#d02-linuxs-x86-64-interface-as-of-618-and-70). This milestone waits for the compiler: today it has one target. Only M20.1 and M20.7 can be done before that.

### M20.1 What belongs to the processor

**After** M4.10

**Files** `src/nucleus/`, `src/floor/x86_64/`, `scripts/check-repo.py`

**Do** Go through the kernel and find everything that is only true on x86-64: page-table bits, the frame of registers, `rflags`, MSRs, ports, the order of memory, the size of the red zone, `cpuid`. Move it to `src/nucleus/x86_64/` behind functions with the same names for each processor. Order of memory is the most dangerous one: x86 forgives what ARM doesn't. Mark each place where one processor tells another something, and use atomics with a named order there.

It is cheap to do this early and to keep it with a check: no name of an x86 register outside of these folders.

**Done when** the check is in place, all tests pass, and no measurement that exists by then is slower.

**Must catch** a file outside of the folders that names a bit of `cr4`.

**State** open

### M20.2 The tools

**After** M20.1

**Files** `scripts/{toolchain,build}.sh`, `research/findings.md`

**Do** When `npkc` can compile for `aarch64`: what does it call at run time, where does it expect the stack limit, which system registers may its code use (`tpidr_el0`, `x18`), does it use vector registers for copies, what about `sys`? The same questions as in the first research for x86-64. Assembly by LLVM if npkasm has no ARM; the reference image as before.

**Done when** a program without a runtime prints a letter in `qemu-system-aarch64 -M virt -cpu cortex-a57`. Without the last two words this machine has a processor with 32 bits.

**Must catch** a wrong place of the stack limit: a deep recursion must stop.

**State** open

### M20.3 The floor for ARM

**After** M20.2

**Files** `src/floor/aarch64/`, `src/nucleus/aarch64/`

**Read** the "Arm Architecture Reference Manual" for A-profile, parts D1, D5, D7 and D8; Linux's [boot protocol for arm64](https://docs.kernel.org/arch/arm64/booting.html)

**Do** Start at exception level 1 or 2, page tables with 4 KiB and 48 bits, attributes of memory, the 16 entries of the vector table, switching threads, system calls by `svc`, user access without privileges (`ldtr`), PAN, breaking before making when an entry changes, cleaning the instruction cache after code is written.

Where the memory and the serial port (PL011) are is in the device tree, whose address arrives in `x0`. Read only these two here; the rest comes with [M20.5](#m205-machines-that-describe-themselves).

**Done when** the tests of M1 and M2 pass, and those of M3 that need no timer. Those of x86 are left out.

**Must catch** code that was loaded and is run before the instruction cache knows about it.

**State** open

### M20.4 Interrupts, time and the other processors

**After** M20.3

**Files** `src/nucleus/aarch64/{gic,timer,psci}.npk`

**Read** Arm's GICv3 and v4 architecture specification; "Power State Coordination Interface"

**Do** Two interrupt controllers: first version 2, which many small boards have, then version 3 with messages from devices (ITS). Choose them with `-M virt,gic-version=2` and `3`. The architecture's timer, messages between processors, IOMMU (SMMUv3). Processors start by a call to the firmware (PSCI); on some boards they wait for an address in memory instead.

**Done when** all tests of M3 and M4 pass in QEMU with 8 processors and with both controllers.

**Must catch** the timer's interrupt that stays on, because the handler hasn't set the next time yet: it would come again without end.

**State** open

### M20.5 Machines that describe themselves

**After** M20.4

**Files** `src/formats/device_tree.npk`, `src/drivers/`

**Read** the [Devicetree Specification](https://www.devicetree.org/specifications/)

**Do** ARM boards have a device tree instead of ACPI; servers have ACPI. Parse it as input from outside, find the processors, the interrupt controller, PCI and the other devices. Virtio over MMIO. Then one board that is easy to get.

**Done when** npkos starts on QEMU's `virt`, on a virtual machine in a cloud, and on a board; there the torture test of M4 runs for a night. QEMU hides wrong orders of memory, and only a real ARM processor shows them.

**Must catch** a node whose size cells don't fit its parent; a barrier that was taken out on purpose: the test on the board has to fail.

**State** open

### M20.6 Linux's interface for ARM

**After** M8.4, M16.4, M20.5

**Files** `abi/`, `src/linux/table_generic.npk`

**Do** Another table of numbers (the generic one, without the old calls), another layout for some structures (`stat`, `sigcontext`, registers for `ptrace`), `AT_HWCAP` with other bits, vDSO with `__kernel_clock_gettime`, vector registers of variable length (SVE), signals. `scripts/abi.py` checks against the headers for this target.

**Done when** Debian for arm64 starts, and the suites have the same results as on x86-64.

**Must catch** a structure that has the x86 layout by mistake.

**State** open

### M20.7 32-bit programs on x86-64

**After** M8.11, M14.14, M15.20

**Files** `src/linux/i386/*.npk`, `src/floor/x86_64/entry_32.asm`, `abi/i386/*.toml`

**Do** Wine's older programs, Steam and many games are 32-bit x86. The segments are there since [M15.20](15-screen-and-sound.md). What is missing: `int 0x80` for all calls, `sysenter` and, on AMD's processors, `syscall` from 32-bit code (`CSTAR`), both through a vDSO; a table of about 460 calls with their own numbers, structures with 32-bit pointers and times, 64-bit values in two registers, signal frames, `ptrace` and core files, `ioctl`s with structures of other sizes (sound and graphics have many).

Each of these is one more way into the kernel. So it is a part of its own that a setting can turn off, and it only translates: it calls the same functions as the 64-bit table, never does anything itself.

Until then `qemu-user` runs such programs ([M8.11](08-linux-userland.md)).

**Done when** Debian's `i386` programs run in a `chroot`, LTP built for 32 bits has a list, and Wine starts a 32-bit program.

**Must catch** a pointer whose upper half isn't zero.

**State** open

### M20.8 RISC-V

**After** M20.6

**Files** `src/floor/riscv64/`, `src/nucleus/riscv64/`

**Read** the RISC-V privileged specification; the SBI and AIA specifications

**Do** Not before 1.0. The third one shows whether the division of M20.1 is right. The same steps: tools, floor, interrupts (PLIC, then AIA), device tree, table of calls (the generic one, again).

**Done when** Debian for riscv64 starts in QEMU and on one board; what had to be changed outside of the folders for this processor is written down, and is less than 100 lines.

**Must catch** an extension that is used without asking whether the processor has it.

**State** open
