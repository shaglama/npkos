# M16: Speed

As fast as Linux where people notice, without giving up a check. Up to here the simple solution was chosen everywhere. Now measurements say where that costs something.

**Ends with**: a report that compares npkos with Linux on the same machine for 25 measurements, none of them worse than twice as slow, and the important ones within 20%.

**Read first**: [verification.md](../verification.md), rule 3 in [AGENTS.md](../../AGENTS.md), and Gregg, "Systems Performance", for the method.

The rule for this milestone: **first a measurement, then a change, then the same measurement.** A change that brings less than 5% on something that matters isn't merged, because it makes the code harder to read. Every card is done with KVM and pinned processors on a named machine, at `-O2`, five runs, with the spread.

### M16.1 What to measure

**After** M8.7, M10.7, M11.22

**Files** `tests/speed/`, `scripts/speed.py`, `research/`

**Do** Small ones: an empty system call, reading 1 byte and 64 KiB from the cache, `open` and `close`, `stat` of a deep path, `fork` and `execve`, a page fault of each kind, a switch between threads and processes through a pipe and a futex, `mmap` and `munmap`, `epoll` with 1,000 descriptors, a signal. With 1 to 16 processors (as `will-it-scale` does).

Large ones: building npkos and Lua, `git status` in a large tree, SQLite, PostgreSQL with `pgbench`, `nginx` with `wrk`, `redis`, `iperf3`, `fio`, unpacking an archive, the start of Python 100 times.

The same virtual machine starts Linux and npkos with the same root. `speed.py` writes a table and compares it with the last one.

**Done when** the table is in `research/`, sorted by how far npkos is behind; the ten worst become the order of the cards that follow.

**Must catch** a measurement that is slower because another program was running: the spread shows it.

**State** open

### M16.2 Counters, and interrupts that can't be turned off

**After** M4.10, M6.20, M7.18, M7.19

**Files** `src/nucleus/{counters,nmi}.npk`, `src/kernel/perf/*.npk`, `src/linux/calls_perf.npk`, `tests/linux/perf.c`

**Read** Intel SDM volume 3B, "Performance Monitoring"; AMD's manual, volume 2, chapter 13; `perf_event_open(2)`

**Do** Without a view into the kernel all of this is guessing. The processor's counters per thread and per processor, with overflow as an NMI that takes the address and the chain of frames.

- An NMI can hit everywhere. It only writes into a buffer of its own processor, takes no lock and touches no page that could be missing. It notes the time, the event, the thread, the registers, whether the kernel or the program was running, and the kernel's own frames. For these the walk of [M1.14](01-machine.md) learns to go from one stack to the next: from the one for interrupts back to the thread's.
- The program's frames are read later, on the way back to it, where a fault is allowed. They don't change until then. So one look answers all samples since the thread came into the kernel. They wait at the thread, not at the processor, because it may move. If it ends first, they go out without the program's frames. Samples for which there was no room are counted (`PERF_RECORD_LOST`).
- The processor holds back a second NMI until the next `iretq`, whoever does it. A fault or a breakpoint inside of the handler ends with one. The entry code has to survive an NMI at any place in the first one, although both begin on the same stack.

`perf_event_open` for hardware, software and trace-point events, the shared ring for samples, groups, reading by `rdpmc`, inheritance. `/sys/bus/event_source`, `perf_event_paranoid`. The kernel's names come from [M1.14](01-machine.md) through `/proc/kallsyms`, for those who may see them.

The same NMI notices processors that hang with interrupts off ([M3.12](03-threads-and-time.md)).

**Done when** `perf stat`, `perf record -g`, `perf top` and `perf report` show the functions of programs and the kernel; an hour of samples at 10 kHz under the torture test does no harm.

**Must catch** an NMI in the middle of the switch between two threads; an NMI inside of an NMI; a sample that gets the frames of another thread, because the one it belongs to has moved.

**State** open

### M16.3 Events of programs and calls

**After** M7.24, M11.13, M16.2

**Files** `src/kernel/trace/{events,probes}.npk`, `src/files/tracefs.npk`, `src/linux/netlink/taskstats.npk`, `tests/linux/trace.c`

**Read** Linux's documents on [events](https://docs.kernel.org/trace/events.html), [probes in programs](https://docs.kernel.org/trace/uprobetracer.html) and [statistics of tasks](https://docs.kernel.org/accounting/taskstats.html)

**Do** Fixed places in the kernel that report what happens: the beginning and end of each system call, a switch between threads, a thread that is woken, page faults, requests to disks. A place that is switched off costs one look at a word. Each has a description in `tracefs`, such as `events/sched/sched_switch/format`, with Linux's names and fields where they mean the same.

- Probes in programs: a breakpoint at a place of a file, for all programs that map it (`uprobes`). Many programs and libraries have such places ready.
- `taskstats` over netlink: how long a thread waited for the processor, disks and memory. `iotop` shows that.

Probes at any place of the kernel (`kprobes`) and Linux's description of its own structures (BTF) don't exist here, so many scripts for `bpftrace` can't work. Say so in ["Where npkos differs from Linux"](../architecture.md#where-npkos-differs-from-linux).

**Done when** `perf trace`, `trace-cmd record -e sched_switch`, `iotop` and `perf probe -x` for a function of the C library show the same as on Linux.

**Must catch** the breakpoint of a probe that gets into the file on the disk.

**State** open

### M16.4 The time without a call

**After** M4.8, M14.1, M16.1

**Files** `src/vdso/`, `scripts/build-vdso.sh`, `src/kernel/start.npk`, `tests/linux/vdso.c`

**Read** `vdso(7)`

**Do** A small shared library that the kernel shows to each program: `__vdso_clock_gettime`, `gettimeofday`, `time`, `clock_getres`, `getcpu`, `getrandom` (its keys live in the program's memory). It reads a page that the kernel updates, with a counter in front and behind so that a reader notices a change in between. `AT_SYSINFO_EHDR` names it, `gdb` and `libunwind` read its tables.

- Written in Nitpick if the compiler can make a library without its runtime, else in assembly. Nitpick's functions check their stack against a word at `%fs:0x70`. In a foreign program this word is the program's own, so the check has to be left out here.
- Each time namespace has a page of its own, with its offsets added. A process that changes its namespace with `setns` ([M14.1](14-containers.md)) gets the other page before the call returns.
- `getrandom` wants memory that may disappear when it gets scarce, and is empty in a child: `MAP_DROPPABLE`. Add it to the mappings with this card.

**Done when** `clock_gettime` costs less than 30 ns, a million times compared with the call: never backwards, never apart; programs that check the symbols' version (`LINUX_2.6`) find them; programs with glibc, with musl and in Go all use it.

**Must catch** a reader that sees half of an update.

**State** open

### M16.5 Huge pages

**After** M10.13, M16.1

**Files** `src/nucleus/{frames,space}.npk`, `src/kernel/{huge,faults}.npk`, `src/files/hugetlbfs.npk`, `tests/linux/huge.c`

**Read** Linux's document on [transparent huge pages](https://docs.kernel.org/admin-guide/mm/transhuge.html); `mmap(2)` on `MAP_HUGETLB`

**Do** Large mappings of anonymous memory get 2 MiB at once if there are some free, as `enabled` and `madvise` say; parts removed or changed split them; a slow thread joins small ones. `mremap`, `fork`, swapping. `hugetlbfs` and `MAP_HUGETLB` with 2 MiB and 1 GiB from a reserved store, which databases, DPDK and QEMU want. Pages of 1 GiB are larger than any block that the store of frames can give. `hugepagesz=` and `hugepages=` on the command line take them out of the memory map before that store gets the rest.

To have some free later on, frames must lie together: keep movable ones (programs, cache) apart from those that can't move, and move the former when needed. [M10.13](10-storage.md) knows who maps them.

**Done when** a program with 8 GiB of random access gets faster by the factor that it gains on Linux; `AnonHugePages` is right; nothing is lost in an hour of random `mmap`, `madvise`, `fork` and faults.

**Must catch** a split that forgets the bit "changed".

**State** open

### M16.6 Page faults side by side

**After** M16.1

**Files** `src/kernel/{mappings,faults}.npk`

**Do** All threads of a program share one lock for its mappings. A program with many threads that touch new memory stands in line. Give each mapping its own state that a fault can hold, find it in a published copy of the tree without the lock, and check that it hasn't changed. Changing the tree waits for the faults in it.

Also: enter neighbours together, and prepare zeroed frames while idle.

**Done when** `will-it-scale page_fault1_threads` grows with the number of processors up to 8, at least to 70%, and the memory torture passes for a night.

**Must catch** a mapping that is removed while a fault in it is under way.

**State** open

### M16.7 Paths without locks

**After** M16.1

**Files** `src/files/{walk,name_cache}.npk`

**Do** Every `open` and `stat` walks a path, and all begin at the same root. Today each step takes the count of a node and a bucket's lock, and all processors write to the same words. Read names under the epoch of [M4.9](04-all-processors.md): the guard covers the whole walk as long as everything is in the cache, each directory has a counter for changes, and only the last node is counted. If anything has changed, walk again in the old way.

**Done when** `stat` of a path with 5 names costs at most 1.5 times what it does on Linux, and 8 processors do 6 times as many.

**Must catch** a name that is moved during the walk and gives access to a file whose directory was closed.

**State** open

### M16.8 Memory that is near

**After** M14.6, M16.5

**Files** `src/nucleus/frames.npk`, `src/kernel/near.npk`, `src/linux/calls_numa.npk`, `tests/linux/numa.c`

**Read** `numa(7)`, `set_mempolicy(2)`, `mbind(2)`, `move_pages(2)`

**Do** Machines with several sockets, and large processors with several parts, have memory that is nearer to some processors. A store of frames per node, taken from the nearest first; the scheduler keeps threads where their memory is. The calls `mbind`, `set_mempolicy`, `get_mempolicy`, `set_mempolicy_home_node`, `migrate_pages`, `move_pages`, the files in `/sys/devices/system/node` and `/proc/PID/numa_maps`. `cpuset.mems`.

**Done when** `numactl --hardware` and its tests agree with a Linux guest with the same nodes; a program with threads on two nodes in QEMU has 95% of its memory near.

**Must catch** a node without memory.

**State** open

### M16.9 `io_uring`

**After** M10.12, M11.22, M11.23

**Files** `src/files/uring/*.npk`, `src/linux/calls_uring.npk`, `tests/linux/uring.c`

**Read** `io_uring(7)`, `io_uring_enter(2)`, `io_uring_register(2)`; Axboe, ["Efficient IO with io_uring"](https://kernel.dk/io_uring.pdf)

**Do** Two rings that the program shares with the kernel. The ring's words come from outside, and can change at any time: each is read once, checked, and then used.

In steps, each a pull request: the rings with `NOP`; read, write, `fsync`, `poll`, timeouts; files (`openat`, `close`, `statx`); sockets; links and draining; registered files and buffers; buffer rings; many answers for one request; the thread of the kernel that looks by itself (`SQPOLL`), and `ublk` if [M13.7](13-linux-drivers.md) wants it. `IORING_REGISTER_PROBE` tells the truth about what is there, because programs ask.

**Whose rights count.** An operation uses the credentials of the thread that submits it, or others that were registered before (`IORING_REGISTER_PERSONALITY`), and not those of whoever made the ring. Tried on Linux on 2026-12-31: a ring made by root opened a file that nobody may read, and answered `EACCES` after the same thread had given up root. Only the kernel's own thread for `SQPOLL` uses those of the ring's maker. What was chosen when the request was submitted stays until it's done. Each operation goes through the same functions as the system call does, never past their checks.

`seccomp` sees `io_uring_enter` and not the operations. So filters forbid the whole ring. For the machine there is `kernel.io_uring_disabled`: with 1, only `CAP_SYS_ADMIN` and the group in `kernel.io_uring_group` can make a ring, with 2 nobody can. Rings that exist already go on working. A ring can travel through a socket and hold that socket at the same time: add it to the search of [M7.27](07-files.md).

**Done when** `liburing`'s tests have a list; `fio` with `io_uring` and Node with it work; the fuzzer of [M11.23](11-network.md) runs on it for a week.

**Must catch** a request that is still running when its ring, its process or its file is gone; one that opens a file with rights that its thread has given up.

**State** open

### M16.10 Faults that a program answers

**After** M16.6

**Files** `src/files/userfaultfd.npk`, `tests/linux/userfaultfd.c`

**Read** `userfaultfd(2)`, `ioctl_userfaultfd(2)`

**Do** A program registers ranges and gets a message for each fault in them; it answers by copying a page in, or zeros, or by taking away the protection. QEMU moves running machines with it, and some languages collect garbage with it. Only `UFFD_USER_MODE_ONLY` for ordinary users.

A fault inside of the kernel's own copy then waits for a program: no lock may be held there that the program needs for its answer.

**Done when** the tests agree with Linux, and QEMU's `postcopy` test passes.

**Must catch** the program that answers and is itself waiting for such a page.

**State** open

### M16.11 Locks that many want

**After** M16.1, M16.2

**Files** `src/nucleus/{spin,lock}.npk`, `src/kernel/sleep_lock.npk`, `tests/speed/locks.npk`, `research/`

**Read** Mellor-Crummey and Scott, "Algorithms for Scalable Synchronization", 1991

**Do** Look with `perf` for locks that processors wait for. For each of the worst five: can the work under it be less, can the table be divided, can it be `Published`? If that doesn't help, there are two better kinds of lock:

- **In turn.** With a simple word, the processor that is closest to the memory gets the lock again and again. In a queue lock each waiter spins on its own word, and the holder passes the lock on. The entry in the list of held locks is the natural place for that word. If never more than 4 wait, a lock with two numbers, "now serving" and "next", is simpler and good enough. The case without a fight must stay as fast as before.
- **Many readers at once**, with a design that doesn't let them write to one shared word.

**Done when** the five are written down with numbers before and after; 16 threads on 8 processors get a lock equally often to within 10%; the decision is in [decisions.md](../decisions.md).

**Must catch** a writer that never gets its turn; a waiter that is forgotten when two leave at the same time.

**State** open

### M16.12 In and out

**After** M1.15, M16.2

**Files** `src/floor/x86_64/entry.asm`, `src/nucleus/threads.npk`

**Do** Every system call pays for the way in and out. Count the cycles of each step and look for what isn't needed each time: saving registers that nobody reads, the reserve that is full already, flags checked one by one instead of in one word, the check of the stack in tiny functions that call nothing (only the compiler can leave it out: a wish for its team).

Processors with FRED (`cpuid` leaf 7, subleaf 1) have a new way in that is faster and has none of the traps of `swapgs`. Use it where it is there.

See whether stacks can be 16 KiB, with the numbers of [M1.15](01-machine.md).

**Done when** an empty system call costs at most 1.3 times what it does on Linux without protections; both ways in pass the tests of [M5.4](05-first-programs.md).

**Must catch** a register of the kernel that is left for the program to see.

**State** open

### M16.13 What the compiler could do better

**After** M16.2

**Files** `research/`

**Do** Compare hot functions of the kernel in Nitpick with the same in C at `-O2`: checks of bounds that could be proved, results that are written to memory and read again, copies of structures, strings that are kept for the lock guards. Write a finding for each with a program of 20 lines and what it costs. This is what the compiler team can use most.

Sort them by how much npkos would gain.

**Done when** there are at least ten findings with numbers, and each detour in [workarounds.md](../workarounds.md) has a price.

**Must catch** a comparison of two programs that don't do the same.

**State** open

### M16.14 The report

**After** M16.4, M16.5, M16.6, M16.7, M16.12

**Files** `research/`, `README.md`

**Do** All measurements of M16.1 again, on two different real machines, npkos against the same version of Debian's Linux. Compare equal with equal: both with their protections against the processors' flaws if [M17.6](17-security.md) is done, else both without (`mitigations=off`). Say where npkos is slower and why. Give the commands, so that others can repeat them.

**Done when** the goal of the milestone is reached or the reasons are written down, and the README links the report.

**Must catch** a number that can't be repeated on another day.

**State** open
