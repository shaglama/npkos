# M10: Disks and file systems

Files that are still there tomorrow. Correct after a power failure, which is the hardest promise that a kernel makes.

**Ends with**: npkos boots Debian from an ext4 partition, installs packages there, is switched off at random moments a thousand times, and `e2fsck` never finds a mistake.

**Read first**: [Files](../architecture.md#files), decision [D14](../decisions.md#d14-ext4-is-the-first-real-file-system), and the description of [ext4's layout](https://docs.kernel.org/filesystems/ext4/index.html). Its text is documentation and says what is on the disk. Don't read ext4's code ([D03](../decisions.md#d03-nothing-comes-from-linuxs-source)).

Reading anything from a disk is parsing input from outside: it happens in `src/formats/`, with host tests and a fuzzer.

### M10.1 Writing back

**After** M7.10, M9.7

**Files** `src/files/{write_back,cache}.npk`, `tests/kernel/write_back_test.npk`

**Do** `write` changes pages in the cache and returns. A thread for each disk writes them: every 5 seconds those that have been changed for 30, and all as soon as 10% of memory is changed. From 20% on, whoever writes has to wait until there is less. These are settings in `/proc/sys/vm`. Each disk has a share of these 20%, by how much it wrote in the last seconds. So a slow USB stick, or a process that serves a file system and hangs, doesn't stop those who write to another disk.

Nobody may change a page on its way to the disk. So first lock it, then take the right to write away from all shared mappings of it, then flush that on all processors ([M4.5](04-all-processors.md)), and only then give it to the driver. The next write through a mapping faults, waits until the page is on the disk, and marks it as changed again.

`fsync`: write what belongs to the file, wait, then flush the disk. `fdatasync` leaves out times. **Errors**: a page that can't be written is lost, and each open file of this node must hear of it once with its next `fsync`, also if it was opened later but before anybody was told. Databases depend on that.

**Done when** a disk that fails at the n-th write makes exactly the right `fsync` calls fail; a writer that is ten times faster than the disk doesn't take all memory; a disk that takes a second for each request doesn't slow down another one; 4 threads that write through mappings while the page is written back lose no write.

**Must catch** an error that is reported to one of two descriptors only; a flush that is left out before the page goes to the disk.

**State** open

### M10.2 When memory gets scarce

**After** M2.12, M6.14, M10.1

**Files** `src/kernel/{reclaim,out_of_memory}.npk`, `src/structures/recency.npk`, `tests/host/recency.npk`

**Do** Free frames have three marks: below the first a thread starts to free, below the second everybody who needs memory helps before they get it, at the third only the reserve may be touched.

What can go: pages of files that aren't changed, names, nodes without users, stocks. Pages are in generations, oldest first. The bit "accessed" in the page tables moves one up when it was used. A page seen once by a long read must not push out what is used all the time. That's a pure structure, tested with recorded sequences. If only changed pages are left, start to write them back, and wait for that before anybody is killed. A balloon ([M9.15](09-devices.md)) gives its pages back, too.

Whoever works for a disk must not wait for that disk to get memory. This concerns the threads that write back, the drivers, and processes that serve a disk or a file system: they set `PR_SET_IO_FLUSHER`, and opening `/dev/fuse` or `/dev/nbd0` sets it as well. They never write back themselves and never wait for it. They may take frames down to the reserve, and are killed last.

If nothing is left, choose a process: the one that uses most, corrected by `oom_score_adj`; never process 1 or one with -1,000. Give it `SIGKILL` and take its pages at once, without waiting until it has run to its end. Only private pages that nobody shares and no device uses can be taken that way, and only after a flush on all processors. The lock of its mappings is tried, not waited for, because the victim may hold it and wait for memory itself. Then the next one is chosen. The log says who, how large, and who asked.

The kernel never needs more than one frame in a row where memory is short ([M2.7](02-memory.md) maps single frames), so nothing has to be moved together.

**Done when** 8 processes that each want half of memory end with some killed and the kernel alive, 1,000 times; compiling with a quarter of the memory that Linux would like still ends; a process that serves a file system through FUSE and needs memory itself doesn't hang the machine while others write there (tested when [M10.11](#m1011-file-systems-in-processes) exists); the reserve was never used up.

**Must catch** a process that holds a lock another one needs to be killed: nothing may wait for the victim while it holds what the victim needs.

**State** open

### M10.3 ext4: reading

**After** M7.8, M9.8

**Files** `src/formats/ext4/*.npk`, `src/files/ext4/{read,directory}.npk`, `tests/host/ext4.npk`, `tests/data/ext4/`

**Do** The superblock at byte 1,024 has three sets of features: `compat` at +`0x5c`, `incompat` at +`0x60`, `ro_compat` at +`0x64`. An unknown one in `incompat`: don't mount. In `ro_compat`: only to read. Say which one it was.

Groups with 32 or 64 bytes each, `flex_bg`, `meta_bg`; nodes of 128 bytes, or any power of two up to the size of a block, with nanoseconds from 256 on; contents by extents (mark `0xf30a`, depth up to 5) or by the old blocks through three levels, so ext2 and ext3 work, too; data inside of the node; directories as lists and with the hash index (half MD4 and TEA, each signed and unsigned); attributes in the node and in blocks; short links in the node; device nodes. All checksums (CRC-32C with the seed) are checked.

Sizes, pointers and depths come from the disk: nothing is followed outside of the file system, and no loop runs without a limit.

Case-folding, encryption and verity are refused.

**Done when** images made by `mke2fs` with 20 combinations of options give the same tree and hashes as `debugfs`; each of 100,000 images with random changes ends in an error or an answer, never in a trap, in the host test.

**Must catch** a directory index that points back to its root.

**State** open

### M10.4 From the command line to the root

**After** M1.12, M7.22, M10.3

**Files** `src/kernel/{first_program,command_line}.npk`, `tests/boot/cases.toml`

**Read** `bootparam(7)`; Linux's list of [parameters](https://docs.kernel.org/admin-guide/kernel-parameters.html)

**Do** If there is an archive in memory with `/init`, or with the program that `rdinit=` names, that one starts, and it finds the root itself. If not, the kernel does:

- `root=` is a name (`/dev/vda1`), two numbers (`254:1`), `PARTUUID=` or `PARTLABEL=`. On an MBR disk the first is the disk's signature, `-` and two digits for the partition. Capital letters make no difference in a `PARTUUID`. `UUID=` and `LABEL=` belong to file systems, not to partitions. Linux leaves them to the program in the archive, and so does npkos: say that in the message.
- `rootfstype=` is a list of names. Without it, try each file system whose mark is on the disk.
- `rootflags=` goes to the file system. `ro` is the default, and `rw` changes that.
- `rootdelay=N` waits N seconds. `rootwait` waits until the device is there, for USB sticks for example.
- Then `/dev` of the new root gets the `devtmpfs`, and `init=`, `/sbin/init`, `/etc/init`, `/bin/init` or `/bin/sh` starts, the first one that is there.

If there is no root, stop with a message that lists all disks and partitions with their sizes and names for `root=`. This list is what people need at that moment.

**Done when** Debian on a virtual disk starts without an archive with each of the ways to name the root, and with one when the archive has no `/init`; each wrong name ends in the message with the list; a disk that appears 5 seconds late is found with `rootwait`.

**Must catch** a `rootwait` that ends too early because another disk appeared.

**State** open

### M10.5 ext4: writing

**After** M10.1, M10.3

**Files** `src/files/ext4/{write,allocate,names}.npk`

**Do** First only for file systems without a journal (`mke2fs -O ^has_journal`); one with a journal stays read-only until M10.6.

- Choose blocks: near the ones before, and near the directory's group; ask for many at once. Pages get their place only when they are written (delayed), so files lie in one piece. Free space per group is kept as a tree in memory, made from the bitmaps.
- Extents: enter, split, join, remove; `unwritten` ones for `fallocate`.
- Directories: enter names, split blocks, and build the index at the second block. Remove.
- Nodes: choose, clear, and the list of those that are deleted but open.
- Attributes, access lists, links, holes, truncation.

Space that was promised by delayed writing must be counted, so that `ENOSPC` comes at `write`, not later. The same goes for a write through a mapping: there it is `SIGBUS` ([M7.10](07-files.md)).

**Done when** pjdfstest, `fsx` and `fsstress` pass, and after each run `e2fsck -fn` says "clean", and Linux reads the same tree.

**Must catch** a block that is given out twice.

**State** open

### M10.6 ext4: the journal

**After** M10.5

**Files** `src/formats/ext4/journal.npk`, `src/files/ext4/journal.npk`, `tests/host/journal.npk`

**Read** the [journal's layout](https://docs.kernel.org/filesystems/ext4/journal.html)

**Do** Blocks of the file system's own data are first written into the journal and only later to their places. After a crash everything up to the last whole commit is repeated. All of it depends on the order in which things reach the disk:

1. The new data of files, to their places (`data=ordered`).
2. Into the journal: the list of blocks, the blocks, the list of revoked ones.
3. A flush. Now all of that is safe.
4. The commit block, written through the disk's cache, or followed by a second flush. Only now does `fsync` return.
5. Later the blocks to their places, one more flush, and only then the beginning of the journal moves on.

- Repeat: three passes (find the end, collect revoked blocks, write), checksums of version 3. The numbers in it are big-endian.
- Write: an operation opens a handle with the largest number of blocks it can need. All handles of about 5 seconds form one transaction. While it is committed the next one is running, so a block that both change needs two copies.
- Locks of directories, files and pages are taken before a handle is opened, never while one is open. The commit waits for all open handles, so the other order would be a circle.
- A block that begins by chance with `0xc03b3998`, the journal's own mark, gets zeros there and a flag in the list. Somebody could do that on purpose, with a file's name.
- Each block of the file system's own data that is freed is revoked. If it were used again for the data of a file, the repeat would bring the old copy back.
- Space in the journal is given back when blocks have reached their places.
- An error while writing it: no more writes, `errors=remount-ro`.

`fsync` starts a commit and waits for it. Many callers share one.

**Done when** journals left behind by Linux after a crash are repeated with the same result as `e2fsck -E journal_only`; ours are accepted by Linux.

**Must catch** a missing revoke record: a file gets back the contents of an old directory; a block with the journal's mark that is written as it is.

**State** open

### M10.7 Pulling the plug

**After** M10.6

**Files** `tests/crash/*.py`, `src/files/block/recorder.npk`, `.github/workflows/nightly.yml`

**Read** Pillai and others, "All File Systems Are Not Created Equal", OSDI 2014

**Do** A disk in between records each write, its order and the flushes. Then a script makes the disks that a power failure could have left: every state between two flushes, with any subset of the writes since the last one, also with torn blocks of 512 bytes. For each: `e2fsck -fn` after the repeat, and a comparison with what the program was promised: whatever `fsync` returned for is there, a `rename` shows the old or the new file, never half of it.

Loads: creating and `fsync`, `rename` over a file, appending, truncating, directories; SQLite and `dpkg` as real ones.

**Done when** 100,000 states of 20 loads pass, and the same tool finds the known faults that we plant.

**Must catch** a flush that is left out before the commit block.

**State** open

### M10.8 FAT and exFAT

**After** M7.22, M9.8, M10.1

**Files** `src/formats/fat.npk`, `src/files/fat/*.npk`, `tests/host/fat.npk`

**Read** Microsoft's "FAT32 File System Specification", 2000, and its published [exFAT specification](https://learn.microsoft.com/en-us/windows/win32/fileio/exfat-specification)

**Do** For the EFI partition, USB sticks and cards. FAT12, 16 and 32, with long names, and the options that Debian uses: `umask`, `uid`, `utf8`, `shortname`, `codepage` 437 and `iocharset`. Chains can be circles. exFAT with its bitmap, its table of capital letters and its checksums.

There is no journal: write in an order that at worst loses space.

**Done when** `fsck.vfat -n` and `fsck.exfat -n` are content after `fsstress`; systemd-boot can be installed on it; the fuzzer finds nothing in an hour.

**Must catch** two names that differ only in capital letters.

**State** open

### M10.9 Packed file systems

**After** M7.9, M10.3

**Files** `src/formats/{squashfs,erofs,iso9660}.npk`, `src/formats/unpack/lzma.npk`, `src/files/packed.npk`, `scripts/toolchain.sh`, `.github/ci/pins.env`

**Read** [squashfs's layout](https://dr-emann.github.io/squashfs/), the [EROFS documentation](https://erofs.docs.kernel.org/), ECMA-119, RFC 1951, RFC 8878

**Do** Read-only: squashfs 4.0, which live systems, snaps and AppImages use; EROFS, for Android and containers; ISO 9660 with Rock Ridge and Joliet. And the unpackers, each a pure function from slice to slice with a limit, which cannot write more than it was allowed. DEFLATE, LZ4 and Zstandard come from npkcompress ([D28](../decisions.md#d28-pure-parts-come-from-nitpicks-other-projects-where-they-exist)); only LZMA2 for `xz` has to be written.

With them [M7.9](07-files.md) takes packed archives, too.

**Done when** images made by `mksquashfs`, `mkfs.erofs` and `xorriso` read the same as on Linux with each method of packing; the unpackers pass the test data of their formats and an hour of fuzzing each.

**Must catch** data that unpacks to more than the block's size.

**State** open

### M10.10 Overlays

**After** M7.23

**Files** `src/files/overlay.npk`, `tests/linux/overlay.c`

**Read** the [overlay documentation](https://docs.kernel.org/filesystems/overlayfs.html)

**Do** Containers and live systems put a writable directory above read-only ones. Find a name in the layers from the top; merge lists of directories; copy a file up before the first write, in a work directory, then `rename`; whiteouts as character devices 0:0, opaque directories by attribute, `redirect_dir`, `index`, `metacopy` off at first, `volatile`, `userxattr`; many layers through `lowerdir+`.

Number and device of a file must not change when it is copied up, as far as Linux keeps that promise.

**Done when** the overlay tests of `unionmount-testsuite` pass as on Linux; Debian runs with its root on squashfs plus tmpfs.

**Must catch** a copy up that is seen half done.

**State** open

### M10.11 File systems in processes

**After** M7.24, M10.1

**Files** `src/files/fuse/*.npk`, `src/formats/fuse.npk`, `src/drivers/virtio/fs.npk`, `tests/linux/fuse.c`

**Read** `fuse(4)`, `mount.fuse3(8)`, `linux/fuse.h`

**Do** `/dev/fuse`: requests to a process and answers, version 7.31 or newer, chosen in the first message. About 45 operations; caches with their time limits, `writeback_cache`, notifications, `poll`, locks, `interrupt`; the options `allow_other`, `default_permissions`, `fd`, `rootmode`. The process may be slow, hang, lie or die, and ordinary users can be on the other side. So:

- A signal sends `INTERRUPT` to the process, and `SIGKILL` ends the wait in any case. The answer that comes later is thrown away. `FORGET` and `RELEASE`, which give something back, are always sent.
- While a request runs, the common code holds locks of directories and files. Whoever waits for one of these can be killed as well: `lock_take_killable`. Otherwise one hanging process would leave others behind that nobody can end.
- `fusectl`, a file system of its own at `/sys/fs/fuse/connections`, has a folder for each connection with `abort` and `waiting`.
- Answers are parsed as input from outside.

A page that a FUSE process should write must not wait for that process when it needs memory itself.

`fuseblk` is the same for a file system on a disk: the source is a block device, and `blksize` is one more option. `umount` waits until the process has written everything and has answered `DESTROY`, a message that plain `fuse` doesn't send. `ntfs-3g` looks for this name in `/proc/filesystems`.

CUSE: character devices in processes. And `virtiofs`: the same messages through virtio.

**Done when** `sshfs`, `ntfs-3g`, `AppImage`, `rclone` and `gocryptfs` work; pjdfstest on `passthrough_hp` agrees with Linux; a process that is killed in the middle leaves no thread hanging; while one hangs, everybody who waits for its directories can be killed.

**Must catch** an answer with a longer name than a name can be.

**State** open

### M10.12 Around the cache, and without waiting

**After** M7.13, M10.5

**Files** `src/files/direct.npk`, `src/linux/calls_aio.npk`, `tests/linux/aio.c`

**Read** `open(2)`, "O_DIRECT"; `io_submit(2)`

**Do** `O_DIRECT`: the program's own pages go to the disk, aligned to what `statx` says, and are pinned for that time ([M9.3](09-devices.md)). What is in the cache for this range is written first and thrown away after. Databases and QEMU use it.

The old asynchronous calls: `io_setup`, `io_submit`, `io_getevents`, `io_pgetevents`, `io_cancel`, `io_destroy`, with the ring that programs read directly, and `eventfd`. For reading and writing with `O_DIRECT`, `fsync`, and `poll`.

**Done when** `fio` with `libaio` and `direct=1` verifies its data; `fork` during a transfer does no harm, also if the parent writes to the same page afterwards; QEMU with `aio=native` boots a guest.

**Must catch** a page that is given back while the disk still writes to it, because the program has unmapped it.

**State** open

### M10.13 From a frame to its page tables

**After** M10.2

**Files** `src/kernel/showing.npk`, `src/nucleus/{frames,space}.npk`, `tests/kernel/showing_test.npk`, `research/`

**Read** decision [D17](../decisions.md#d17-frames-of-programs-are-counted-without-shadow-objects)

**Do** A page table leads to its frames. The other way isn't there yet: given a frame, who shows it, and at which address? For files it is known, because a node knows its mappings. For the memory of programs it isn't. Swapping ([next card](#m1014-swapping)), large pages ([M16.5](16-performance.md)) and broken memory ([M18.9](18-real-machines.md)) need it.

`showing(frame, visit)` calls `visit` for each space and address that shows the frame, with the entry looked at under its lock. Candidates for finding them:

- A list of address spaces for each group of frames that belong together after a `fork`, with the number of the group and the address in the frame's record.
- A search through the family of the process, with no memory spent, but slower.

A page has the same address in all of them, unless somebody used `mremap`. Decide with a measurement: memory for each frame, the time of `fork`, `execve` and exit, and the time of a search with 1, 10 and 1,000 processes. Write a new decision.

**Done when** after 100,000 random steps of `fork`, `mremap`, `munmap`, writing and ending, the function finds exactly the places that a search through all page tables finds; `fork` and exit became at most 10% slower.

**Must catch** a page that `mremap` has moved in one of two processes.

**State** open

### M10.14 Swapping

**After** M9.8, M10.13

**Files** `src/kernel/{swap,reclaim}.npk`, `src/nucleus/space.npk`, `tests/linux/swap.c`

**Do** `swapon`, `swapoff` with priorities and `SWAP_FLAG_DISCARD`; areas with Linux's header (`SWAPSPACE2` at the end of the first page) on partitions and files. A page of a program that hasn't been used for long is written there, and its entry in the page table says where. A processor may guess with the address in such an entry although it isn't present (the flaw L1TF). So the place is written with its bits inverted, and never looks like the address of real memory ([M17.4](17-security.md)). Pages of tmpfs and shared memory are swapped, too.

A page on its way out or in is in a table by its place in the swap area. So two processes that share it after a `fork` find the same frame, and one that is needed again before it was written is still there. Locked pages (`mlock`) and pinned ones ([M9.3](09-devices.md)) never go.

Neighbours are read together. `swappiness`.

**Done when** a program that sorts twice as much as fits ends with the right result; `swapoff` brings everything back; numbers in `/proc` are right.

**Must catch** a page that is swapped out while a disk reads into it; two processes that fault on the same swapped page at once, and get two frames.

**State** open

### M10.15 Memory that is packed

**After** M10.9, M10.14

**Files** `src/files/block/zram.npk`, `tests/linux/zram.sh`

**Read** the [description of zram](https://docs.kernel.org/admin-guide/blockdev/zram.html)

**Do** `/dev/zram0` is a disk whose blocks lie packed in memory. Swapping to it gives a machine with little memory about twice as much, and Fedora does so by default. The settings are in `/sys/block/zram0/`: `disksize`, `comp_algorithm` (LZ4 and Zstandard, from [M10.9](#m109-packed-file-systems)), `mem_limit`, `mm_stat`, `reset`; `/sys/class/zram-control/` adds and removes such disks.

A page of the same byte all over takes no memory. One that doesn't get smaller is kept as it is. The packed pieces go into the heap; measure how much its sizes waste, and use steps of 64 bytes in frames of its own if that is more than 15%.

Packing happens when memory is short, so it must not ask for any: each processor has its working memory from the beginning.

**Done when** the program that sorts twice as much as fits ends with swap on `zram0`; Fedora's `zram-generator` sets it up; `mm_stat` agrees with what was measured.

**Must catch** a page of random bytes that gets larger by packing.

**State** open

### M10.16 Disks from disks

**After** M7.26, M9.8, M10.1

**Files** `src/files/block/mapper/*.npk`, `src/structures/{aes,sha256}.npk`, `src/floor/x86_64/crypto.asm`, `src/net/crypto_socket.npk`

**Read** the [device mapper's documentation](https://docs.kernel.org/admin-guide/device-mapper/index.html), `linux/dm-ioctl.h`

**Do** `/dev/mapper/control` with its `ioctl`s and tables, so that LVM2 and `cryptsetup` work. Targets: `linear`, `striped`, `error`, `zero`, `crypt` (AES in XTS mode; what LUKS uses), `verity` (a tree of hashes for a read-only system).

AES in Nitpick is slow and leaks through its timing. So the floor has it with the processor's own instructions, `aesni` and `vaes`. These need vector registers, which belong to the program and are saved only when threads switch ([M5.9](05-first-programs.md)). So `vector_borrow` turns switching off and saves what the program has in them, if that hasn't been done yet. The guard's end clears what the kernel has used. At most 4 KiB are done at a time, so that others can run in between. Interrupt handlers never use them. Without `aesni` a version without tables is used. `AF_ALG` sockets give programs the same functions; `cryptsetup` asks for them.

**Done when** Debian's installer layout (LUKS, LVM, ext4) boots; the published test vectors pass; encryption reaches 1 GB/s for each processor with `aesni`.

**Must catch** a vector register of the program that is changed by a read from an encrypted disk; a key that is still in a register when another thread runs.

**State** open

### M10.17 Disks that survive a failure

**After** M9.14, M10.7, M10.16

**Files** `src/files/block/md/*.npk`, `src/formats/md.npk`, `tests/linux/md.sh`

**Read** `md(4)`, `mdadm(8)`; `linux/raid/md_p.h` and `linux/raid/md_u.h`

**Do** Many servers keep everything on two disks. `md` does this for `mdadm`: `/dev/md0`, its `ioctl`s, the files in `/sys/block/md0/md/`, and `/proc/mdstat`. `mdadm --wait` and `--monitor` wait on that file with `pselect6`, as for an exception, and every change of an array wakes them. RAID 1 and 10, and 0, with the superblock of version 1.2, which lies 4 KiB from the beginning.

- A write is done when all disks have it. A read goes to the disk with the least to do, and to another one if it fails; then the good copy is written over the bad place.
- A disk that fails is out, and the others count up their number of events. So after a restart it is clear which one is old.
- After a crash the copies can differ. A map of the regions in which writes were on their way says what has to be made equal again. Without one, it's everything. `mdadm` makes such a map by default on large disks; find its layout by comparing images with the output of `mdadm -X`.
- Making equal runs in the background, with a limit for its speed, and goes on after a restart where it was. Spare disks step in.

RAID 4, 5 and 6 are refused with a message that says so. Linux in a process ([M10.18](#m1018-other-file-systems-of-linux)) can read them.

**Done when** Debian starts from RAID 1; one of the two disks fails at a random moment during `fio` with verification, is replaced, and no error reaches the program; arrays made on Linux work here, and the other way round; [M10.7](#m107-pulling-the-plug)'s tool finds no state in which both copies are used although they differ.

**Must catch** an old disk that comes back after a restart and is taken for the newer one.

**State** open

### M10.18 Other file systems of Linux

**After** M10.11

**Files** `docs/`, a package of its own outside of the kernel

**Do** Btrfs, XFS and NTFS come from Linux itself: its code runs as a library in a process and serves the file system through FUSE. The [Linux Kernel Library](https://github.com/lkl/linux) has a program for that, `lklfuse`. So data on such disks can be read and written before somebody writes a native version.

The process is under the GPL and stays a program of its own, with its source, outside of npkos's code. The maintainer decides in which repository. The same rule holds for [M13.8](13-linux-drivers.md).

`mount -t btrfs` finds it through a helper, `/sbin/mount.btrfs`, so nothing in the kernel knows about it. The root itself can't be such a file system: a Fedora has to be installed on ext4 instead of Btrfs. Folders on servers (NFS, SMB) take the same way, and need the network as well: [M11.26](11-network.md).

**Done when** a Btrfs and an XFS disk made on Linux are mounted, `fsstress` runs on them, and Linux's own checkers are content; the same for an NTFS disk made by Windows, and `chkdsk` there finds nothing; the speed is written down.

**Must catch** a process that dies: the mount answers `ENOTCONN`, and the disk is consistent after the next mount.

**State** open

### M10.19 What isn't there

**After** M10.6

**Files** `src/linux/calls_files.npk`, `roadmap/syscalls.tsv`

**Do** Go through the options and `ioctl`s of ext4 and the calls that belong to disks, and decide for each: needed, or refused with the right answer. Quotas (`quotactl`, `quotactl_fd`: `ENOSYS`, as on a Linux without that option; not in 1.0), encryption and verity of single files (`EOPNOTSUPP`), checking while mounted, `FITRIM` (needed), growing while mounted (`EXT4_IOC_RESIZE_FS`: worth having for cloud images), `e2scrub`.

**Done when** Debian's and Ubuntu's cloud images start with ext4 as it is, grow at the first boot, and no message in their logs complains about a missing call without a line in our list.

**Must catch** an option that is accepted and ignored although it promises safety, such as `data=journal`.

**State** open
