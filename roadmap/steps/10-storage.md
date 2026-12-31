# M10: Disks and file systems

Files that are still there tomorrow. Correct after a power failure, which is the hardest promise that a kernel makes.

**Ends with**: npkos boots Debian from an ext4 partition, installs packages there, is switched off at random moments a thousand times, and `e2fsck` never finds a mistake.

**Read first**: [Files](../architecture.md#files), decision [D14](../decisions.md#d14-ext4-is-the-first-real-file-system), and the description of [ext4's layout](https://docs.kernel.org/filesystems/ext4/index.html). Its text is documentation and says what is on the disk. Don't read ext4's code ([D03](../decisions.md#d03-nothing-comes-from-linuxs-source)).

Reading anything from a disk is parsing input from outside: it happens in `src/formats/`, with host tests and a fuzzer.

### M10.1 Writing back

**After** M7.10, M9.7

**Files** `src/files/{write_back,cache}.npk`, `tests/kernel/write_back_test.npk`

**Do** `write` changes pages in the cache and returns. A thread for each disk writes them: every 5 seconds those that have been changed for 30, and all as soon as 10% of memory is changed. From 20% on, whoever writes has to wait until there is less. These are settings in `/proc/sys/vm`.

A page is locked while it is copied to the request, so that nobody changes it on its way. Shared mappings lose their right to write when their page is written, and mark it again with the next write.

`fsync`: write what belongs to the file, wait, then flush the disk. `fdatasync` leaves out times. **Errors**: a page that can't be written is lost, and each open file of this node must hear of it once with its next `fsync`, also if it was opened later but before anybody was told. Databases depend on that.

**Done when** a disk that fails at the n-th write makes exactly the right `fsync` calls fail; a writer that is ten times faster than the disk doesn't take all memory.

**Must catch** an error that is reported to one of two descriptors only.

**State** open

### M10.2 When memory gets scarce

**After** M10.1, M2.12, M6.13

**Files** `src/kernel/{reclaim,out_of_memory}.npk`, `src/structures/recency.npk`, `tests/host/recency.npk`

**Do** Free frames have three marks: below the first a thread starts to free, below the second everybody who needs memory helps before they get it, at the third only the reserve may be touched.

What can go: pages of files that aren't changed, names, nodes without users, stocks. Pages are in generations, oldest first. The bit "accessed" in the page tables moves one up when it was used. A page seen once by a long read must not push out what is used all the time. That's a pure structure, tested with recorded sequences.

If nothing is left, choose a process: the one that uses most, corrected by `oom_score_adj`; never process 1 or one with -1,000. Give it `SIGKILL` and take its pages at once, without waiting until it has run to its end. The log says who, how large, and who asked.

The kernel never needs more than one frame in a row where memory is short ([M2.7](02-memory.md) maps single frames), so nothing has to be moved together.

**Done when** 8 processes that each want half of memory end with some killed and the kernel alive, 1,000 times; compiling with a quarter of the memory that Linux would like still ends; the reserve was never used up.

**Must catch** a process that holds a lock another one needs to be killed: nothing may wait for the victim while it holds what the victim needs.

**State** open

### M10.3 ext4: reading

**After** M9.8, M7.8

**Files** `src/formats/ext4/*.npk`, `src/files/ext4/{read,directory}.npk`, `tests/host/ext4.npk`, `tests/data/ext4/`

**Do** The superblock at byte 1,024 with its three sets of features. An unknown one of the first set (`incompat`): don't mount. Of the third (`ro_compat`): only to read. Say which one it was.

Groups with 32 or 64 bytes each, `flex_bg`, `meta_bg`; nodes of 128 and 256 bytes, with nanoseconds; contents by extents (mark `0xf30a`, depth up to 5) or by the old blocks through three levels, so ext2 and ext3 work, too; data inside of the node; directories as lists and with the hash index (half MD4 and TEA, each signed and unsigned); attributes in the node and in blocks; short links in the node; device nodes. All checksums (CRC-32C with the seed) are checked.

Sizes, pointers and depths come from the disk: nothing is followed outside of the file system, and no loop runs without a limit.

Case-folding, encryption and verity are refused.

**Done when** images made by `mke2fs` with 20 combinations of options give the same tree and hashes as `debugfs`; each of 100,000 images with random changes ends in an error or an answer, never in a trap, in the host test.

**Must catch** a directory index that points back to its root.

**State** open

### M10.4 ext4: writing

**After** M10.3, M10.1

**Files** `src/files/ext4/{write,allocate,names}.npk`

**Do** First only for file systems without a journal (`mke2fs -O ^has_journal`); one with a journal stays read-only until M10.5.

- Choose blocks: near the ones before, and near the directory's group; ask for many at once. Pages get their place only when they are written (delayed), so files lie in one piece. Free space per group is kept as a tree in memory, made from the bitmaps.
- Extents: enter, split, join, remove; `unwritten` ones for `fallocate`.
- Directories: enter names, split blocks, and build the index at the second block. Remove.
- Nodes: choose, clear, and the list of those that are deleted but open.
- Attributes, access lists, links, holes, truncation.

Space that was promised by delayed writing must be counted, so that `ENOSPC` comes at `write`, not later.

**Done when** pjdfstest, `fsx` and `fsstress` pass, and after each run `e2fsck -fn` says "clean", and Linux reads the same tree.

**Must catch** a block that is given out twice.

**State** open

### M10.5 ext4: the journal

**After** M10.4

**Files** `src/formats/ext4/journal.npk`, `src/files/ext4/journal.npk`, `tests/host/journal.npk`

**Read** the [journal's layout](https://docs.kernel.org/filesystems/ext4/journal.html)

**Do** Blocks of the file system's own data are first written into the journal, with a list in front and a commit block behind, then a flush, and only later to their places. After a crash everything up to the last whole commit is repeated.

- Repeat: three passes (find the end, collect revoked blocks, write), checksums of version 3. The numbers in it are big-endian.
- Write: an operation opens a handle with the largest number of blocks it can need. All handles of about 5 seconds form one transaction. While it is committed the next one is running, so a block that both change needs two copies.
- Order: a file's new data is on the disk before the commit that points to it (`data=ordered`).
- A block that is freed and used again for data is revoked, or an old copy would come back.
- Space in the journal is given back when blocks have reached their places.
- An error while writing it: no more writes, `errors=remount-ro`.

`fsync` starts a commit and waits for it. Many callers share one.

**Done when** journals left behind by Linux after a crash are repeated with the same result as `e2fsck -E journal_only`; ours are accepted by Linux.

**Must catch** a missing revoke record: a file gets back the contents of an old directory.

**State** open

### M10.6 Pulling the plug

**After** M10.5

**Files** `tests/crash/*.py`, `src/files/block/recorder.npk`, `.github/workflows/nightly.yml`

**Read** Pillai and others, "All File Systems Are Not Created Equal", OSDI 2014

**Do** A disk in between records each write, its order and the flushes. Then a script makes the disks that a power failure could have left: every state between two flushes, with any subset of the writes since the last one, also with torn blocks of 512 bytes. For each: `e2fsck -fn` after the repeat, and a comparison with what the program was promised: whatever `fsync` returned for is there, a `rename` shows the old or the new file, never half of it.

Loads: creating and `fsync`, `rename` over a file, appending, truncating, directories; SQLite and `dpkg` as real ones.

**Done when** 100,000 states of 20 loads pass, and the same tool finds the known faults that we plant.

**Must catch** a flush that is left out before the commit block.

**State** open

### M10.7 FAT and exFAT

**After** M9.8

**Files** `src/formats/fat.npk`, `src/files/fat/*.npk`, `tests/host/fat.npk`

**Read** Microsoft's "FAT32 File System Specification", 2000, and its published [exFAT specification](https://learn.microsoft.com/en-us/windows/win32/fileio/exfat-specification)

**Do** For the EFI partition, USB sticks and cards. FAT12, 16 and 32, with long names, and the options that Debian uses: `umask`, `uid`, `utf8`, `shortname`, `codepage` 437 and `iocharset`. Chains can be circles. exFAT with its bitmap, its table of capital letters and its checksums.

There is no journal: write in an order that at worst loses space.

**Done when** `fsck.vfat -n` and `fsck.exfat -n` are content after `fsstress`; systemd-boot can be installed on it; the fuzzer finds nothing in an hour.

**Must catch** two names that differ only in capital letters.

**State** open

### M10.8 Packed file systems

**After** M10.3

**Files** `src/formats/{squashfs,erofs,iso9660}.npk`, `src/formats/unpack/lzma.npk`, `src/files/packed.npk`, `scripts/toolchain.sh`, `.github/ci/pins.env`

**Read** [squashfs's layout](https://dr-emann.github.io/squashfs/), the [EROFS documentation](https://erofs.docs.kernel.org/), ECMA-119, RFC 1951, RFC 8878

**Do** Read-only: squashfs 4.0, which live systems, snaps and AppImages use; EROFS, for Android and containers; ISO 9660 with Rock Ridge and Joliet; later UDF. And the unpackers, each a pure function from slice to slice with a limit, which cannot write more than it was allowed. DEFLATE, LZ4 and Zstandard come from npkcompress ([D28](../decisions.md#d28-pure-parts-come-from-nitpicks-other-projects-where-they-exist)); only LZMA2 for `xz` has to be written.

With them [M7.9](07-files.md) takes packed archives, too.

**Done when** images made by `mksquashfs`, `mkfs.erofs` and `xorriso` read the same as on Linux with each method of packing; the unpackers pass the test data of their formats and an hour of fuzzing each.

**Must catch** data that unpacks to more than the block's size.

**State** open

### M10.9 Overlays

**After** M7.22, M7.13

**Files** `src/files/overlay.npk`, `tests/linux/overlay.c`

**Read** the [overlay documentation](https://docs.kernel.org/filesystems/overlayfs.html)

**Do** Containers and live systems put a writable directory above read-only ones. Find a name in the layers from the top; merge lists of directories; copy a file up before the first write, in a work directory, then `rename`; whiteouts as devices 0:0, opaque directories by attribute, `redirect_dir`, `index`, `metacopy` off at first, `volatile`, `userxattr`; many layers through `lowerdir+`.

Number and device of a file must not change when it is copied up, as far as Linux keeps that promise.

**Done when** the overlay tests of `unionmount-testsuite` pass as on Linux; Debian runs with its root on squashfs plus tmpfs.

**Must catch** a copy up that is seen half done.

**State** open

### M10.10 File systems in processes

**After** M10.1

**Files** `src/files/fuse/*.npk`, `src/formats/fuse.npk`, `src/drivers/virtio/fs.npk`, `tests/linux/fuse.c`

**Read** `fuse(4)`, `mount.fuse3(8)`, `linux/fuse.h`

**Do** `/dev/fuse`: requests to a process and answers, version 7.31 or newer, chosen in the first message. About 45 operations; caches with their time limits, `writeback_cache`, notifications, `poll`, locks, `interrupt`; the options `allow_other`, `default_permissions`, `fd`, `rootmode`. The process may be slow, hang, lie or die: every wait can be ended by a signal, `/sys/fs/fuse/connections/N/abort` works, and answers are parsed as input from outside.

A page that a FUSE process should write must not wait for that process when it needs memory itself.

CUSE: character devices in processes. And `virtiofs`: the same messages through virtio.

**Done when** `sshfs`, `ntfs-3g`, `AppImage`, `rclone` and `gocryptfs` work; pjdfstest on `passthrough_hp` agrees with Linux; a process that is killed in the middle leaves no thread hanging.

**Must catch** an answer with a longer name than a name can be.

**State** open

### M10.11 Around the cache, and without waiting

**After** M10.4

**Files** `src/files/direct.npk`, `src/linux/calls_aio.npk`, `tests/linux/aio.c`

**Read** `open(2)`, "O_DIRECT"; `io_submit(2)`

**Do** `O_DIRECT`: the program's own pages go to the disk, aligned to what `statx` says, and are held in place for that time. What is in the cache for this range is written first and thrown away after. Databases and QEMU use it.

The old asynchronous calls: `io_setup`, `io_submit`, `io_getevents`, `io_pgetevents`, `io_cancel`, `io_destroy`, with the ring that programs read directly, and `eventfd`. For reading and writing with `O_DIRECT`, `fsync`, and `poll`.

**Done when** `fio` with `libaio` and `direct=1` verifies its data; `fork` during a transfer does no harm; QEMU with `aio=native` boots a guest.

**Must catch** a page that is given back while the disk still writes to it, because the program has unmapped it.

**State** open

### M10.12 Swapping

**After** M10.2, M9.8

**Files** `src/kernel/{swap,reclaim}.npk`, `src/nucleus/space.npk`, `tests/linux/swap.c`

**Do** `swapon`, `swapoff` with priorities and `SWAP_FLAG_DISCARD`; areas with Linux's header (`SWAPSPACE2` at the end of the first page) on partitions and files. A page of a program that hasn't been used for long is written there, and its entry in the page table says where. Pages of tmpfs and shared memory, too.

This needs the way from a frame to the page tables that show it ([D17](../decisions.md#d17-frames-of-programs-are-counted-without-shadow-objects)). Candidates: a list of address spaces in the frame's group, or a search through the family of the process. Decide here with a measurement, and write a new decision.

Neighbours are read together. `swappiness`. A page in memory that is packed instead of written (`zswap`) can follow later.

**Done when** a program that sorts twice as much as fits ends with the right result; `swapoff` brings everything back; numbers in `/proc` are right.

**Must catch** a page that is swapped out while a disk reads into it.

**State** open

### M10.13 Disks from disks

**After** M9.8, M10.1

**Files** `src/files/block/mapper/*.npk`, `src/structures/{aes,sha256}.npk`, `src/floor/x86_64/crypto.asm`, `src/net/crypto_socket.npk`

**Read** the [device mapper's documentation](https://docs.kernel.org/admin-guide/device-mapper/index.html), `linux/dm-ioctl.h`

**Do** `/dev/mapper/control` with its `ioctl`s and tables, so that LVM2 and `cryptsetup` work. Targets: `linear`, `striped`, `error`, `zero`, `crypt` (AES in XTS mode; what LUKS uses), `verity` (a tree of hashes for a read-only system), `snapshot` and `thin` later. RAID through `md` isn't planned.

AES in Nitpick is slow and leaks through its timing. So the floor has it with the processor's own instructions, `aesni` and `vaes`. These need vector registers, which belong to the program: the function saves the ones it uses on its own stack and brings them back. Without `aesni` a version without tables is used. `AF_ALG` sockets give programs the same functions; `cryptsetup` asks for them.

**Done when** Debian's installer layout (LUKS, LVM, ext4) boots; the published test vectors pass; encryption reaches 1 GB/s for each processor with `aesni`.

**Must catch** a vector register of the program that is changed by a read from an encrypted disk.

**State** open

### M10.14 Other file systems of Linux

**After** M10.10

**Files** `docs/`, a package of its own outside of the kernel

**Do** Btrfs, XFS, NTFS, NFS and SMB come from Linux itself: its code runs as a library in a process and serves the file system through FUSE. The [Linux Kernel Library](https://github.com/lkl/linux) has a program for that, `lklfuse`. So data on such disks can be read and written before somebody writes a native version.

The process is under the GPL and stays a program of its own, with its source, outside of npkos's code. The maintainer decides in which repository. The same rule holds for [M13.8](13-linux-drivers.md).

`mount -t btrfs` finds it through a helper, `/sbin/mount.btrfs`, so nothing in the kernel knows about it.

**Done when** a Btrfs and an XFS disk made on Linux are mounted, `fsstress` runs on them, and Linux's own checkers are content; the speed is written down.

**Must catch** a process that dies: the mount answers `ENOTCONN`, and the disk is consistent after the next mount.

**State** open

### M10.15 What isn't there

**After** M10.5

**Files** `src/linux/calls_files.npk`, `roadmap/syscalls.tsv`

**Do** Go through the options and `ioctl`s of ext4 and the calls that belong to disks, and decide for each: needed, or refused with the right answer. Quotas (`quotactl`, `quotactl_fd`: `ENOSYS`, as without that option), encryption and verity of single files (`EOPNOTSUPP`), checking while mounted, `FITRIM` (needed), growing while mounted (`EXT4_IOC_RESIZE_FS`: worth having for cloud images), `e2scrub`.

**Done when** Debian's and Ubuntu's cloud images start with ext4 as it is, grow at the first boot, and no message in their logs complains about a missing call without a line in our list.

**Must catch** an option that is accepted and ignored although it promises safety, such as `data=journal`.

**State** open
