# M7: Files, and everything that looks like one

On Linux almost everything has a descriptor: files, pipes, terminals, sockets, events, processes. This milestone builds all of that in memory. Disks come in M10. It is the longest milestone, so its cards form four groups: files (1 to 10), waiting and terminals (11 to 16), what the system shows about itself (17 to 19), and the rest.

**Ends with**: a busybox system boots from an archive in memory, with `/proc`, `/sys`, `/dev`, job control in the shell, and 90% of the file-system tests of LTP and gVisor that need no disk.

**Read first**: [Files](../architecture.md#files); in the manual `path_resolution(7)`, `inode(7)`, `open(2)`; [pjdfstest](https://github.com/pjd/pjdfstest), whose 8,000 checks are a good description of the rules; and the order of locks below.

Order of the sleeping locks: mounts being changed, then directories (`lock_two`, the ancestor first in a `rename`), then a file's contents, then a file system's own locks, then pages. The spin locks behind them: name cache, descriptors, wait lists.

### M7.1 Nodes, names and file systems

**After** M6.12

**Files** `src/files/{node,name,file_system}.npk`, `tests/kernel/files_test.npk`

**Do** `Name` is 1 to 255 bytes without `/` and zero, not `.` or `..`, and never treated as text ([D25](../decisions.md#d25-names-are-bytes)).

A `Node` has the file system it belongs to, its number, its kind, and behind a lock its attributes: rights, owner, times, size, number of names. What it can do is a trait:

```nitpick
pub trait:NodeOps = {
    func:find       = Kept<Node>?(Self->:self, Name->:name);
    func:create     = Kept<Node>(Self->:self, Name->:name, NewNode->:what);
    func:remove     = NIL(Self->:self, Name->:name, RemoveKind:kind);
    …
};
```

with one function for each thing a file system does, about 25, whose names and promises this card settles: which lock is held, what was checked before, which errors are allowed. The common code asks a file system only for what makes sense. A function that a file system doesn't have answers with the error that Linux gives.

`FileSystem` has its kind, its options, its root node and a number of its own (`st_dev`).

The unit of time is the nanosecond since 1970, signed 64 bits.

**Done when** a small file system in the test, 30 lines long, with one file, can be walked and read.

**Must catch** a name with a zero byte, or of 256 bytes.

**State** open

### M7.2 A file system in memory

**After** M7.1

**Files** `src/files/tmpfs.npk`, `tests/kernel/tmpfs_test.npk`

**Read** `tmpfs(5)`

**Do** Directories are a `Table` from name to node, plus a `Tree` by a number that only rises. That number is the position when somebody lists the directory, so that files that come and go in between are seen at most once.

A file's contents are frames in a sparse tree by page number. They are its file cache at the same time, so there is only one copy. Holes read as zeros.

Options: `size`, `nr_inodes`, `mode`, `uid`, `gid`; the default is half of memory. Beyond it: `ENOSPC`. Extended attributes of all four kinds, `O_TMPFILE`, and moving within the file system.

**Done when** 100,000 files in one directory are created, listed and removed, with half of the names chosen to be hard for the hash; a file with one byte at 1 TiB takes one frame of data; everything is given back at the end.

**Must catch** a listing that shows a file twice after others were removed.

**State** open

### M7.3 From a path to a node

**After** M7.2

**Files** `src/files/{walk,name_cache,mounts}.npk`, `tests/linux/walk.c`

**Read** `path_resolution(7)`, `openat2(2)`, `symlink(7)`

**Do** The walk starts at the root, the working directory or a descriptor, and takes one name after the other. It needs the right to search in each directory, follows at most 40 links (`ELOOP`), steps onto what is mounted, and can't leave the root through `..`. A path has at most 4,095 bytes. The rules for a slash at the end, an empty path, and the last name being a link depend on the call.

`openat2`'s limits are options of the walk from the beginning: `BENEATH`, `IN_ROOT`, `NO_SYMLINKS`, `NO_MAGICLINKS`, `NO_XDEV`, `CACHED`. If a `rename` happened during a walk with `BENEATH` or `IN_ROOT` that used `..`, answer `EAGAIN`.

Links in `/proc` that lead directly to a node are a kind of their own.

The name cache knows (directory, name) → node or "not there". It is limited, and the least recently used goes first. A file system that others change can turn it off.

**Done when** the test's tree of links, mounts and rights gives the same answers as Linux for 5,000 paths; a walk of 5 cached names costs less than 1 µs under KVM.

**Must catch** a walk that leaves the root because the directory was moved at the same time.

**State** open

### M7.4 Descriptors and open files

**After** M7.3, M6.17

**Files** `src/files/{open_file,files}.npk`, `src/linux/calls_files.npk`, `tests/linux/open.c`

**Read** `open(2)`, `fcntl(2)`, `dup(2)`, `close_range(2)`

**Do** An `OpenFile` has the node, the position, the flags, and what the node's kind adds. `Files` gives the lowest free number, up to the limit (1,024 at first, 1,048,576 at most), and has a bit for close-on-exec. A call takes a `Ref` to the open file, so another thread can close the number at any time.

`open`, `openat`, `openat2`, `creat` with all flags: `EXCL`, `TRUNC`, `APPEND`, `DIRECTORY`, `NOFOLLOW`, `PATH`, `TMPFILE`, `NOATIME`, `NONBLOCK`, `CLOEXEC`, `SYNC`, `DSYNC`, `DIRECT` (here `EINVAL` where a file system can't). `close`, `close_range`, `dup`, `dup2`, `dup3`; `fcntl` with `DUPFD`, `GETFD`, `SETFD`, `GETFL`, `SETFL`, `DUPFD_QUERY`, `CREATED_QUERY`.

What happens when the last owner of an open file goes is its `Ending`; `close` reports an error of that.

Two programs that race for `O_CREAT | O_EXCL`: exactly one wins.

**Done when** the tests agree with Linux; 4 threads open, duplicate and close at random for 10 seconds, and each descriptor always is what its thread believes.

**Must catch** a number that is given out before its place is filled: another thread sees nothing there and must get `EBADF`, and `dup2` over it `EBUSY`.

**State** open

### M7.5 Reading and writing

**After** M7.4

**Files** `src/files/transfer.npk`, `src/linux/calls_transfer.npk`, `tests/linux/transfer.c`

**Read** `read(2)`, `write(2)`, `readv(2)`, `lseek(2)`

**Do** All twelve calls (`read`, `write`, the `p`, `v`, `pv` and `pv2` forms) become one `Transfer`: a list of at most 1,024 pieces of the program's memory, a position, and flags. At most `0x7ffff000` bytes are moved at once.

- If the program's memory ends in the middle, the answer is what was moved so far; `EFAULT` only if that is nothing.
- A signal in the middle: the same with `EINTR`.
- The shared position is locked during a call on a normal file, so two writers don't write over each other.
- `APPEND` finds the end and writes there in one step, under the file's lock.
- Beyond `RLIMIT_FSIZE`: up to it, then `SIGXFSZ` and `EFBIG`.
- Writing takes away the set-user-ID bit.

`lseek` with `SEEK_DATA` and `SEEK_HOLE`. `RWF_*`: what a file system can't do answers `EOPNOTSUPP`.

**Done when** the tests agree; 8 threads append lines to one file, and every line is whole; reading 1 GiB from the cache in pieces of 64 KiB reaches at least half of Linux's speed at `-O2`.

**Must catch** the position that moves although nothing was written.

**State** open

### M7.6 Directories and changing names

**After** M7.4

**Files** `src/files/names.npk`, `src/linux/calls_names.npk`, `tests/linux/names.c`

**Read** `rename(2)`, `unlink(2)`, `link(2)`, `getdents64(2)`

**Do** `getdents64`, `getdents`, `mkdir`, `rmdir`, `unlink`, `link`, `symlink`, `mknod`, `readlink`, `rename` with their `at` forms, `renameat2` with `NOREPLACE`, `EXCHANGE` and `WHITEOUT`, `getcwd`, `chdir`, `fchdir`.

`rename` is the hard one. Both directories are locked, and for a directory that moves, one lock for the whole file system comes first, so that the tree can't turn into a circle: a directory never moves below itself (`EINVAL`). An existing target is replaced in one step: whoever looks sees the old one or the new one. Two names of the same file: nothing happens, and that is success.

A directory that is removed while it is somebody's working directory lives on, empty. `getcwd` answers `ENOENT`.

**Done when** the file operations of pjdfstest pass; 8 threads rename directories at random in one tree for 10 seconds, and afterwards each node is reachable exactly once.

**Must catch** two moves at the same time that hang two directories below each other.

**State** open

### M7.7 What is known about a file

**After** M7.5

**Files** `src/linux/calls_stat.npk`, `src/files/attributes.npk`, `tests/linux/stat.c`

**Read** `stat(2)`, `statx(2)`, `statfs(2)`, `utimensat(2)`, `truncate(2)`

**Do** `stat`, `lstat`, `fstat`, `newfstatat`, `statx` with its mask, including the time of creation, the mount's number and the sizes for direct I/O; `statfs`, `fstatfs`, `ustat`. Device numbers are packed in the way that `makedev(3)` describes, with 12 and 20 bits.

`utimensat`, `utimes`, `futimesat`, `utime` with `UTIME_NOW` and `UTIME_OMIT`. Which call changes which of the times is in `inode(7)`; the time of the last access only if it is older than the last change or than a day (`relatime`).

`truncate`, `ftruncate`: a longer file has a hole; a shorter one loses its pages, also in programs that have mapped them, and the rest of the last page is zero.

**Done when** the tests agree with Linux for every kind of node, `ls -lR --full-time` of a tree looks the same.

**Must catch** a file made shorter and longer again that shows its old bytes.

**State** open

### M7.8 Who may do what

**After** M7.6, M7.7

**Files** `src/files/{rights,access_lists,labels}.npk`, `src/formats/access_list.npk`, `tests/linux/rights.c`

**Read** `path_resolution(7)`, `acl(5)`, `xattr(7)`, `capabilities(7)`, `sticky` in `inode(7)`

**Do** One function decides: owner, group, others, access lists, then capabilities (`DAC_OVERRIDE`, `DAC_READ_SEARCH`, `FOWNER`, `CHOWN`, `FSETID`). It is asked by the common code, never by a file system.

`chmod`, `fchmod`, `fchmodat`, `fchmodat2`, `chown` with its forms, `umask`, `access`, `faccessat`, `faccessat2`. The sticky bit, new files that inherit the group of their directory, bits that `chown` takes away. The protections of links, FIFOs and files in directories that everybody can write (`fs.protected_*`).

Extended attributes: the 12 old calls and the 4 with `at`. `user.` for files and directories, `trusted.` for `CAP_SYS_ADMIN`, `security.` for modules; names of up to 255 and values of up to 65,536 bytes. Access lists are the attributes `system.posix_acl_access` and `_default`: 4 bytes with version 2, then 8 bytes for each entry. `security.capability` is what `execve` reads.

**Done when** pjdfstest passes completely as user 0; `getfacl`, `setfacl`, `getcap`, `setcap` and `tar --acls --xattrs` work; a random test of 10,000 combinations of owner, group, bits and lists agrees with Linux.

**Must catch** the group's rights in effect although an access list's mask takes them away.

**State** open

### M7.9 The files that are there at boot

**After** M7.6

**Files** `src/formats/cpio.npk`, `src/kernel/first_program.npk`, `scripts/make-initramfs.py`, `tests/host/cpio.npk`

**Do** The boot loader's module is an archive in the format `newc`: a header of 110 bytes in hexadecimal digits beginning with `070701` or `070702`, the name, the data, each aligned to 4 bytes, up to the entry `TRAILER!!!`. Several archives can follow each other, with zeros in between. Names with several links share their data. It fills the first tmpfs. An archive that is packed is recognized by its first bytes; the unpackers come with [M10.8](10-storage.md), and until then npkos says so and stops.

Then start `/init`, or what `rdinit=` names, as process 1, with `HOME=/` and `TERM=linux` and the console as descriptors 0, 1 and 2. If there is no program at all, stop with a message that says what was tried.

`make-initramfs.py` builds archives that are the same to the byte each time: sorted, no times.

**Done when** archives from `cpio`, `bsdtar` and our own script give the tree that `cpio -t` lists; an archive cut off anywhere is an error, not a trap; busybox's `sh` is process 1.

**Must catch** a size in the header that is larger than the archive.

**State** open

### M7.10 The file cache, and files in memory

**After** M7.5, M5.8

**Files** `src/files/cache.npk`, `src/kernel/{mappings,faults}.npk`, `tests/linux/mapped.c`

**Read** `mmap(2)`, `msync(2)`

**Do** Each node with contents has a sparse tree of pages. A page is being read, valid, changed, or being written. Whoever needs one that is being read waits for it. A node knows the mappings that show it.

- Shared mappings show the frame itself. It is entered without the right to write. The first write makes the page "changed", and only then is the right added.
- Private mappings show it until the first write, then a copy.
- A fault also enters up to 16 neighbours that are in the cache.
- A shorter file: its pages leave all mappings, and touching them is `SIGBUS`.
- `msync`; `MAP_SHARED_VALIDATE`; `remap_file_pages`, which Linux turns into several mappings, too.

Programs are now mapped from the cache instead of copied. So 100 shells share one copy of the code.

Reading ahead: if a file is read in order, get more than was asked, up to 128 KiB.

**Done when** a write through one mapping is seen by `read` at once, and the other way round; a test with `ftruncate` and four threads that touch the end never sees old data; two copies of a program take the memory of one.

**Must catch** a page that was changed through a mapping and isn't marked.

**State** open

### M7.11 Pipes

**After** M7.5, M3.3

**Files** `src/files/pipe.npk`, `tests/linux/pipe.c`, `tests/speed/pipe.c`

**Read** `pipe(7)`, `fifo(7)`

**Do** A ring of up to 16 pages, or as many as `F_SETPIPE_SZ` says, up to 1 MiB for ordinary users and 16,384 pages in all pipes of one user. Up to 4,096 bytes are written whole or not at all; more can mix. Reading with no writer left: 0. Writing with no reader left: `SIGPIPE` and `EPIPE`. `O_DIRECT` keeps the pieces apart. `FIONREAD`.

FIFOs: opening waits for the other side, unless `O_NONBLOCK`; then writing without a reader is `ENXIO`, and `O_RDWR` never waits.

Whole pages can move between pipes and files later ([M7.24](#m724-copying-inside-the-kernel)), so a piece is a frame, an offset and a length.

**Done when** the tests agree with Linux; 8 writers with 4,096 bytes each never mix; 4 GiB go through at no less than half of Linux's speed.

**Must catch** a writer that isn't woken when the last reader leaves.

**State** open

### M7.12 Waiting for many things

**After** M7.11, M6.7

**Files** `src/files/{ready,epoll}.npk`, `src/linux/calls_poll.npk`, `tests/linux/{poll,epoll}.c`

**Read** `poll(2)`, `select(2)`, `epoll(7)`, `epoll_ctl(2)`

**Do** Everything with a descriptor answers two questions: what is ready now, and on which list do I wait for a change. `poll`, `ppoll`, `select` and `pselect6` queue up on all lists first, then look, then sleep.

`epoll` keeps its interest list as a table by (open file, number), and has a list of the ready ones. When something wakes, it moves there, and `epoll_wait` looks again whether it is still true. `EPOLLET`, `ONESHOT`, `EXCLUSIVE`, `RDHUP`, `WAKEUP`; `epoll_pwait`, `epoll_pwait2`. The structure for events is packed, 12 bytes. An `epoll` can be watched by another one, up to 5 deep and never in a circle (`ELOOP`). When a file is closed for good, it leaves all of them: the file's ending does it, so there is no circle of owners.

**Done when** the tests agree, also for the rare cases of edges; 10,000 pipes with 100 active ones cost the same per event as 100 pipes; gVisor's and LTP's tests of `epoll` pass.

**Must catch** an edge that is lost when data arrives between the look and the return.

**State** open

### M7.13 Events, timers, signals and memory as files

**After** M7.12, M7.10, M6.14

**Files** `src/files/{eventfd,timerfd,signalfd,memfd}.npk`, `tests/linux/special_files.c`

**Read** `eventfd(2)`, `timerfd_create(2)`, `signalfd(2)`, `memfd_create(2)`, and the seals in `fcntl(2)`

**Do** `eventfd` with `EFD_SEMAPHORE`, and its largest value. `timerfd` with the five clocks, and `TFD_TIMER_CANCEL_ON_SET`. `signalfd`: 128 bytes for each signal, those of the thread that reads. `memfd_create`: a file of a hidden tmpfs, with the seals `SEAL`, `SHRINK`, `GROW`, `WRITE`, `FUTURE_WRITE`, `EXEC`, and `MFD_NOEXEC_SEAL`. The write seal is refused while a shared mapping that can write exists.

What `/proc/PID/fd` and `fdinfo` say about each of them.

**Done when** the tests agree with Linux, and Wayland's way of sharing memory (a sealed `memfd` sent to another process) works.

**Must catch** a write through a mapping that was made before the seal.

**State** open

### M7.14 Terminals

**After** M7.12, M6.11

**Files** `src/files/terminal.npk`, `src/structures/line.npk`, `src/linux/ioctl_terminal.npk`, `tests/host/line.npk`, `tests/linux/terminal.c`

**Read** `termios(3)`, `ioctl_tty(2)`, POSIX chapter 11, "General Terminal Interface"

**Do** Between the device and the program sits the line: a pure structure that takes bytes and settings, and returns what to echo, what a reader gets, and which signals to send. In canonical mode a line of up to 4,096 bytes with erase, kill, word erase, reprint, literal next, `EOF`, `EOL`, and `IUTF8`, which erases whole characters. In raw mode `VMIN` and `VTIME` with their four cases. Output with `ONLCR` and tabs. Flow control with `^S` and `^Q`.

The terminal belongs to a session. Reading from the background sends `SIGTTIN`, writing `SIGTTOU` if `TOSTOP`. `^C`, `^\` and `^Z` go to the group in front. When the line is cut or the leader ends: `SIGHUP`, then `EIO`. About 45 `ioctl`s, among them `TCGETS2`, `TIOCSCTTY`, `TIOCGPGRP`, `TIOCSWINSZ` with `SIGWINCH`. `TIOCSTI` is refused with `EIO`, as Linux does by default now.

The serial port becomes `ttyS0`, the console `/dev/console`, and `/dev/tty` is the one of the session.

**Done when** the pure part agrees with a Linux terminal for 100,000 random inputs and settings; job control in `bash` works on the serial port: `^Z`, `bg`, `fg`.

**Must catch** a group in the background that can read.

**State** open

### M7.15 Pseudoterminals

**After** M7.14

**Files** `src/files/{pseudoterminal,devpts}.npk`, `tests/linux/pty.c`

**Read** `pty(7)`, `pts(4)`, `ioctl_tty(2)`

**Do** Opening `/dev/ptmx` makes a pair. The slave appears in the file system `devpts` with a number, owner and rights from the mount options (`gid=5,mode=620,ptmxmode=000`). `TIOCSPTLCK`, `TIOCGPTN`, `TIOCGPTPEER`, packet mode (`TIOCPKT`), `EXTPROC`. Every mount of `devpts` is an instance of its own, which containers need.

Closing the master hangs up the slave. The master reads `EIO` when no slave is open any more, but gets what was written before.

**Done when** `script`, `tmux` and `sshd` work, and `expect` drives a dialogue; the numbers come back.

**Must catch** the last output of a program that ends, which is lost if the hang-up overtakes it.

**State** open

### M7.16 Devices as files

**After** M7.6, M7.15

**Files** `src/files/{devices,devtmpfs}.npk`, `src/drivers/memory_files.npk`, `tests/linux/devices.c`

**Read** `null(4)`, `random(4)`, `tty(4)`, `mknod(2)`; Linux's [list of device numbers](https://www.kernel.org/doc/Documentation/admin-guide/devices.txt)

**Do** A table from (kind, major, minor) to something that makes an open file. A driver registers a range and gets an owner for it. A node with that number opens it, wherever it lies, if the mount has no `nodev`.

`devtmpfs` shows a node for each device that the kernel knows, made by the kernel, with a name and rights that the driver proposes; `udev` changes them later. Without it a system without `udev` has no devices.

`null`, `zero`, `full`, `random`, `urandom`, `kmsg`, `tty`, `console`, `ptmx`. `/dev/zero` can be mapped. `/dev/mem`, `/dev/port` and `/dev/kmem` don't exist.

**Done when** `ls -l /dev` looks like Linux's for these; a device that goes away while it is open answers `ENODEV`, and nothing breaks.

**Must catch** `mknod` of a device by a user without the right.

**State** open

### M7.17 `/proc` for each process

**After** M7.16, M6.18

**Files** `src/files/proc/*.npk`, `src/linux/proc_process.npk`, `tests/linux/proc_process.c`

**Read** `proc(5)` and its pages

**Do** Each file has a function that writes its text into a sink when it is read. Long ones, such as `maps`, are written in pieces that begin at an address, so that nobody needs a buffer for all of it, and no lock is held between two reads.

For a process and for each thread in `task/`: `status`, `stat` (52 fields), `statm`, `cmdline`, `environ`, `comm`, `maps`, `smaps`, `smaps_rollup`, `mem`, `pagemap`, `clear_refs`, `auxv`, `exe`, `cwd`, `root`, `fd/`, `fdinfo/`, `ns/`, `mounts`, `mountinfo`, `mountstats`, `limits`, `io`, `sched`, `schedstat`, `wchan`, `syscall`, `stack`, `oom_score`, `oom_score_adj`, `cgroup`, `uid_map`, `gid_map`, `setgroups`, `loginuid`, `sessionid`, `timers`, `timerslack_ns`, `personality`, `coredump_filter`, `children`, `attr/`, `patch_state` left out. `self` and `thread-self`.

Who may read what: the rules of `ptrace`, `hidepid` and `subset`.

**Done when** a comparison of all files with Linux finds the same fields with the same types and units; `ps`, `top`, `pgrep`, `lsof`, `pmap` and `gdb` work.

**Must catch** a process that ends while its files are read.

**State** open

### M7.18 `/proc` for the system, and its settings

**After** M7.17

**Files** `src/linux/{proc_system,settings}.npk`, `tests/linux/proc_system.c`

**Read** `proc(5)`, `proc_sys(5)`; the descriptions of `sysctl` in Linux's administration guide

**Do** `meminfo`, `cpuinfo`, `stat`, `uptime`, `loadavg`, `version`, `filesystems`, `devices`, `misc`, `partitions`, `diskstats`, `interrupts`, `softirqs`, `vmstat`, `zoneinfo`, `buddyinfo`, `slabinfo`, `swaps`, `modules` (empty), `cmdline`, `consoles`, `crypto`, `locks`, `kmsg`, `keys`, `sysrq-trigger`, `sysvipc/`, `pressure/`, `net/` (from M11), `bus/`.

`/proc/sys` is one table: path, kind of value, smallest and largest, who may write, and where the value lives. Begin with the 150 that `systemd`, `bash`, Chrome, databases and `sysctl -p` of Debian touch. The programs of the [survey](../../research/2026-12-31-what-linux-programs-ask-for.md) are the first list. A setting that npkos can't follow isn't there, rather than there without effect.

**Done when** `free`, `vmstat`, `uptime`, `lscpu` and `sysctl -a` work and agree with what the kernel knows; Debian's `sysctl --system` reports only what is on a list with reasons.

**Must catch** a setting written with a number that is too large.

**State** open

### M7.19 `/sys`

**After** M7.16

**Files** `src/files/sys/*.npk`, `src/kernel/things.npk`, `tests/linux/sys.c`

**Read** `sysfs(5)`; Linux's ABI documents for `/sys`, [stable](https://www.kernel.org/doc/Documentation/ABI/stable/) and [testing](https://www.kernel.org/doc/Documentation/ABI/testing/)

**Do** A tree of things: each has a name, a parent, attributes of up to 4,096 bytes, links to others, and a kind. What a driver or a part of the kernel registers appears, and disappears with its owner. The folders `devices`, `class`, `bus`, `block`, `dev`, `kernel`, `fs`, `module`, `firmware` and `power` are views of the same tree. An attribute can wake those who `poll` it.

First contents: processors with their order and caches, nodes of memory, `class/tty`, `class/mem`, `class/misc`, `kernel/mm/transparent_hugepage`, `kernel/uevent_seqnum`, `kernel/random`, `fs/cgroup` as a place to mount, `module/` with parameters that programs look for.

Devices and their events come with [M9.14](09-devices.md).

**Done when** `lscpu -e`, `lsmem`, `tree /sys` work and `libudev` can walk it; each attribute's name and form agree with Linux's.

**Must catch** an attribute that is read while its owner goes away.

**State** open

### M7.20 Locks on files

**After** M7.4

**Files** `src/files/file_locks.npk`, `src/structures/ranges.npk`, `tests/linux/file_locks.c`

**Read** `flock(2)`, `fcntl(2)`, "Advisory record locking", "Open file description locks", "Leases" and "Managing signals"

**Do** Three kinds that don't mix. `flock` belongs to the open file. Record locks belong to the process, and go away when it closes *any* descriptor of the file. Open-file-description locks have the same ranges, but belong to the open file. The ranges are a pure structure: set, clear, divide, join, find a conflict.

`F_SETLKW` waits, can be interrupted, and answers `EDEADLK` if processes wait for each other in a circle; only for record locks.

Leases with `F_SETLEASE`, and 45 seconds until they are broken by force. `F_SETOWN`, `F_SETSIG`, `O_ASYNC`: a signal when a descriptor becomes ready.

**Done when** the ranges agree with a simple model for 1,000,000 random steps; `sqlite`'s tests of locking pass with several processes.

**Must catch** a record lock that survives the `close` of a second descriptor.

**State** open

### M7.21 News about files

**After** M7.6

**Files** `src/files/{watch,inotify,fanotify}.npk`, `tests/linux/{inotify,fanotify}.c`

**Read** `inotify(7)`, `fanotify(7)`, `fanotify_mark(2)`

**Do** One place in the common code reports what happens to a node and to a name in a directory. Two readers of these reports:

- `inotify`: events of 16 bytes plus the name, filled up with zeros. Two equal ones after each other become one. The cookie joins both halves of a move. `IN_Q_OVERFLOW`, limits per user.
- `fanotify`: marks on nodes, mounts and file systems, reports with a descriptor or a file handle and name, and the classes that ask before something is opened or run.

`F_NOTIFY`, the oldest one, too.

A watch must not keep the node alive, and must cost nothing where nobody watches.

**Done when** the same 200 actions give the same list of events on both systems; `tail -f`, `systemd`'s path units, `watchman` and an editor notice changes.

**Must catch** a watch on a file that is deleted: `IN_DELETE_SELF` and `IN_IGNORED` must come, in this order.

**State** open

### M7.22 Mounts

**After** M7.8, M4.10

**Files** `src/files/mounts.npk`, `src/linux/calls_mount.npk`, `tests/linux/mount.c`

**Read** `mount(2)`, `umount2(2)`, `mount_namespaces(7)`, `pivot_root(2)`, `chroot(2)`

**Do** The tree of mounts of a namespace is one published value. Walking reads it without a lock; a change makes a new one. Each mount has a number, a parent, the place it lies on, the file system and which directory of it is the root, flags of its own (`nosuid`, `nodev`, `noexec`, read-only, `noatime`, …), and its group for propagation.

New mounts, `BIND` and `REC`, `MOVE`, `REMOUNT` with its two meanings, and shared, private, slave and unbindable. How a mount spreads to its peers and slaves is the hardest part: write it as a pure function over the tree, with the tables of `mount_namespaces(7)` as host tests.

`umount2` with `DETACH`, `EXPIRE`, `NOFOLLOW`, and `EBUSY` while something is open. `pivot_root` with all its conditions. `chroot`. `/proc/mounts` and `mountinfo` tell the truth, and wake those who `poll` them.

**Done when** the tests agree with Linux, including `mountinfo` after 100 random operations; LTP's `fs_bind` passes.

**Must catch** a mount that is removed from one peer and stays on the others.

**State** open

### M7.23 The new calls for mounts

**After** M7.22

**Files** `src/linux/calls_mount_new.npk`, `tests/linux/mount_new.c`

**Read** `fsopen(2)`, `move_mount(2)`, `open_tree(2)`, `mount_setattr(2)`, `statmount(2)`, `listmount(2)`

**Do** `fsopen`, `fsconfig`, `fsmount`, `fspick`, with the messages that can be read from the descriptor; `open_tree`, `open_tree_attr`, `move_mount`, `mount_setattr` with `AT_RECURSIVE`; `statmount`, `listmount`. `util-linux`, `systemd` and `runc` try these first.

A mount that isn't attached anywhere belongs to its descriptor, and goes away with it.

Mounts that translate users (`MOUNT_ATTR_IDMAP`) come with [M14.3](14-containers.md).

**Done when** `mount` and `findmnt` of util-linux use only these calls, and the tests agree with Linux.

**Must catch** `mount_setattr` on a tree in which one mount can't be changed: then none may be.

**State** open

### M7.24 Copying inside the kernel

**After** M7.11, M7.10

**Files** `src/files/transfer.npk`, `src/linux/calls_copy.npk`, `tests/linux/copy.c`

**Read** `splice(2)`, `tee(2)`, `vmsplice(2)`, `sendfile(2)`, `copy_file_range(2)`, `fallocate(2)`

**Do** `sendfile`, `splice`, `tee`, `vmsplice` (which copies, because a program's pages don't belong into a pipe), `copy_file_range`. Pages of the cache move into a pipe without a copy, but nobody may write to them there.

`fallocate` with `KEEP_SIZE`, `PUNCH_HOLE`, `ZERO_RANGE`, `COLLAPSE_RANGE`, `INSERT_RANGE`, `UNSHARE_RANGE`; `fadvise64`, `readahead`, `cachestat`; `sync`, `syncfs`, `fsync`, `fdatasync`, `sync_file_range`, which mean something from [M10.1](10-storage.md) on.

**Done when** the tests agree; `cp`, `cat` and `nginx` use them; the source changed after a `splice` shows what Linux shows.

**Must catch** a write into a pipe that changes the file: this was a famous hole in Linux in 2022.

**State** open

### M7.25 Sockets, and those within the machine

**After** M7.12

**Files** `src/net/{socket,unix}.npk`, `src/linux/{calls_socket,socket_options}.npk`, `tests/linux/unix.c`

**Read** `socket(7)`, `unix(7)`, `recv(2)`, `send(2)`, `cmsg(3)`

**Do** A `Socket` has a protocol, a trait with `bind`, `connect`, `listen`, `accept`, `send`, `receive`, `shutdown`, names, options and readiness. The common part handles message headers, flags (`PEEK`, `TRUNC`, `WAITALL`, `DONTWAIT`, `NOSIGNAL`, `CMSG_CLOEXEC`), buffers and their limits, timeouts, and the 40 options of `SOL_SOCKET`. `sendmmsg` and `recvmmsg`.

`AF_UNIX`: streams, datagrams and sequenced packets. Addresses are a path of up to 108 bytes, an abstract name that starts with zero, or none; `bind` with only the family picks a name. The number of waiting connections. `SO_PEERCRED` and `SO_PEERPIDFD` say who connected. What is read after the other side has closed or reset.

**Done when** the tests agree with Linux; X11's and D-Bus's ways of connecting work; a stream moves 4 GiB at no less than half of Linux's speed.

**Must catch** a `connect` that hangs because the listener was closed at that moment.

**State** open

### M7.26 Descriptors that travel

**After** M7.25

**Files** `src/net/{unix,in_flight}.npk`, `tests/linux/pass.c`, `tests/host/in_flight.npk`

**Read** `unix(7)`, "Ancillary messages"

**Do** `SCM_RIGHTS` carries up to 253 open files, `SCM_CREDENTIALS` the sender, checked, `SCM_PIDFD` a descriptor for it. What doesn't fit is closed, and `MSG_CTRUNC` says so. Descriptors on their way count against the sender's limit (`ETOOMANYREFS`).

A socket can carry itself, or two can carry each other. Then their owners form a circle, and nobody can reach them any more. This is the only place in the kernel where that can happen, and it needs a search: when a Unix socket is closed while files are on their way, look at the graph of sockets and messages. A group whose owners are all inside itself is taken apart. The search is a pure function over numbers.

**Done when** the host test agrees with a simple search from outside for 100,000 random graphs; a program that builds circles for 10 seconds leaves nothing behind.

**Must catch** a socket that is taken apart while somebody still holds a descriptor for it.

**State** open

### M7.27 Shared memory, semaphores and message queues

**After** M7.10, M7.12

**Files** `src/linux/ipc/*.npk`, `tests/linux/ipc.c`

**Read** `sysvipc(7)`, `shmget(2)`, `semop(2)`, `msgop(2)`, `mq_overview(7)`

**Do** The 11 calls of System V, with keys, rights, `IPC_STAT` and the others, and their limits. `semtimedop` changes several semaphores at once or none; `SEM_UNDO` takes back what a process did when it ends. Shared memory is a tmpfs file that is mapped. PostgreSQL, X11 and Oracle's descendants need these.

POSIX's queues: `mq_open` and its five relatives, the file system `mqueue`, `poll`, notification by signal and by the `SIGEV_THREAD` socket.

Everything belongs to an IPC namespace value from the start.

**Done when** the tests agree with Linux; `ipcs`, `ipcrm` and PostgreSQL's tests work.

**Must catch** `semop` with two operations of which the second can't happen: the first must not have happened.

**State** open

### M7.28 Handles and rarely used calls

**After** M7.8

**Files** `src/files/handles.npk`, `src/linux/{calls_files,ioctl_files}.npk`, `tests/linux/handles.c`

**Read** `open_by_handle_at(2)`, `ioctl_fs(2)`, `file_getattr(2)`

**Do** `name_to_handle_at`, `open_by_handle_at`: a file system turns a node into up to 128 bytes and back. systemd uses the handles of cgroups. The `ioctl`s that every file has: `FIONBIO`, `FIOASYNC`, `FIOCLEX`, `FIONREAD`, `FS_IOC_GETFLAGS` and `SETFLAGS`, `FS_IOC_FSGETXATTR`, `FIGETBSZ`, `FIFREEZE`; `file_getattr` and `file_setattr`; `sysfs`. Unknown ones answer `ENOTTY`.

`FICLONE` answers `EOPNOTSUPP`, and `cp` then copies.

**Done when** the tests agree; `lsattr` works; a handle of a deleted file answers `ESTALE`.

**Must catch** a handle that is made up: 100,000 random ones open nothing that they shouldn't.

**State** open

### M7.29 All files at once

**After** M7.24, M7.26, M7.27

**Files** `tests/suites/`, `tests/linux/file_torture.c`

**Do** Run `fsstress` and `fsx` from LTP on tmpfs, pjdfstest, the file tests of gVisor and LTP. Write our own torture: threads that open, map, truncate, rename, lock, watch and mount in the same small tree, and check a model.

Put every failure on the list of the suite with a card, or fix it.

**Done when** the milestone's goal is reached, and an hour of torture with 4 processors at both levels ends without a finding.

**Must catch** the planted faults of this milestone.

**State** open
