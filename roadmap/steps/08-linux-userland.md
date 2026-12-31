# M8: Programs from Linux distributions

So far the tests were ours. Now thousands of programs that nobody wrote with npkos in mind show what is missing. No new part of the kernel is planned here: the work is to run, compare, and repair.

**Ends with**: the programs of Alpine and Debian that need neither disk, network nor screen work from an archive in memory: shells, tools, compilers, Python, git, package managers. The suites run every night, and each expected failure has a reason.

**Read first**: [Kinds of tests](../verification.md#kinds-of-tests), decision [D27](../decisions.md#d27-what-a-distribution-brings-is-not-part-of-npkos), and the [survey](../../research/2026-12-31-what-linux-programs-ask-for.md).

**How to find out why a program fails**: run it under `strace -f` on Linux and with `trace` on npkos, compare with `scripts/trace-diff.py`, and look at the first difference. Usually it is a call that answers something else long before the message on the screen. Make a test of ten lines that shows it, repair, and keep the test. If the repair is larger than half a day, write a new card at the end of the milestone it belongs to.

### M8.1 File systems of distributions

**After** M7.9

**Files** `scripts/rootfs.py`, `tests/rootfs/*.toml`, `scripts/make-initramfs.py`

**Do** A `toml` file names the release, the packages, and the hash of each file that is downloaded. The script loads them once into `.tools/rootfs/`, checks the hashes, unpacks them, and makes an archive for boot that is the same to the byte each time. It needs no root: owners and device nodes are written into the archive, not to the disk.

Begin with Alpine's "mini root filesystem" (musl, busybox, 3 MB) and a small Debian made from packages of a fixed day on `snapshot.debian.org` (glibc). Nothing of it is ever committed.

Boot with `scripts/run.sh --root alpine`.

**Done when** both archives are built twice with the same hash, and a shell of each answers `echo hello` on npkos.

**Must catch** a download with a changed byte.

**State** open

### M8.2 Shared libraries

**After** M7.10, M8.1

**Files** `tests/linux/dynamic.py`

**Do** Start every program in `/bin` and `/usr/bin` of both systems with `--version` or `--help`, and compare output and status with the same archive in a `chroot` or a QEMU with Linux. This finds what loaders need: `PT_INTERP`, private mappings of files, `pread64`, `mprotect` after relocation, thread-local storage, `AT_HWCAP2`, `/etc/ld.so.cache`, and the choice of libraries by processor.

A program that behaves differently goes on a list with the reason.

**Done when** all programs of both systems start, or are on the list; 100 of them started at once share their libraries' memory.

**Must catch** a library that is mapped with the wrong rights: a write into its constants must fail as on Linux.

**State** open

### M8.3 Busybox as the whole system

**After** M6.15, M7.30, M8.2

**Files** `tests/suites/busybox/`

**Do** `init` with an `inittab`, `ash`, `mount`, `mdev`, `syslogd`, `crond`, `vi`, `top`, `login`. Run busybox's own test suite inside npkos and on Linux, and compare the two lists.

**Done when** both lists are equal, but for what has a card.

**Must catch** a test that is skipped on npkos and not on Linux: the comparison counts that as a failure.

**State** open

### M8.4 Suites for the interface

**After** M5.16, M6.10, M6.11, M6.16, M6.17, M6.22, M6.23, M7.13, M7.30, M8.2

**Files** `scripts/suites.py`, `tests/suites/{ltp,gvisor,libc-test}/`, `.github/workflows/nightly.yml`

**Do** Build at pinned versions, outside of our repository: the [Linux Test Project](https://github.com/linux-test-project/ltp), gVisor's [tests of system calls](https://github.com/google/gvisor/tree/master/test/syscalls), and [libc-test](https://wiki.musl-libc.org/libc-test.html). They are run inside npkos by a small program that reads a list and reports each result on the serial port. A test that hangs is ended after its time limit, and one that stops the kernel starts a new boot with the next test.

`expected.tsv` has a line for each test that doesn't pass: name, reason, card. The result is compared with it. A test on the list that passes fails the run. Nightly CI runs all of it in several jobs, a pull request a chosen part.

A first run comes early, by hand, as soon as M7.9 can start programs from an archive. Its results are allowed to be bad.

**Done when** all three suites run to their end, and every failure has a line. Count them in `STATUS.md`.

**Must catch** a test that has disappeared from the run.

**State** open

### M8.5 Shells and tools

**After** M6.20, M8.3

**Files** `tests/suites/{bash,coreutils,findutils,grep,sed,gawk,tar,diffutils,procps,strace,gdb}/`

**Do** The test suites of the programs themselves, built on Debian in a container, run on npkos. They find rare things: `sparse` files, times with nanoseconds, signals during pipes, 40 MB arguments, directories 1,000 deep.

`strace -f` on the programs of these suites shows the same calls as on Linux. `gdb` works on a program with threads: break, step, watch a variable, change it, follow `fork` both ways, open a core file. Both use most of `ptrace` ([M6.19](06-processes.md), [M6.20](06-processes.md)).

**Done when** the lists on Linux and npkos agree, but for reasons.

**Must catch** a difference that shows up only with `--jobs 4`.

**State** open

### M8.6 Compilers and languages

**After** M8.4

**Files** `tests/suites/{gcc,python,perl,git,go,rust,node}/`

**Do** `gcc` and `clang` build busybox and Lua inside npkos, and the results are identical to those from Linux. The suites of Python (400 modules), Perl and git. Programs in Go, which call the kernel directly and use signals to switch their threads, in Rust, and in JavaScript with Node, whose compiler writes code into memory while running.

Memory for boot: up to 4 GiB in QEMU. If the archive gets too large, take 9p ([M9.12](09-devices.md)).

**Done when** each of them builds and runs its example, and the suites agree with Linux but for the list.

**Must catch** signals that hit a Go program in the middle of a system call.

**State** open

### M8.7 Nitpick on npkos

**After** M8.6

**Files** `tests/suites/nitpick/`

**Do** Run `npkc`, LLVM, npkasm and npkld inside npkos and compile the examples of the language, the compiler's own tests, and in the end npkos itself. The result must be the same to the byte as the one from Linux.

This is also the best load that we have for memory and processes. Measure the time against Linux in the same virtual machine.

**Done when** npkos builds npkos, with the same hash.

**Must catch** a difference in the order of `getdents64`, on which a build must not depend.

**State** open

### M8.8 Package managers

**After** M8.5

**Files** `tests/suites/packages/`

**Do** `apk` and `apt` with `dpkg` install, update and remove packages from a small archive on the image. They use `chroot`, `flock`, `fsync`, `rename`, hard links, set-user-ID bits, triggers, and scripts of all kinds.

**Done when** 200 packages from each are installed and removed again; `dpkg --verify` finds nothing, and the lists of files with their rights are the same as after the same steps on Linux.

**Must catch** a set-user-ID bit that is lost when the owner is changed after the rights.

**State** open

### M8.9 Starting a system

**After** M8.5

**Files** `tests/suites/init/`

**Do** Alpine with OpenRC, and Debian with `sysvinit`, start to a login prompt and stop in order. `getty`, `login`, `su`, `sudo`, PAM, `cron`, `syslog`, `udevd` as far as it goes without devices. systemd needs control groups and follows in [M14.13](14-containers.md).

**Done when** both systems start, a user logs in and out, and `poweroff` ends QEMU; the boot messages have no error that Linux doesn't have too.

**Must catch** processes that are left over after the shutdown.

**State** open

### M8.10 Servers and databases without a network

**After** M6.10, M8.5

**Files** `tests/suites/{sqlite,postgres,redis}/`

**Do** Over Unix sockets: SQLite's test suite, PostgreSQL's `make check`, Redis. They are strict about locks, `fsync`, shared memory, and what a `read` returns.

**Done when** the suites agree with Linux.

**Must catch** a lost wake-up under load: `pgbench` with 50 clients for 10 minutes.

**State** open

### M8.11 Programs for other processors and from other times

**After** M6.5, M7.18, M7.22

**Files** `src/kernel/{start,faults}.npk`, `src/linux/table.npk`, `src/files/binfmt_misc.npk`, `tests/linux/foreign.c`

**Do** npkos doesn't run programs for 32-bit x86 yet ([M20.7](20-second-architecture.md)), nor the rare ones for x32. Make the refusal clear: `ENOEXEC` for the files, with one line in the log that says why; a fault for `int 0x80`, until [M15.20](15-screen-and-sound.md) needs it for two calls; and `ENOSYS` for numbers with the bit `0x40000000`.

`binfmt_misc` is a file system that is mounted at `/proc/sys/fs/binfmt_misc`. A line written to `register` has a name, a pattern of bytes or an ending, an interpreter, and the flags `P`, `O`, `C` and `F`. `status` and one file for each entry turn it on and off. With it, `qemu-user` runs programs for other processors, also those for 32-bit x86.

Static programs from before 2012 call the kernel at fixed addresses: `gettimeofday` at `0xffffffffff600000`, `time` at +`0x400`, `getcpu` at +`0x800`. Nothing is mapped there. If a program jumps to one of the three, the page fault answers the call and goes on at the return address. Reading there is a `SIGSEGV`, and `/proc/self/maps` has the line `--xp … [vsyscall]`, as Linux has today.

**Done when** the test agrees with a Linux that was built without these; an ARM program runs through `qemu-user`, also in a `chroot` (flag `F`); `bash` from CentOS 6 starts.

**Must catch** a table entry whose pattern is longer than what was read from the file.

**State** open

### M8.12 Long and hard

**After** M4.10, M8.6, M8.10

**Files** `tests/suites/stress/`, `scripts/soak.py`

**Do** `stress-ng` with each of its classes one after the other, then all together, for a night, with little memory. The same with `trinity`, which calls the kernel with arguments that are almost right. Afterwards the kernel must be as at the beginning: the counts of frames, objects, threads and descriptors are compared.

Until [M10.2](10-storage.md) frees memory by itself, choose sizes that fit.

**Done when** 12 hours on 4 processors end without a finding at both levels.

**Must catch** a leak of one object for each 1,000 processes.

**State** open

### M8.13 Modules that are built in

**After** M7.24, M8.5

**Files** `abi/modules.toml`, `scripts/modules.py`, `src/linux/proc_system.npk`, `tests/linux/modules.sh`

**Read** `modprobe(8)`, `modules.dep(5)`; "Kconfig" in Linux's build documentation

**Do** npkos loads no modules ([D11](../decisions.md#d11-linuxs-drivers-run-in-processes-not-in-the-kernel)), but many programs ask for one: `modprobe overlay` in Docker's scripts, `systemd-modules-load`, `iptables`. They look into `/lib/modules/6.18.0-npkos/`. With the right files there, `modprobe` is content with what the kernel has, and fails clearly for what it doesn't have.

- `abi/modules.toml` names each of Linux's modules whose work npkos does, with its aliases (`fs-ext4`, `net-pf-10`) and the card that brought it. A test compares the list with what the kernel registers, so that it never promises too much.
- From it come `modules.builtin`, `modules.builtin.modinfo`, `modules.order`, an empty `modules.dep`, and what `depmod` makes of them.
- `/boot/config-6.18.0-npkos` and `/proc/config.gz` say the same in the form of Linux's configuration: `CONFIG_OVERLAY_FS=y`. Installers read them. Only lines for things that exist.

**Done when** `modprobe overlay` succeeds as soon as overlayfs exists, and not before; `modprobe nouveau` says that there is no such module; `lsmod` prints an empty list; Docker's `check-config.sh` shows what is there and what is missing.

**Must catch** a name on the list whose feature was taken out of the kernel.

**State** open

### M8.14 The survey, on npkos

**After** M8.9

**Files** `research/`, `README.md`

**Do** Repeat the [survey](../../research/2026-12-31-what-linux-programs-ask-for.md) with the same 32 groups of programs, this time on npkos. For each: works, works partly, doesn't, and which card will change that. Write it down with the version and the date, and put the table's summary into the README.

This is what users look at first. It is honest, and it is repeated at the end of each milestone from here on.

**Done when** the table is in `research/` and the README, made by a script.

**Must catch** a program that has stopped working since the last time.

**State** open

### M8.15 Version 0.1

**After** M1.10, M1.15, M2.13, M5.14, M8.7, M8.8, M8.10, M8.11, M8.12, M8.13, M8.14

**Files** `.github/workflows/release.yml`, `CHANGELOG.md`, `scripts/try.sh`, `README.md`

**Read** [semantic versioning](https://semver.org/)

**Do** The first version that is made for others: one command starts QEMU, and there is a shell.

- A tag starts the workflow. It builds the kernel twice and compares, runs all tests and suites, and publishes the kernel, the script, a list of hashes and a signature. A tag on a commit whose nightly run wasn't green is refused.
- `try.sh` gets Alpine's small root file system from Alpine's own server, checks its hash against the one in the release, makes the archive for boot, and starts QEMU, with KVM if there is one. So no program of other people is part of our release.
- `CHANGELOG.md`: what is new, what works, what is known to be broken. While the first number is 0, everything can change; say so.
- The table of M8.14 belongs to the release, and so do the measurements against Linux.

Later versions are the rows of [the table of versions](../README.md#versions).

**Done when** version 0.1.0 is out by the workflow alone; on a new Ubuntu and a new Fedora with nothing but QEMU installed, the script leads to a shell in which `apk info` works; the README begins with how to try it.

**Must catch** a release from a commit whose nightly tests failed.

**State** open
