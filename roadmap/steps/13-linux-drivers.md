# M13: Linux's drivers, unchanged

Everything for which nobody has written a native driver yet: Wi-Fi above all. Linux runs as a library in a process that owns one device, and gives it back to npkos through Linux's own interfaces. The same work gives npkos virtual machines.

**Ends with**: a laptop's Wi-Fi card works with Linux's driver in a process, `NetworkManager` configures it as usual, the process can be killed at any time and comes back within seconds. QEMU with KVM starts a Linux inside of npkos.

**Read first**: [the note with the measurements](../../research/2026-12-31-linux-drivers.md), decisions [D11](../decisions.md#d11-linuxs-drivers-run-in-processes-not-in-the-kernel) and [D12](../decisions.md#d12-graphics-cards-run-in-a-virtual-machine-at-first).

What is here except M13.8 can be written and tested without any driver from Linux: each interface has other users.

### M13.1 The device's own page tables: Intel

**After** M9.3, M4.1

**Files** `src/nucleus/iommu/{units,intel}.npk`, `src/formats/dmar.npk`, `tests/host/dmar.npk`

**Read** Intel's "Virtualization Technology for Directed I/O" specification, chapters 3, 6, 9, 10 and 11

**Do** `DMAR` names the units, which devices belong to which, and memory that the firmware's devices use (RMRR). For each unit: root table, context entries, second-level page tables with 3, 4 or 5 levels, queued invalidation, faults with their own interrupt, then translation on.

A `Domain` is an address space for devices: `domain_new`, `enter(address, page, rights)`, `remove(range)`, `attach(device)`. Frames are given back only after the unit has confirmed that its memory of the old entries is gone. Some units don't look into the processor's caches: flush the lines after each change.

Remapping of interrupts, too, or a device could still send any vector.

**Done when** QEMU's `intel-iommu` with `caching-mode=on` works; the `edu` device can reach exactly what it was given, and an access beyond it is in the log with the device's name.

**Must catch** a frame that is used again before the invalidation has finished.

**State** open

### M13.2 The device's own page tables: AMD

**After** M13.1

**Files** `src/nucleus/iommu/{amd,virtio}.npk`, `src/formats/ivrs.npk`

**Read** AMD's "I/O Virtualization Technology (IOMMU) Specification", document 48882; the virtio standard, 5.13

**Do** `IVRS` with its device entries and aliases, the device table with entries of 32 bytes, page tables of up to 6 levels, the rings for commands and events, remapping of interrupts. The same trait as M13.1.

`virtio-iommu` for virtual machines, if it's little work.

**Done when** the tests of M13.1 pass with QEMU's `amd-iommu` and on a real AMD machine.

**Must catch** a device behind a bridge that uses the bridge's number.

**State** open

### M13.3 Every device behind it

**After** M13.1, M12.1

**Files** `src/nucleus/{dma,claim}.npk`, `src/kernel/processor.npk`

**Do** Each claimed device gets a domain of its own, and `DmaMemory` and `Lent` return addresses in it. From now on the promise of [the architecture](../architecture.md#devices-and-drivers) is true: a driver or a device can't reach anything that it wasn't given.

- Entering and removing costs time. Compare three ways with NVMe and network at full speed: each time; keep pools of pages entered; remove late, in bundles, which leaves a short window. Choose the first that costs less than 10%, and write a decision.
- `ATS` and `PRI` are off. Devices that can talk to each other without passing the unit form a group (access control services in bridges).
- `iommu=off` for broken machines, with a warning.

**Done when** all drivers work behind the unit; a driver changed on purpose to write to a wrong address is stopped and named, and npkos goes on.

**Must catch** a page that a device can still write after `take_back`.

**State** open

### M13.4 Devices for programs

**After** M13.3, M7.13, M9.14

**Files** `src/files/vfio/{group,device,container,iommufd}.npk`, `tests/linux/vfio.c`

**Read** Linux's [VFIO](https://docs.kernel.org/driver-api/vfio.html) and [iommufd](https://docs.kernel.org/userspace-api/iommufd.html) documents, `linux/vfio.h`

**Do** Binding a device to `vfio-pci` through `/sys` gives it to programs: `/dev/vfio/vfio`, `/dev/vfio/N`, and the newer `/dev/vfio/devices/vfioN` with `/dev/iommu`. The 12 requests that [the test](../../research/2026-12-31-linux-drivers.md#what-it-asks-of-the-kernel) used, reset, bus reset, and information about capabilities.

The program maps the registers itself; the nucleus shows only whole pages of this device's registers, and never the table of the message interrupts. The configuration space goes through the kernel, which protects the address registers and emulates what must not be changed. Memory that the device may reach is held in place and counts as locked. Interrupts arrive as `eventfd`s.

When the program ends in any way: stop the device, reset it, take back the memory, in this order.

**Done when** the driver test in [research/linux-drivers/](../../research/linux-drivers/) runs on npkos with all five devices; DPDK's `testpmd` and SPDK work.

**Must catch** a program that ends while the device writes: the frames mustn't be used again before the reset.

**State** open

### M13.5 Virtio devices from programs

**After** M9.5, M11.2, M7.10

**Files** `src/files/vduse.npk`, `src/drivers/virtio/transport_process.npk`, `tests/linux/vduse.c`

**Read** Linux's [VDUSE document](https://docs.kernel.org/userspace-api/vduse.html), `linux/vduse.h`

**Do** `/dev/vduse/control` creates a device, `/dev/vduse/NAME` serves it: the process gets messages about the state, maps the queues and the memory, and is told through `eventfd`s. On the other side npkos's own virtio drivers use it like any other device. So a process can offer a network interface or a disk, and nothing above notices.

The process may be hostile. The queue code of M9.5 already takes no answer on trust. Data is copied through a bounce area, so the process never sees a page that isn't meant for it. A process that doesn't answer in time breaks its own device only.

Small first step: the same network interface through TAP, as a comparison.

**Done when** the test on Linux and npkos serves an interface and a disk; `qemu-storage-daemon` exports an image this way; `iperf3` through it reaches 5 Gbit/s.

**Must catch** a process that changes the length in a descriptor after the kernel has checked it.

**State** open

### M13.6 Input from programs

**After** M12.6

**Files** `src/drivers/input/{uinput,uhid}.npk`, `tests/linux/uinput.c`

**Read** Linux's documents for [uinput](https://www.kernel.org/doc/Documentation/input/uinput.rst) and [uhid](https://docs.kernel.org/hid/uhid.html)

**Do** `/dev/uinput`: a program describes a device and sends events; force feedback and lights go the other way. Used by `libei`, `ydotool`, Steam and remote desktops. `/dev/uhid`: a program is the transport for HID reports; BlueZ and driver processes use it for keyboards and touchpads.

**Done when** `evemu-play` repeats recorded events, and the readers see the same as on Linux.

**Must catch** a device whose program ends while keys are pressed: they must be released.

**State** open

### M13.7 Disks from programs

**After** M9.6

**Files** `src/files/block/nbd.npk`, `src/linux/netlink/nbd.npk`

**Read** the [NBD protocol](https://github.com/NetworkBlockDevice/nbd/blob/master/doc/proto.md)

**Do** `/dev/nbd0`: requests go through a socket to a server, on this machine or another one; several sockets; timeouts; `ioctl`s and the netlink family. The simplest path for a disk controller in a driver process, and for `qemu-nbd` with its image formats. `ublk` needs `io_uring` and may follow [M16.8](16-performance.md).

**Done when** `qemu-nbd -c` mounts a `qcow2` image; the server is killed and the requests fail in time.

**Must catch** a server in a process that waits for memory which only the write to its own disk would free.

**State** open

### M13.8 The driver process

**After** M13.4, M13.5

**Files** a package outside of the kernel: `linux-driver` with its build script, its patches and its source; `docs/`

**Do** One program, one device: Linux as a library ([LKL](https://github.com/lkl/linux)), with only the drivers it needs. It gets the device by a descriptor for VFIO, starts Linux, waits for the device to appear inside, and serves it outside: network by VDUSE, disks by VDUSE or NBD, input by `uhid` and `uinput`.

- It is developed **on Linux** first, where everything it needs exists. Then a difference on npkos is a bug of npkos.
- It runs without rights: no root, `seccomp`, no files, its own namespaces.
- The missing `__GFP_ZERO` ([note](../../research/2026-12-31-linux-drivers.md#linux-as-a-process)) goes to LKL's developers first. Which patches we carry is written down, with a link to where each was sent.
- It is under the GPL, version 2, and is published with its complete source. It never becomes part of npkos's image without its license next to it. The maintainer decides whether it lives in a repository of its own.
- Measure how little memory is enough, and how long the start takes.

**Done when** `e1000e`, `igb`, `ahci` and `nvme` serve npkos in QEMU for a night under load, with the same program that works on Linux.

**Must catch** a driver that waits for an interrupt that came before it was ready.

**State** open

### M13.9 Which driver for which device

**After** M13.8, M12.14

**Files** `src/kernel/firmware_files.npk`, `src/drivers/list.npk`, a small service outside of the kernel

**Read** the [linux-firmware](https://git.kernel.org/pub/scm/linux/kernel/git/firmware/linux-firmware.git/about/) repository's `WHENCE` file for the licenses

**Do** The order: native driver, else a driver process, else nothing, with a line in the log. The list of Linux's drivers comes from the `modules.alias` of the same build. Udev rules start the service for a device, and `driver_override` or a file decides otherwise.

Firmware files: a native driver asks by name, and the kernel looks into `/lib/firmware`, also packed with `zstd` and `xz`. A driver process has the folder read-only.

A table for users: numbers of the device, which way, tested or not, on which version. Count with public statistics of hardware how many devices have a way.

**Done when** a machine with a native disk, a native network card and a Wi-Fi card finds all three without settings.

**Must catch** a name of a firmware file with `..` in it.

**State** open

### M13.10 Parts of the kernel's interface served by a process

**After** M13.5, M11.13

**Files** `src/net/served.npk`, `docs/`, `tests/kernel/served_test.npk`

**Do** Programs control Wi-Fi through generic netlink (`nl80211`) and Bluetooth through sockets of the family `AF_BLUETOOTH`. Both are in Linux's kernel, but for us they are inside the driver process. So npkos needs a way that Linux doesn't have: a process with the right to it registers a netlink family or a socket family, and gets the messages that programs send, much like FUSE does for files.

This is npkos's only interface that isn't Linux's. Keep it small, describe it completely, and give it a name that says so: `/dev/npkos-serve`. The kernel adds who sent each message, translates numbers of interfaces between inside and outside, and passes descriptors only where that is meant. Answers are input from outside.

**Done when** a test process serves a small netlink family that `genl` can list and talk to, and a socket family with datagrams; it is killed, and its clients get an error, not silence.

**Must catch** a message that reaches a namespace of the network it doesn't belong to.

**State** open

### M13.11 Wi-Fi

**After** M13.9, M13.10, M11.17

**Files** the package of M13.8, `tests/machines/`

**Do** Linux's `cfg80211`, `mac80211` and the driver of the card run in the process, with firmware. The interface appears outside as `wlan0` with the attributes in `/sys` that programs use to recognize Wi-Fi (`phy80211`, `uevent` with `DEVTYPE=wlan`). `nl80211` is served through M13.10. The frames of the key exchange (`EAPOL`) pass through a packet socket on `wlan0`, in and out in order.

Begin with `mac80211_hwsim`, a driver for cards that don't exist: two processes, one access point with `hostapd`, one client. No hardware is needed, so CI can do it. Then `iwlwifi`, `ath11k`, `mt76`, `rtw89`, whichever cards are there.

**Done when** `wpa_supplicant`, `iwd` and `NetworkManager` connect with WPA2 and WPA3, unmodified; a day of use on a real laptop; sleeping and waking comes with [M18.5](18-real-machines.md).

**Must catch** the key that is set after the first encrypted frame arrives.

**State** open

### M13.12 Bluetooth

**After** M13.11, M13.6

**Files** the package of M13.8

**Do** Linux's Bluetooth core and `btusb` in a process, sockets of `AF_BLUETOOTH` (HCI with its management channel, L2CAP, RFCOMM, SCO, ISO) through M13.10, so that BlueZ's `bluetoothd` runs unchanged. Keyboards come back through `uhid`, sound goes from PipeWire through the sockets. The adapter is a USB device: the process gets it through `/dev/bus/usb`, not through VFIO.

Begin with `btvirt`, BlueZ's emulator.

**Done when** `bluetoothctl` pairs a real keyboard and headphones; the emulator's test runs in CI.

**Must catch** descriptors of sockets that stay when the process has ended.

**State** open

### M13.13 When a driver dies

**After** M13.8

**Files** `src/drivers/virtio/transport_process.npk`, the service of M13.9

**Do** A program that crashes is restarted. For a driver this means: npkos stops and resets the device, the interface stays with its name, addresses and routes, but without a link; requests to a disk wait; the service starts a new process, which serves the same virtio device again; what was on its way is sent again. After 5 crashes in a minute it stays off, and the log says so.

Linux can't do that. Show it: a video of a download that goes on while the driver is killed is worth more than a page of text.

**Done when** the driver is killed every 10 seconds for an hour during a download and a copy to a disk, and both end with the right content.

**Must catch** a write that is done twice, or lost, after the restart.

**State** open

### M13.14 Virtual machines on Intel

**After** M4.11, M6.17

**Files** `src/nucleus/vmx/*.npk`, `src/floor/x86_64/vmx.asm`, `src/files/kvm/{system,machine,processor}.npk`, `tests/linux/kvm.c`

**Read** Intel SDM volume 3C, "Virtual Machine Extensions"; [KVM's API](https://docs.kernel.org/virt/kvm/api.html)

**Do** `/dev/kvm`, version 12. Start with what a hundred lines of C need: a machine, a region of memory, one processor with its shared page, registers, `KVM_RUN`, and the exits for ports, memory without a backing, `hlt`, and shutdown.

The nucleus owns all of it: `VMXON`, the control structure of each virtual processor, entry and exit in the floor, a second level of page tables that shows only the program's own memory. Whatever a guest or its program asks for, it can't leave that. `cpuid` as the program sets it, MSRs by lists, exceptions and interrupts injected.

What has to be saved and brought back at each exit is the list where mistakes hide: `cr2`, the debug registers, `xcr0`, the MSRs for `syscall`, and vector registers.

**Done when** the example of [Using the KVM API](https://lwn.net/Articles/658511/) prints "4"; `kvm-unit-tests` runs with a list of expected failures, inside a Linux host with nested virtualization.

**Must catch** a page that the program gives back while the guest still has it.

**State** open

### M13.15 Virtual machines on AMD

**After** M13.14

**Files** `src/nucleus/svm/*.npk`, `src/floor/x86_64/svm.asm`

**Read** AMD's manual, volume 2, chapter 15, "Secure Virtual Machine"

**Do** The same trait with AMD's structures: the control block, nested page tables, ASIDs, and its own list of what the processor doesn't save. Encrypted guests (SEV) aren't planned.

**Done when** the tests of M13.14 pass on an AMD machine.

**Must catch** the global interrupt flag that is still off after an exit.

**State** open

### M13.16 What QEMU and Firecracker expect

**After** M13.14, M4.9

**Files** `src/files/kvm/*.npk`, `src/kernel/kvm/{apic,ioapic,pic,pit,clock}.npk`, `src/files/vhost_net.npk`

**Read** [KVM's API](https://docs.kernel.org/virt/kvm/api.html), completely

**Do** The 56 requests that QEMU uses, and those of Firecracker and cloud-hypervisor. Interrupt controllers in the kernel, routing, `irqfd` and `ioeventfd`, so that virtio in the guest needs no exit to the program; the timer; KVM's clock; a log of changed pages; saving and loading everything; several processors with kicks by signals; posted interrupts where the processor has them. A capability that npkos lacks is answered with 0.

Devices passed through join with M13.4. `/dev/vhost-net` and `/dev/vhost-vsock` make the network of guests fast.

**Done when** QEMU starts Debian with 4 processors in less than twice the time of Linux's KVM; Firecracker starts its example; a guest runs for a day; and npkos runs inside of npkos.

**Must catch** a guest's timer that is lost when its virtual processor moves.

**State** open

### M13.17 The rest of the devices

**After** M13.11

**Files** `research/`, `docs/`

**Do** Go through the classes of devices of ordinary computers and decide for each whether it comes natively, through a driver process, through a program with `libusb`, or not at all: printers and scanners (programs do it already), webcams ([M15.12](15-screen-and-sound.md)), card readers, fingerprint readers (`libfprint`), modems, Thunderbolt, TV cards, RAID controllers, network cards from 10 Gbit/s on (one processor of LKL isn't enough), sensors, special keys of laptops.

Write one card for each that is worth it, in the milestone where it belongs.

**Done when** the table is in this file, with the share of machines that need each class, and where the number comes from.

**Must catch** a class that nobody thought of: compare with the device classes in Linux's `modules.alias`.

**State** open
