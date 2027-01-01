# M7: Files, and everything that looks like one

On Linux almost everything has a descriptor: files, pipes, terminals, sockets, events, processes. This milestone builds all of that in memory. Disks come in M10. It is the longest milestone, so its cards form four groups: files (1 to 10), waiting and terminals (11 to 16), what the system shows about itself (17 to 19), and the rest.

**Ends with**: a busybox system boots from an archive in memory, with `/proc`, `/sys`, `/dev`, job control in the shell, and 90% of the file-system tests of LTP and gVisor that need no disk.

**Read first**: [Files](../architecture.md#files); in the manual `path_resolution(7)`, `inode(7)`, `open(2)`; [pjdfstest](https://github.com/pjd/pjdfstest), whose 8,000 checks are a good description of the rules; and the order of locks below.

**The order of locks.** First the sleeping ones, from the outside to the inside:

1. mounts being changed;
2. the position of an open file;
3. the lock for moves within a file system, then directories, then a file's contents;
4. the mappings of a space;
5. a file system's own locks, among them ext4's open handle ([M10.6](10-storage.md));
6. a page of a file;
7. the list of the mappings that show a file.

The spin locks behind them: page tables, name cache, descriptors, wait lists. Four rules follow:

- **Copying to or from a program can fault, and a fault takes the mappings.** So a sleeping lock that is held during such a copy comes before them. This is also true for pipes, terminals and sockets.
- **A page isn't a `SleepLock`.** A request can hold hundreds of pages, and often another thread lets go of them: the one that hears from the disk. So "locked" is a bit in the page's record, and whoever waits for it is in one of 256 wait lists, chosen by the frame's number.
- **Whoever starts from a page never wants the mappings of a space.** Writing back, shortening a file and getting memory back do that, and look for those who show the page. A fault that holds the mappings may be waiting for just this page. So they take the list in number 7, and then only the spin lock of each page table ([M5.6](05-first-programs.md)). `munmap` takes its mapping off this list before it gives tables back.
- **An overlay calls the common code for its layers** while it holds its own directory ([M10.10](10-storage.md)). So the locks in number 3 exist three times. A file system on a disk has depth 0, and an overlay one more than its deepest layer, at most 2. Depth 2 comes first and 0 last. An overlay's own locks belong to its depth.

One call can need up to four directories. So their locks have four levels in a row: parent, second parent, child, second child. The rules are the ones in Linux's description of [directory locking](https://docs.kernel.org/filesystems/directory-locking.html):

- Creating a name takes the parent. Removing a directory takes the parent, then the directory.
- A move within one directory takes this directory, and then the one that is replaced, if there is one. The one that is moved keeps its parent, so it isn't locked.
- A move from one directory to another takes the file system's lock for moves first. While somebody holds it, no directory changes its place, so it is certain whether one parent lies above the other. That one is taken first. If neither does, the source's is. Then comes a look in both directions, because neither source nor target may lie above the other's parent ([M7.6](#m76-directories-and-changing-names)). Only after that are the directories locked that are moved or replaced, the source first.

So everybody locks from the root downwards, and no circle is possible.

### M7.1 Nodes, names and file systems

**After** M6.13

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

A time is a number of seconds since 1970, signed 64 bits, and nanoseconds from 0 to 999,999,999. A single number of nanoseconds would end in the year 2262, and programs set later times than that (tried with 2500).

**Done when** a small file system in the test, 30 lines long, with one file, can be walked and read.

**Must catch** a name with a zero byte, or of 256 bytes; a time in the year 2500 that comes back as another one.

**State** open

### M7.2 A file system in memory

**After** M7.1

**Files** `src/files/tmpfs.npk`, `tests/kernel/tmpfs_test.npk`

**Read** `tmpfs(5)`

**Do** Directories are a `Table` from name to node, plus a `Tree` by a number that only rises. That number is the position when somebody lists the directory, so that files that come and go in between are seen at most once.

Use [SipHash-2-4](02-memory.md#m227-tables-with-colliding-keys) on the name bytes with a key from [M5.11](05-first-programs.md#m511-random-numbers). Keep the key for the lifetime of that table. Check the full name at each matching hash before treating it as the same entry.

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

**After** M6.18, M7.3

**Files** `src/files/{open_file,files}.npk`, `src/linux/calls_files.npk`, `tests/linux/open.c`

**Read** `open(2)`, `fcntl(2)`, `dup(2)`, `close_range(2)`

**Do** An `OpenFile` has the node, the position, the flags, and what the node's kind adds. `Files` gives the lowest free number, up to the limit (1,024 at first, 1,048,576 at most), and has a bit for close-on-exec. A call takes a `Ref` to the open file, so another thread can close the number at any time.

`open`, `openat`, `openat2`, `creat` with all flags: `EXCL`, `TRUNC`, `APPEND`, `DIRECTORY`, `NOFOLLOW`, `PATH`, `TMPFILE`, `NOATIME`, `NONBLOCK`, `CLOEXEC`, `SYNC`, `DSYNC`, `DIRECT` (here `EINVAL` where a file system can't). `close`, `close_range`, `dup`, `dup2`, `dup3`; `fcntl` with `DUPFD`, `DUPFD_CLOEXEC`, `GETFD`, `SETFD`, `GETFL`, `SETFL`, `DUPFD_QUERY`, `CREATED_QUERY`.

`ioctl` goes to whatever the descriptor is. Only `FIOCLEX`, `FIONCLEX` and `FIONBIO` are the same for all. `FIONREAD` on a file answers its size minus the position, also below 0. Pipes, terminals, streams and `inotify` say how much can be read. Directories, `eventfd`, `timerfd`, `signalfd`, `pidfd` and netlink sockets answer `ENOTTY`, and `epoll` `EINVAL`. `FIOASYNC` is `ENOTTY` for all that can't send `SIGIO`: files, directories, `epoll`, and the four with `fd` in their names. A request that nobody knows is `ENOTTY`.

`close` first takes the number away. Then it calls the open file's `flush`, each time and at once, also if other owners are left: the record locks of the process end there ([M7.20](#m720-locks-on-files)), and a file system can report an error, which becomes the answer of `close`. What has to happen when the last owner goes is the open file's `Ending`. That can come later, and can't report anything to anybody.

Two programs that race for `O_CREAT | O_EXCL`: exactly one wins.

**Done when** the tests agree with Linux; 4 threads open, duplicate and close at random for 10 seconds, and each descriptor always is what its thread believes.

**Must catch** a `close` that calls `flush` only for the last owner; a number that is given out before its place is filled: another thread sees nothing there and must get `EBADF`, and `dup2` over it `EBUSY`.

**State** open

### M7.5 Reading and writing

**After** M7.4

**Files** `src/files/transfer.npk`, `src/linux/calls_transfer.npk`, `tests/linux/transfer.c`

**Read** `read(2)`, `write(2)`, `readv(2)`, `lseek(2)`

**Do** All ten calls (`read`, `write`, the `p`, `v`, `pv` and `pv2` forms) become one `Transfer`: a list of at most 1,024 pieces of the program's memory, a position, and flags. At most `0x7ffff000` bytes are moved at once.

- If the program's memory ends in the middle, the answer is what was moved so far; `EFAULT` only if that is nothing.
- A signal in the middle: the same with `EINTR`.
- The shared position is locked during a call on a normal file, so two writers don't write over each other.
- `APPEND` finds the end and writes there in one step, under the file's lock.
- Beyond `RLIMIT_FSIZE`: up to it, then `SIGXFSZ` and `EFBIG`.
- Writing takes away the set-user-ID bit, the set-group-ID bit if the group may run the file or the writer isn't in it, and always the attribute `security.capability`. Making a file shorter or longer does the same. Only the two bits stay for a program with `CAP_FSETID`.

`lseek` with `SEEK_DATA` and `SEEK_HOLE`. `RWF_*`: what a file system can't do answers `EOPNOTSUPP`.

`fsync`, `fdatasync`, `sync`, `syncfs` and `sync_file_range` check their arguments and are done: there is nothing but memory yet. [M10.1](10-storage.md) gives them something to do.

**Done when** the tests agree; 8 threads append lines to one file, and every line is whole; reading 1 GiB from the cache in pieces of 64 KiB reaches at least half of Linux's speed at `-O2`.

**Must catch** the position that moves although nothing was written; a program with the set-group-ID bit that keeps it after somebody wrote into it.

**State** open

### M7.6 Directories and changing names

**After** M7.4

**Files** `src/files/names.npk`, `src/linux/calls_names.npk`, `tests/linux/names.c`

**Read** `rename(2)`, `unlink(2)`, `link(2)`, `getdents64(2)`

**Do** `getdents64`, `getdents`, `mkdir`, `rmdir`, `unlink`, `link`, `symlink`, `mknod`, `readlink`, `rename` with their `at` forms, `renameat2` with `NOREPLACE`, `EXCHANGE` and `WHITEOUT`, `getcwd`, `chdir`, `fchdir`.

`rename` is the hard one. The order of its locks is at the beginning of this milestone. `SleepLock` gets `lock_take_as(@lock, step)` for it: a lock that was made with several levels in a row is taken at one of them. When both parents are locked, and before anything below them is, two looks upwards decide whether the move is possible. If the source is the target's parent or lies above it, the answer is `EINVAL`. If the target is the source's parent or lies above it, it's `ENOTEMPTY`, also if the source is a file; with `EXCHANGE` `EINVAL`, and with `NOREPLACE` `EEXIST`. An existing target is replaced in one step: whoever looks sees the old one or the new one. Two names of the same file: nothing happens, and that is success.

A directory that is removed while it is somebody's working directory lives on, empty. `getcwd` answers `ENOENT`.

**Done when** the file operations of pjdfstest pass; 8 threads rename directories at random in one tree for 10 seconds, and afterwards each node is reachable exactly once.

**Must catch** `rename("a/b", "a")`, which would lock `a` twice, and so stop every move in the file system; two moves at the same time that hang two directories below each other; a `rmdir` and a `rename` that wait for each other: the test runs both without a pause on the same three directories, and with them moves within one directory.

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

Extended attributes: the 12 old calls and the 4 with `at`. A name has up to 255 bytes, its prefix included, and a value up to 65,536.

| Prefix | Who |
| :--- | :--- |
| `user.` | files and directories only; whoever may read or write the file. If a directory has the sticky bit, only its owner may write them |
| `trusted.` | only `CAP_SYS_ADMIN` |
| `security.` | everybody may read. Writing needs `CAP_SYS_ADMIN`, or `CAP_SETFCAP` for `security.capability`, which `execve` reads |
| `system.` | what the kernel defines: the access lists `system.posix_acl_access` and `_default`, 4 bytes with version 2, then 8 bytes for each entry |

**Done when** pjdfstest passes completely as user 0; `getfacl`, `setfacl`, `getcap`, `setcap` and `tar --acls --xattrs` work; a random test of 10,000 combinations of owner, group, bits and lists agrees with Linux.

**Must catch** the group's rights in effect although an access list's mask takes them away.

**State** open

### M7.9 The files that are there at boot

**After** M7.6

**Files** `src/formats/cpio.npk`, `src/kernel/first_program.npk`, `scripts/make-initramfs.py`, `tests/host/cpio.npk`

**Do** The boot loader's module is an archive in the format `newc`: a header of 110 bytes in hexadecimal digits beginning with `070701` or `070702`, the name, the data, each aligned to 4 bytes, up to the entry `TRAILER!!!`. Several archives can follow each other, with zeros in between. Names with several links share their data. It fills the first tmpfs. An archive that is packed is recognized by its first bytes; the unpackers come with [M10.9](10-storage.md), and until then npkos says so and stops.

Then start `/init`, or what `rdinit=` names, as process 1, with `HOME=/` and `TERM=linux` and the console as descriptors 0, 1 and 2. If there is no program at all, stop with a message that says what was tried.

`make-initramfs.py` builds archives that are the same to the byte each time: sorted, no times.

**Done when** archives from `cpio`, `bsdtar` and our own script give the tree that `cpio -t` lists; an archive cut off anywhere is an error, not a trap; busybox's `sh` is process 1.

**Must catch** a size in the header that is larger than the archive.

**State** open

### M7.10 The file cache, and files in memory

**After** M5.8, M7.5

**Files** `src/files/cache.npk`, `src/kernel/{mappings,faults}.npk`, `tests/linux/mapped.c`

**Read** `mmap(2)`, `msync(2)`

**Do** Each node with contents has a sparse tree of pages. A page is being read, valid, changed, or being written. Whoever needs one that is being read waits for it. A node knows the mappings that show it.

- Shared mappings show the frame itself. It is entered without the right to write. The first write makes the page "changed", and only then is the right added. Before that, the file system is asked for a place, because a hole in a file has none. If the disk or the tmpfs is full, the program gets `SIGBUS`.
- Private mappings show it until the first write, then a copy.
- A fault also enters up to 16 neighbours that are in the cache.
- A shorter file: its pages leave all mappings, and touching them is `SIGBUS`.
- `write` holds a page while it fills it. The program's memory can be a mapping of just this page, and an ordinary copy would then wait for itself. So it copies with `copy_in_now` ([M5.3](05-first-programs.md)).
- `msync`; `MAP_SHARED_VALIDATE`; `remap_file_pages`, which Linux turns into several mappings, too.

Programs are now mapped from the cache instead of copied. So 100 shells share one copy of the code.

Reading ahead: if a file is read in order, get more than was asked, up to 128 KiB.

**Done when** a write through one mapping is seen by `read` at once, and the other way round; a test with `ftruncate` and four threads that touch the end never sees old data; a write through a mapping into a hole of a full tmpfs is `SIGBUS`; a child sees what its parent had changed in a private mapping before the `fork` ([M6.3](06-processes.md)); two copies of a program take the memory of one.

**Must catch** a page that was changed through a mapping and isn't marked; a file that is written from its own mapping, and hangs.

**State** open

### M7.11 Pipes

**After** M3.26, M7.5

**Files** `src/files/pipe.npk`, `tests/linux/pipe.c`, `tests/speed/pipe.c`

**Read** `pipe(7)`, `fifo(7)`

**Do** A ring of up to 16 pages, or as many as `F_SETPIPE_SZ` says, up to 1 MiB for ordinary users and 16,384 pages in all pipes of one user. Up to 4,096 bytes are written whole or not at all; more can mix. Reading with no writer left: 0. Writing with no reader left: `SIGPIPE` and `EPIPE`. `O_DIRECT` keeps the pieces apart. `FIONREAD`.

FIFOs: opening waits for the other side, unless `O_NONBLOCK`; then writing without a reader is `ENXIO`, and `O_RDWR` never waits.

Whole pages can move between pipes and files later ([M7.25](#m725-copying-inside-the-kernel)), so a piece is a frame, an offset and a length.

**Done when** the tests agree with Linux; 8 writers with 4,096 bytes each never mix; 4 GiB go through at no less than half of Linux's speed.

**Must catch** a writer that isn't woken when the last reader leaves.

**State** open

### M7.12 Waiting for many things

**After** M6.8, M7.11

**Files** `src/files/{ready,epoll}.npk`, `src/linux/calls_poll.npk`, `tests/linux/{poll,epoll}.c`

**Read** `poll(2)`, `select(2)`, `epoll(7)`, `epoll_ctl(2)`

**Do** Everything with a descriptor answers two questions: what is ready now, and on which list do I wait for a change. `poll`, `ppoll`, `select` and `pselect6` queue up on all lists first, then look, then sleep.

`epoll` keeps its interest list as a table by (open file, number), and has a list of the ready ones. When something wakes, it moves there, and `epoll_wait` looks again whether it is still true. `EPOLLET`, `ONESHOT`, `EXCLUSIVE`, `RDHUP`, `WAKEUP`; `epoll_pwait`, `epoll_pwait2`. The structure for events is packed, 12 bytes. An `epoll` can be watched by another one, up to 5 deep and never in a circle (`ELOOP`). When a file is closed for good, it leaves all of them: the file's ending does it, so there is no circle of owners.

**Done when** the tests agree, also for the rare cases of edges; 10,000 pipes with 100 active ones cost the same per event as 100 pipes; gVisor's and LTP's tests of `epoll` pass.

**Must catch** an edge that is lost when data arrives between the look and the return.

**State** open

### M7.13 Events, timers, signals and memory as files

**After** M6.15, M7.10, M7.12

**Files** `src/files/{eventfd,timerfd,signalfd,memfd}.npk`, `tests/linux/special_files.c`

**Read** `eventfd(2)`, `timerfd_create(2)`, `signalfd(2)`, `memfd_create(2)`, and the seals in `fcntl(2)`

**Do** `eventfd` with `EFD_SEMAPHORE`, and its largest value. `timerfd` with the five clocks, and `TFD_TIMER_CANCEL_ON_SET`. `signalfd`: 128 bytes for each signal, those of the thread that reads. `memfd_create`: a file of a hidden tmpfs, with the seals `SEAL`, `SHRINK`, `GROW`, `WRITE`, `FUTURE_WRITE`, `EXEC`, and `MFD_NOEXEC_SEAL`. The write seal is refused with `EBUSY` while there is any shared mapping that was made from a descriptor open for writing. This includes one that can only read at the moment, because `mprotect` could change that later (tried).

What `/proc/PID/fd` and `fdinfo` say about each of them.

**Done when** the tests agree with Linux, and Wayland's way of sharing memory (a sealed `memfd` sent to another process) works.

**Must catch** a write through a mapping that was made before the seal, also one that was made only for reading.

**State** open

### M7.14 Terminals

**After** M6.12, M7.12

**Files** `src/files/terminal.npk`, `src/structures/line.npk`, `src/linux/ioctl_terminal.npk`, `tests/host/line.npk`, `tests/linux/terminal.c`

**Read** `termios(3)`, `ioctl_tty(2)`, `vhangup(2)`, POSIX chapter 11, "General Terminal Interface"

**Do** Between the device and the program sits the line: a pure structure that takes bytes and settings, and returns what to echo, what a reader gets, and which signals to send. In canonical mode a line of up to 4,096 bytes with erase, kill, word erase, reprint, literal next, `EOF`, `EOL`, and `IUTF8`, which erases whole characters. In raw mode `VMIN` and `VTIME` with their four cases. Output with `ONLCR` and tabs. Flow control with `^S` and `^Q`.

The terminal belongs to a session. Reading from the background sends `SIGTTIN`, writing `SIGTTOU` if `TOSTOP`. `^C`, `^\` and `^Z` go to the group in front. When the line is cut, the leader ends, or `vhangup` is called, which `getty` does: `SIGHUP`, then `EIO`. About 45 `ioctl`s, among them `TCGETS2`, `TIOCSCTTY`, `TIOCGPGRP`, `TIOCSWINSZ` with `SIGWINCH`. `TIOCSTI` is refused with `EIO`, as Linux does by default now.

The serial port becomes `ttyS0`, the console `/dev/console`, and `/dev/tty` is the one of the session.

**Done when** the pure part agrees with a Linux terminal for 100,000 random inputs and settings; job control in `bash` works on the serial port: `^Z`, `bg`, `fg`.

**Must catch** a group in the background that can read.

**State** open

### M7.15 Pseudoterminals

**After** M7.14

**Files** `src/files/{pseudoterminal,devpts}.npk`, `tests/linux/pty.c`

**Read** `pty(7)`, `pts(4)`, `ioctl_tty(2)`

**Do** Opening `ptmx` makes a pair. The slave appears in the file system `devpts` with a number, owner and rights from the mount options. These are `mode=600,ptmxmode=000` if nobody says otherwise. Distributions add `gid=5`, older ones with `mode=620`, and containers `ptmxmode=666`. `TIOCSPTLCK`, `TIOCGPTN`, `TIOCGPTPEER`, packet mode (`TIOCPKT`), `EXTPROC`. Every mount of `devpts` is an instance of its own, which containers need. `/dev/pts/ptmx` belongs to its instance. `/dev/ptmx`, the device 5:2, takes the instance that is mounted at `pts` in the same directory.

Closing the master hangs up the slave. The master reads `EIO` when no slave is open any more, but gets what was written before.

**Done when** `script`, `tmux` and `expect` work; two instances at once keep their slaves apart, whichever of the two ways `ptmx` is opened; the numbers come back.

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

**After** M6.19, M7.16

**Files** `src/files/proc/*.npk`, `src/linux/proc_process.npk`, `tests/linux/proc_process.c`

**Read** `proc(5)` and its pages

**Do** Each file has a function that writes its text into a sink when it is read. Long ones, such as `maps`, are written in pieces that begin at an address, so that nobody needs a buffer for all of it, and no lock is held between two reads.

For a process and for each thread in `task/`: `status`, `stat` (52 fields), `statm`, `cmdline`, `environ`, `comm`, `maps`, `smaps`, `smaps_rollup`, `mem`, `pagemap`, `clear_refs`, `auxv`, `exe`, `cwd`, `root`, `fd/`, `fdinfo/`, `ns/`, `mounts`, `mountinfo`, `mountstats`, `limits`, `io`, `sched`, `schedstat`, `wchan`, `syscall`, `stack`, `oom_score`, `oom_score_adj`, `cgroup`, `uid_map`, `gid_map`, `projid_map`, `setgroups`, `loginuid`, `sessionid`, `timers`, `timerslack_ns`, `personality`, `coredump_filter`, `attr/`; `patch_state` is left out. `children` is only in `task/`. `self` and `thread-self`.

Who may read what: the rules of `ptrace`, `hidepid` and `subset`. `pagemap` shows the numbers of frames (bits 0 to 54) only if it was opened with `CAP_SYS_ADMIN`, and 0 to everybody else.

**Done when** a comparison of all files with Linux finds the same fields with the same types and units; busybox's `ps`, `top`, `pgrep`, `lsof` and `pmap` work. (The ones of procps, and `gdb`, follow in [M8.5](08-linux-userland.md).)

**Must catch** a process that ends while its files are read; a number of a frame that an ordinary user sees.

**State** open

### M7.18 `/proc` for the system, and its settings

**After** M7.17

**Files** `src/linux/{proc_system,settings}.npk`, `tests/linux/proc_system.c`

**Read** `proc(5)`, `proc_sys(5)`; the descriptions of `sysctl` in Linux's administration guide

**Do** `meminfo`, `cpuinfo`, `stat`, `uptime`, `loadavg`, `version`, `filesystems`, `devices`, `misc`, `partitions`, `diskstats`, `interrupts`, `irq/` with `smp_affinity`, `iomem` and `ioports` (numbers only for `CAP_SYS_ADMIN`), `softirqs`, `vmstat`, `zoneinfo`, `buddyinfo`, `slabinfo`, `swaps`, `modules` (empty), `cmdline`, `consoles`, `crypto`, `locks`, `kmsg`, `keys`, `key-users`, `sysrq-trigger`, `sysvipc/`, `pressure/`, `net/` (from M11), `bus/`.

`/proc/sys` is one table: path, kind of value, smallest and largest, who may write, and where the value lives. Begin with the 150 that `systemd`, `bash`, Chrome, databases and `sysctl -p` of Debian touch. The programs of the [survey](../../research/2026-12-31-what-linux-programs-ask-for.md) are the first list. A setting that npkos can't follow isn't there, rather than there without effect.

**Done when** `free`, `vmstat`, `uptime`, `lscpu` and `sysctl -a` work and agree with what the kernel knows; Debian's `sysctl --system` reports only what is on a list with reasons.

**Must catch** a setting written with a number that is too large.

**State** open

### M7.19 `/sys`

**After** M7.16

**Files** `src/files/sys/*.npk`, `src/kernel/things.npk`, `tests/linux/sys.c`

**Read** `sysfs(5)`; Linux's ABI documents for `/sys`, [stable](https://www.kernel.org/doc/Documentation/ABI/stable/) and [testing](https://www.kernel.org/doc/Documentation/ABI/testing/)

**Do** A tree of things: each has a name, a parent, attributes of up to 4,096 bytes, links to others, and a kind. What a driver or a part of the kernel registers appears, and disappears with its owner. The folders `devices`, `class`, `bus`, `block`, `dev`, `kernel`, `fs`, `module`, `firmware` and `power` are views of the same tree. An attribute can wake those who `poll` it.

First contents: processors with their order and caches, nodes of memory, the clock in use (`clocksource0`), `class/tty`, `class/mem`, `class/misc`, `kernel/mm/transparent_hugepage`, `kernel/uevent_seqnum`, `kernel/random`, `fs/cgroup` as a place to mount, `module/` with parameters that programs look for.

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

**After** M4.9, M7.8

**Files** `src/files/mounts.npk`, `src/linux/calls_mount.npk`, `tests/linux/mount.c`

**Read** `mount(2)`, `umount2(2)`, `mount_namespaces(7)`, `pivot_root(2)`, `chroot(2)`

**Do** The tree of mounts of a namespace is one published value. Walking reads it without a lock; a change makes a new one. Each mount has a number, a parent, the place it lies on, the file system and which directory of it is the root, flags of its own (`nosuid`, `nodev`, `noexec`, read-only, `noatime`, …), and its group for propagation.

New mounts, `BIND` and `REC`, `MOVE`, `REMOUNT` with its two meanings, and shared, private, slave and unbindable. How a mount spreads to its peers and slaves is the hardest part: write it as a pure function over the tree, with the tables of `mount_namespaces(7)` as host tests.

`umount2` with `DETACH`, `EXPIRE`, `NOFOLLOW`, and `EBUSY` while something is open. `pivot_root` with all its conditions. `chroot`. `/proc/mounts` and `mountinfo` tell the truth, and wake those who `poll` them.

Somebody can remove a name on which something is mounted. In the caller's own namespace that is `EBUSY`. In another one ([M14.1](14-containers.md)) it must not be, or any user with a namespace of their own could keep others from replacing their files. So `rmdir`, `unlink` and `rename` succeed, let go of the directories, then take the lock for mounts, and detach what lies there as `MNT_DETACH` does. The other way round, `mount` looks under the directory's lock whether the place was removed in the meantime (`ENOENT`).

**Done when** the tests agree with Linux, including `mountinfo` after 100 random operations; LTP's `fs_bind` passes.

**Must catch** a mount that is removed from one peer and stays on the others; one on a directory that was removed in the same moment.

**State** open

### M7.23 The new calls for mounts

**After** M7.22

**Files** `src/linux/calls_mount_new.npk`, `tests/linux/mount_new.c`

**Read** `fsopen(2)`, `move_mount(2)`, `open_tree(2)`, `mount_setattr(2)`, `statmount(2)`, `listmount(2)`

**Do** `fsopen`, `fsconfig`, `fsmount`, `fspick`, with the messages that can be read from the descriptor; `open_tree`, `open_tree_attr`, `move_mount`, `mount_setattr` with `AT_RECURSIVE`; `statmount`, `listmount`. `util-linux`, `systemd` and `runc` try these first.

A mount that isn't attached anywhere belongs to its descriptor, and goes away with it.

Mounts that translate users (`MOUNT_ATTR_IDMAP`) come with [M14.16](14-containers.md).

**Done when** `mount` and `findmnt` of util-linux use only these calls, and the tests agree with Linux.

**Must catch** `mount_setattr` on a tree in which one mount can't be changed: then none may be.

**State** open

### M7.24 The kernel's small file systems

**After** M7.19, M7.22

**Files** `src/files/{debugfs,tracefs,configfs,securityfs}.npk`, `tests/linux/small_files.c`

**Read** Linux's descriptions of [debugfs](https://docs.kernel.org/filesystems/debugfs.html) and [configfs](https://docs.kernel.org/filesystems/configfs.html)

**Do** Some parts of Linux have a file system of their own that shows only them. systemd mounts each one whose folder is there. They are trees like `/sys`, made by the parts of the kernel that have something to show, so they share its code.

| File system | Folder | Contents |
| :--- | :--- | :--- |
| `debugfs` | `/sys/kernel/debug` | only for user 0: npkos's own numbers about locks, timers, queues and memory. Drivers add theirs later |
| `tracefs` | `/sys/kernel/tracing` | the frame of it, until [M16.3](16-performance.md) |
| `configfs` | `/sys/kernel/config` | `mkdir` makes an object of the kernel. No part uses it yet |
| `securityfs` | `/sys/kernel/security` | `lsm`, the list of what is checked: `capability,landlock,yama` as soon as they exist |

Others come with the cards that need them: `fusectl` ([M10.11](10-storage.md)), `bpf` ([M14.17](14-containers.md)), `efivarfs` ([M18.1](18-real-machines.md)), `pstore` ([M18.9](18-real-machines.md)).

One rule holds for all of them: the folder exists only if the file system does, and `/proc/filesystems` names only those that exist. Then nobody tries to mount what isn't there.

**Done when** `mount -t` works for the four, the rights and the lists agree with Linux's, and debugfs shows the count of each kind of frame.

**Must catch** an ordinary user who can list `/sys/kernel/debug`.

**State** open

### M7.25 Copying inside the kernel

**After** M7.10, M7.11

**Files** `src/files/transfer.npk`, `src/linux/calls_copy.npk`, `tests/linux/copy.c`

**Read** `splice(2)`, `tee(2)`, `vmsplice(2)`, `sendfile(2)`, `copy_file_range(2)`, `fallocate(2)`

**Do** `sendfile`, `splice`, `tee`, `vmsplice` (which copies, because a program's pages don't belong into a pipe), `copy_file_range`. Pages of the cache move into a pipe without a copy, but nobody may write to them there.

`fallocate` with `KEEP_SIZE`, `PUNCH_HOLE`, `ZERO_RANGE`, `COLLAPSE_RANGE`, `INSERT_RANGE`, `UNSHARE_RANGE`; `fadvise64`, `readahead`, `cachestat`.

**Done when** the tests agree; `cp`, `cat` and `nginx` use them; the source changed after a `splice` shows what Linux shows.

**Must catch** a write into a pipe that changes the file: this was a famous hole in Linux in 2022.

**State** open

### M7.26 Sockets, and those within the machine

**After** M7.12

**Files** `src/net/{socket,unix}.npk`, `src/linux/{calls_socket,socket_options}.npk`, `tests/linux/unix.c`

**Read** `socket(7)`, `unix(7)`, `recv(2)`, `send(2)`, `cmsg(3)`

**Do** A `Socket` has a protocol, a trait with `bind`, `connect`, `listen`, `accept`, `send`, `receive`, `shutdown`, names, options and readiness. `accept4`, and `SOCK_NONBLOCK` and `SOCK_CLOEXEC` wherever a socket is made. The common part handles message headers, flags (`PEEK`, `TRUNC`, `WAITALL`, `DONTWAIT`, `NOSIGNAL`, `CMSG_CLOEXEC`), buffers and their limits, timeouts, and the 40 options of `SOL_SOCKET`. `sendmmsg` and `recvmmsg`.

`AF_UNIX`: streams, datagrams and sequenced packets. Addresses are a path of up to 108 bytes, an abstract name that starts with zero, or none; `bind` with only the family picks a name. The number of waiting connections. `SO_PEERCRED` and `SO_PEERPIDFD` say who connected. What is read after the other side has closed or reset.

**Done when** the tests agree with Linux; X11's and D-Bus's ways of connecting work; a stream moves 4 GiB at no less than half of Linux's speed.

**Must catch** a `connect` that hangs because the listener was closed at that moment.

**State** open

### M7.27 Descriptors that travel

**After** M7.26

**Files** `src/net/{unix,in_flight}.npk`, `tests/linux/pass.c`, `tests/host/in_flight.npk`

**Read** `unix(7)`, "Ancillary messages"

**Do** `SCM_RIGHTS` carries up to 253 open files, `SCM_CREDENTIALS` the sender, checked, `SCM_PIDFD` a descriptor for it. What doesn't fit is closed, and `MSG_CTRUNC` says so. Descriptors on their way count against the sender's limit (`ETOOMANYREFS`).

A socket can carry itself, or two can carry each other. Then their owners form a circle, and nobody can reach them any more. Files that `io_uring` keeps can be part of such a circle, too, and join this search with [M16.9](16-performance.md).

The end of the last owner can't start the search, because in a circle it never comes. So three things start it, as long as any descriptor is on its way: a Unix socket ends, a message with descriptors is thrown away, or somebody closes a descriptor for a socket that is on its way. The first two are needed because the last one to hold a circle can be the queue of an ordinary socket. The search looks at the graph of sockets and messages. A group whose owners are all inside itself is taken apart. It is a pure function over numbers.

One lock is held from the beginning of the search until the group is apart. Sending and receiving descriptors takes it as well. Otherwise somebody could receive a socket out of a group that was just found to be lost.

**Done when** the host test agrees with a simple search from outside for 100,000 random graphs; a program that builds circles for 10 seconds, while others receive from them, leaves nothing behind.

**Must catch** a socket that is taken apart while somebody still holds a descriptor for it; a circle that is left over when the ordinary socket ends whose queue held it.

**State** open

### M7.28 Shared memory, semaphores and message queues

**After** M7.10, M7.12

**Files** `src/linux/ipc/*.npk`, `tests/linux/ipc.c`

**Read** `sysvipc(7)`, `shmget(2)`, `semop(2)`, `msgop(2)`, `mq_overview(7)`

**Do** The 12 calls of System V, with keys, rights, `IPC_STAT` and the others, and their limits. `semtimedop` changes several semaphores at once or none; `SEM_UNDO` takes back what a process did when it ends. Shared memory is a tmpfs file that is mapped. PostgreSQL and X11 need these.

POSIX's queues: `mq_open` and its five relatives, the file system `mqueue`, `poll`, notification by signal and by the `SIGEV_THREAD` socket.

Everything belongs to an IPC namespace value from the start.

**Done when** the tests agree with Linux; `ipcs`, `ipcrm` and PostgreSQL's tests work.

**Must catch** `semop` with two operations of which the second can't happen: the first must not have happened.

**State** open

### M7.29 Handles and rarely used calls

**After** M7.8

**Files** `src/files/handles.npk`, `src/linux/{calls_files,ioctl_files}.npk`, `tests/linux/handles.c`

**Read** `open_by_handle_at(2)`, `ioctl_fs(2)`, `file_getattr(2)`, `acct(2)`, `acct(5)`

**Do** `name_to_handle_at`, `open_by_handle_at`: a file system turns a node into up to 128 bytes and back. systemd uses the handles of cgroups. The `ioctl`s that file systems share: `FS_IOC_GETFLAGS` and `SETFLAGS`, `FS_IOC_FSGETXATTR` and `FSSETXATTR`, `FIGETBSZ`, `FIFREEZE`, `FITHAW`, `FITRIM`; `file_getattr` and `file_setattr`; `sysfs`. `acct`, which writes a record of 64 bytes for each process that ends.

`FICLONE` answers `EOPNOTSUPP`, and `cp` then copies.

**Done when** the tests agree; `lsattr` works; a handle of a deleted file answers `ESTALE`.

**Must catch** a handle that is made up: 100,000 random ones open nothing that they shouldn't.

**State** open

### M7.30 All files at once

**After** M7.9, M7.13, M7.18, M7.20, M7.21, M7.23, M7.24, M7.25, M7.27, M7.28, M7.29

**Files** `tests/suites/`, `tests/linux/file_torture.c`

**Do** Run `fsstress` and `fsx` from LTP on tmpfs, pjdfstest, the file tests of gVisor and LTP. Write our own torture: threads that open, map, truncate, rename, lock, watch and mount in the same small tree, and check a model.

Put every failure on the list of the suite with a card, or fix it.

**Done when** the milestone's goal is reached, and an hour of torture with 4 processors at both levels ends without a finding.

**Must catch** the planted faults of this milestone.

**State** open
