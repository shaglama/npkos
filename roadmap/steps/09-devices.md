# M9: Devices, first the virtual ones

The frame for all drivers, and the drivers for QEMU's virtio devices. They have a public standard, are simple, and behave the same on every machine. What a driver may do and what the nucleus checks is settled here, before real hardware makes it hard.

**Ends with**: in QEMU npkos has a disk, a screen with text, a keyboard, a mouse, random numbers, folders and a channel to the host. `udev` finds all of them, and npkos stops in order when the host asks for it.

**Read first**: [Devices and drivers](../architecture.md#devices-and-drivers); the [virtio 1.3 standard](https://docs.oasis-open.org/virtio/virtio/v1.3/virtio-v1.3.html); for PCI the header `linux/pci_regs.h`, which names all registers.

The principle: **a device is hostile**. Everything that it writes is a number from outside, may change while we read it, and is checked before it is used. A driver never holds a slice of memory that a device can write.

### M9.1 Finding PCI devices

**After** M4.2

**Files** `src/nucleus/pci.npk`, `src/formats/pci.npk`, `src/drivers/pci/bus.npk`, `tests/host/pci.npk`, `tests/data/pci/`

**Do** The configuration space of a device has 4,096 bytes at the address from `MCFG`, or 256 through ports `0xcf8` and `0xcfc`. Only the nucleus reads and writes it, by functions that check the device, the offset, and that nobody writes what the nucleus controls: address registers, message interrupts, and bus mastering.

Walk the buses, also behind bridges, with functions 1 to 7 if the header says so. For each: numbers of the vendor and device, class, address registers with size and kind (turn decoding off, write ones, read, write back), and the two lists of capabilities. A list can point to itself: count the steps.

Firmware has usually given all addresses. A register without one gets a free range from its bridge's window.

The parser works on a copy, so it runs on the host with dumps of real machines (`lspci -xxxx`).

**Done when** the list agrees with `lspci -vv` of a Linux in the same QEMU, with bridges and with `q35` and `i440fx`; the dumps of 5 real machines parse.

**Must catch** a list of capabilities that is a circle.

**State** open

### M9.2 A device that belongs to a driver

**After** M2.31, M9.1

**Files** `src/nucleus/{claim,registers}.npk`, `src/drivers/driver.npk`, `tests/kernel/registers_test.npk`

**Do** `claim(device)` gives one owner a `Device`, and nobody else can have it. From it come:

- `Registers`, one for each address register or a part of it: `read_8` to `read_64`, `write_8` to `write_64`, by the door ([N06](../../research/findings.md#n06-a-read-from-a-device-can-disappear)). Offsets are checked against the length and must be multiples of the size. Ranges that overlap RAM, the kernel, or the tables for interrupts are refused. Uncached, or write-combining for screens.
- `Ports`, the same for I/O ports.

When the `Device` goes away: first bus mastering off and wait until nothing is on its way, then a reset if the device can do one, then the memory, the interrupts and the registers go back.

A driver is an object with the trait `Driver`: which devices it knows (vendor and device, class), and `start(move device)`. `DriverList` finds the best one for each device.

**Done when** the test's driver for QEMU's `pci-testdev` or `edu` device works; a second claim is refused; reading one byte beyond the end is refused.

**Must catch** memory that is given back before the device was stopped.

**State** open

### M9.3 Memory for devices

**After** M9.2

**Files** `src/nucleus/dma.npk`, `tests/kernel/dma_test.npk`

**Do** `DmaMemory` is a block of frames that a device can reach, with an address for the device. Its functions copy: `get_32(offset)`, `put_32`, `copy_from`, `copy_to`, all as real accesses that the compiler can't drop or repeat, with the order that x86 guarantees. `publish_16` writes an index after everything before it. There is no function that returns a slice.

Data that shouldn't be copied is lent. `lend(move page, direction)` takes a `Page`, which has one owner, and turns it into a `Lent`, tied to the device. While it is lent, nobody in the kernel can touch it. `take_back` returns it when the device is done, or when it was stopped. So the compiler makes sure that no one reads a page into which a device writes. Pages of files and of programs have more than one owner; [M9.16](#m916-pages-that-others-have-too) is about these.

Some devices reach only 32 bits: a limit in the call chooses the zone.

Until [M13.3](13-linux-drivers.md) the address is the physical one, and a hostile device could reach everything.

**Done when** the `edu` device copies memory back and forth 100,000 times with random sizes; tests in `tests/refuse/` show that a lent page can't be read.

**Must catch** a `Lent` that is dropped while the device still works on it: it must stop the device or keep the frame.

**State** open

### M9.4 Interrupts by message

**After** M4.2, M9.2

**Files** `src/nucleus/pci_messages.npk`, `src/kernel/interrupts.npk`

**Do** MSI (capability `0x05`) and MSI-X (`0x11`) with a table of up to 2,048 entries in the device's own memory. Only the nucleus writes them, because an entry says where the device writes, and that can be anywhere. Therefore a driver's `Registers` refuse every access that touches this table. Only the table: other registers can lie in the same page, as in QEMU's `e1000e`, and the driver needs them.

`device_interrupt(@device, index, move handler)` as in [M3.33](03-threads-and-time.md#m333-shared-lines-and-removal). Queues of one device get vectors on different processors. Old devices use the shared lines, whose numbers come from the firmware (complete in [M18.2](18-real-machines.md); for QEMU a fixed table is enough).

Legacy lines stay quiet when messages are used.

**Done when** the `edu` device interrupts in all three ways; vectors move between processors while interrupts arrive, and none is lost.

**Must catch** a table entry that is changed without being masked.

**State** open

### M9.5 Virtio

**After** M9.3, M9.4

**Files** `src/drivers/virtio/{device,queue}.npk`, `src/formats/virtio.npk`, `tests/host/virtio_queue.npk`

**Read** the standard, chapters 2, 3 and 4.1

**Do** Find the four structures in the vendor capabilities, reset, negotiate features, set up the queues, `DRIVER_OK`. Bit 32, `VERSION_1`, is required, and unknown bits are never accepted. Bit 33, `ACCESS_PLATFORM`, is accepted whenever it is offered: it means that the device goes through the IOMMU, if there is one ([M13.3](13-linux-drivers.md)).

A queue takes a request: lent pages or small copies, some to read and some to write for the device, and a number for the answer. ([M9.16](#m916-pages-that-others-have-too) adds pinned pages.) Split and packed form, indirect lists, `EVENT_IDX`. An answer has an index and a length, both from the device: an index that isn't waiting, or a length larger than the buffer, marks the device as broken. It is stopped, its requests fail, and the kernel goes on.

The device can also change what the driver has written into the shared memory. So the driver keeps its own copy of every request, and uses only that when the answer comes.

A queue can be stopped, the device reset, and all of it set up again with the requests that had no answer yet. An error needs that, and so does a machine that wakes up ([M18.6](18-real-machines.md)).

The queue is pure over a trait for memory. So the host test can play a device that lies.

The other transport, `virtio_mmio.device=` on the command line, is for Firecracker and QEMU's `microvm`.

**Done when** the host test runs a million requests against an honest and a lying device, in both forms, with a reset now and then.

**Must catch** an answer for a request that was already answered.

**State** open

### M9.6 Disks as such

**After** M7.16, M9.16

**Files** `src/files/block/{disk,requests,cache}.npk`, `tests/kernel/block_test.npk`

**Do** `Disk` is a trait: size, sector size (512 and 4,096), limits, `start(move request)`, and what it can do: flush, write through, discard, zeros, zones refused. A `DiskRequest` has the kind, the sector, and lent or pinned pages, and finishes exactly once with a result, whatever happens; the type makes sure of that, because its owner has an ending.

Neighbouring requests are joined. Each disk has queues per processor and a limit for what is on its way. A request without an answer after 30 seconds is an error, and the driver resets the device.

The block device's file in `/dev` has its own cache, and the `ioctl`s: `BLKGETSIZE64`, `BLKSSZGET`, `BLKPBSZGET`, `BLKRRPART`, `BLKFLSBUF`, `BLKDISCARD`, `BLKROGET` and `BLKROSET`. Numbers for `diskstats`. Opening with `O_EXCL` and a mounted file system keep each other out.

First disk: one in memory, that can be told to fail at the n-th request.

**Done when** `fio` with verification runs on the memory disk; errors at every position arrive at the caller as `EIO`.

**Must catch** a request that finishes twice.

**State** open

### M9.7 The virtio disk

**After** M9.5, M9.6

**Files** `src/drivers/virtio/block.npk`, `scripts/run.sh`

**Read** the standard, 5.2

**Do** Read, write, flush, discard, zeros, the number of the disk; several queues, one per processor; features `SEG_MAX`, `SIZE_MAX`, `BLK_SIZE`, `TOPOLOGY`, `FLUSH`, `CONFIG_WCE`, `MQ`, `DISCARD`, `WRITE_ZEROES`, `RO`. `vda` and so on. A change of the size while running. If the device is broken or doesn't answer, it is reset, and what had no answer is sent again.

**Done when** `fio` verifies random writes for a minute, also with `num-queues=4`; the content is the same when the host reads the file; reading in order reaches 80% of a Linux guest's speed.

**Must catch** a flush that is answered before the writes in front of it have finished.

**State** open

### M9.8 Partitions, and files as disks

**After** M9.6

**Files** `src/formats/partitions.npk`, `src/files/block/{partition,loop}.npk`, `tests/host/partitions.npk`

**Read** the [UEFI specification](https://uefi.org/specs/UEFI/2.10/), chapter 5, for GPT

**Do** GPT with both checksums and the second copy at the end, MBR with extended partitions (a chain that can be a circle). Entries outside of the disk are left out. `vda1` and so on, with the names that `udev` uses. `BLKPG` and reading again.

Loop devices: `/dev/loop-control`, `LOOP_CONFIGURE`, `LOOP_SET_FD`, `LOOP_CLR_FD`, `LOOP_SET_STATUS64`, automatic release, direct I/O, partitions inside, read-only.

**Done when** tables made by `sfdisk`, `gdisk` and `parted` read the same as with `lsblk` on Linux; `losetup -P` works; fuzzing the parser for an hour finds nothing.

**Must catch** a chain of extended partitions that is a circle.

**State** open

### M9.9 Console and random numbers from the host

**After** M5.11, M9.5

**Files** `src/drivers/virtio/{console,random}.npk`

**Read** the standard, 5.3 and 5.4

**Do** `hvc0` as a terminal, with several ports and their names (`/dev/virtio-ports/`), which guest agents use, and the size of the window. `/dev/hwrng`, and its bytes into the pool of [M5.11](05-first-programs.md).

**Done when** a shell runs on `hvc0`, much faster than on the serial port; `qemu-guest-agent` answers the host.

**Must catch** output that is lost when the host's side is slow.

**State** open

### M9.10 Text on a screen

**After** M7.14, M9.5

**Files** `src/drivers/virtio/gpu.npk`, `src/drivers/screen/{text,font}.npk`, `src/structures/terminal_screen.npk`, `tests/host/terminal_screen.npk`

**Read** the standard, 5.7; `console_codes(4)`

**Do** The virtual graphics card in its simple form: one picture in memory, tell the device which part has changed. On top a text console: a pure structure that takes bytes and keeps a grid of cells with colours, following `console_codes(4)` as `TERM=linux` needs it, with UTF-8, scrolling back, and a font. Look at nitty's parser and grid first ([D28](../decisions.md#d28-pure-parts-come-from-nitpicks-other-projects-where-they-exist)). Choose a font with a free license, such as Spleen or Terminus, and keep its notice.

The virtual terminals `tty1` to `tty63` with switching come with [M15.4](15-screen-and-sound.md). Here there is one.

The panic report goes there as well, by a path that needs no locks.

**Done when** `vttest`'s basic screens, `vim`, `htop` and `mc` look right; pictures of the screen (`screendump`) are compared in CI.

**Must catch** a cursor position far outside of the screen.

**State** open

### M9.11 Keyboard and mouse

**After** M7.12, M9.5

**Files** `src/drivers/input/{events,evdev}.npk`, `src/drivers/virtio/input.npk`, `tests/linux/evdev.c`

**Read** the standard, 5.8; Linux's [input documentation](https://docs.kernel.org/input/index.html); `linux/input-event-codes.h`

**Do** The core for all input devices: what a device can do (keys, axes with limits, lights, switches), its state, and events that end with a report. `/dev/input/eventN`: events of 24 bytes, one queue for each reader, `SYN_DROPPED` when it is full, about 25 `ioctl`s (`EVIOCGBIT`, `EVIOCGABS`, `EVIOCGRAB`, `EVIOCSCLOCKID`, `EVIOCREVOKE`, …). `uinput` follows in [M13.6](13-linux-drivers.md).

The text console reads keys through a table for the layout, `us` at first, that `loadkeys` can change (`KDSKBENT`). Repeating keys, and the lights.

**Done when** `evtest` shows the same as on Linux for keys that QEMU's monitor sends; typing on the screen's console works.

**Must catch** a key that stays pressed when the device goes away.

**State** open

### M9.12 Folders of the host

**After** M7.10, M9.5

**Files** `src/files/{p9,virtiofs}.npk`, `src/formats/p9.npk`, `src/drivers/virtio/p9.npk`

**Read** the [9P2000.L description](https://github.com/chaos/diod/blob/master/protocol.md)

**Do** The simplest way to give files to a test and to get results back. 9P over virtio: version, attach, walk, open, create, read, write, list, rename, attributes, extended attributes, locks. The cache modes `none` and `loose`. Answers are parsed as input from outside.

`virtiofs` speaks FUSE and comes with [M10.11](10-storage.md).

**Done when** npkos boots with its root on the host's folder and compiles a program there; pjdfstest passes to the same extent as a Linux guest's.

**Must catch** an answer that is longer than the request allowed.

**State** open

### M9.13 A channel to the host

**After** M7.26, M9.5

**Files** `src/net/vsock.npk`, `src/drivers/virtio/vsock.npk`, `scripts/linux-test.py`

**Read** the standard, 5.10; `vsock(7)`

**Do** Sockets between the host and the guest without any network: streams with credit, sequenced packets, addresses of two numbers, `/dev/vsock`, and the local address 1. `scripts/` uses it where the serial port is too slow.

**Done when** `socat` on both sides exchanges 1 GiB with the right hash, in many connections at once.

**Must catch** a peer that sends more than its credit.

**State** open

### M9.14 Devices in `/sys`, and news about them

**After** M7.19, M9.7, M9.11

**Files** `src/files/sys/devices.npk`, `src/net/{netlink,uevents}.npk`, `tests/linux/devices_sys.c`

**Read** `netlink(7)`, `udev(7)`

**Do** Every device and driver in the tree of [M7.19](07-files.md): `devices/pci0000:00/…` with `vendor`, `device`, `class`, `config`, `resource`, `irq`, `modalias`, `numa_node`, `driver_override`; `bus/pci/drivers/…` with `bind` and `unbind`; `class/`, `block/`, `dev/char` and `dev/block`; `uevent` to read and to write.

Netlink sockets begin here, with the family for these events: a message of zero-terminated texts, `ACTION=add`, `DEVPATH=`, `SUBSYSTEM=`, `SEQNUM=`, sent to all listeners when something comes or goes. `udevd` then sets names, rights and links.

**Done when** `udevadm info`, `lspci -vv`, `lsblk`, `lsusb` (empty) and `libinput list-devices` work; the database that `udevd` builds is the same as in a Linux guest, but for names that have a reason; adding and removing a disk in QEMU's monitor is noticed.

**Must catch** an event that is sent before the files it speaks of are there.

**State** open

### M9.15 A good guest

**After** M4.1, M9.11, M9.14

**Files** `src/drivers/virtio/balloon.npk`, `src/drivers/{fw_cfg,pvpanic}.npk`, `src/drivers/acpi/power_button.npk`

**Read** the virtio standard, 5.5; QEMU's descriptions of [`fw_cfg`](https://www.qemu.org/docs/master/specs/fw_cfg.html) and [`pvpanic`](https://www.qemu.org/docs/master/specs/pvpanic.html); the ACPI specification, "Fixed Hardware Programming Model"

**Do** What a host expects from a virtual machine:

- **The power button.** `system_powerdown` in QEMU, `virsh shutdown` and every cloud press it. The table `FACP` says where its registers are and which line interrupts. If bit 0 of the control register isn't set, write the value for "ACPI on" to the port it names, and wait for the bit. A press becomes `KEY_POWER` from an input device called "Power Button", on which `logind` and `acpid` listen.
- **The balloon.** The host asks for pages, and gets them as long as more than four times `min` ([M2.12](02-memory.md)) are free. npkos takes them back when it is told to. By itself it may do that only if bit 2, `DEFLATE_ON_OOM`, was negotiated, and then before anybody has to be killed. Report free pages, too, and the numbers that the host asks for.
- **`fw_cfg`**: files that the host gives along, shown in `/sys/firmware/qemu_fw_cfg/by_name/`, only for user 0. systemd takes its credentials from there.
- **`pvpanic`**: one write, so that the host knows of a panic.

**Done when** the button ends a Debian in order; the balloon grows to three quarters of memory and shrinks again while a compiler runs; a file given with `-fw_cfg` can be read; QEMU reports `GUEST_PANICKED` after a panic.

**Must catch** a balloon that takes frames of the reserve.

**State** open

### M9.16 Pages that others have, too

**After** M5.8, M6.3, M9.3

**Files** `src/nucleus/{dma,frames}.npk`, `src/kernel/space.npk`, `src/drivers/virtio/queue.npk`, `tests/kernel/pin_test.npk`

**Do** [M9.3](#m93-memory-for-devices) lends a device pages that have a single owner. A page of the file cache or of a program can have several, and they go on reading and writing it while the device works, as on Linux. For these there is `pin(frame, direction)`. It gives a `Pinned`, tied to the device, and counts in the frame's record ([M2.4](02-memory.md)). If that count is full, at 8,191, it fails with `ENOMEM`. As long as it isn't 0:

- the frame isn't given back, not even when its last owner goes;
- it isn't written to swap ([M10.14](10-storage.md));
- `fork` copies it at once instead of sharing it ([M6.3](06-processes.md)).

`pin_outside(@o, direction)` is for the memory of a program. It takes the address, gets each page through the fault handler ([M5.8](05-first-programs.md)), and counts under the lock of the page table. If the device will write, this is a write by the program. So a device never gets the common page of zeros, or a page that is still shared after a `fork`.

When a `Pinned` ends into which the device could write, the page is marked as changed. Otherwise what the device wrote is lost when memory gets scarce.

Whoever wants to take a frame away removes its entries, flushes, and only then looks at the count, and puts them back if it isn't 0. The other way round, a `pin` could slip in between.

**Done when** the `edu` device writes into memory of a program that forks, unmaps and ends in the meantime, 10,000 times; each time the program finds what the device wrote if the memory is still there, the child never sees it, and all frames are back at the end; memory that was never touched gets a frame of its own.

**Must catch** a device that writes into the common page of zeros; a frame that is pinned between the look at its count and the end of its entries.

**State** open
