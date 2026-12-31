# M13: Linux's drivers, unchanged

Everything for which nobody has written a native driver yet: Wi-Fi above all. Linux runs as a library in a process that owns one device, and gives it back to npkos through Linux's own interfaces. The same work gives npkos virtual machines.

**Ends with**: a laptop's Wi-Fi card works with Linux's driver in a process, `NetworkManager` configures it as usual, the process can be killed at any time and comes back within seconds. QEMU with KVM starts a Linux inside of npkos.

**Read first**: [the note with the measurements](../../research/2026-12-31-linux-drivers.md), decisions [D11](../decisions.md#d11-linuxs-drivers-run-in-processes-not-in-the-kernel) and [D12](../decisions.md#d12-graphics-cards-run-in-a-virtual-machine-at-first).

The cards are three groups. M13.1 to M13.7 are interfaces of Linux which others use, too: they can be written and tested without a driver from Linux. M13.8 to M13.13 and M13.17 are the drivers. M13.14 to M13.16, virtual machines, can wait until graphics cards need them ([M15.16](15-screen-and-sound.md)).

### M13.1 The device's own page tables: Intel

**After** M4.1, M4.2, M9.3, M9.4

**Files** `src/nucleus/iommu/{units,intel}.npk`, `src/formats/dmar.npk`, `tests/host/dmar.npk`

**Read** Intel's "Virtualization Technology for Directed I/O" specification, chapters 3, 6, 9, 10 and 11

**Do** `DMAR` names the units, which devices belong to which, and memory that the firmware's devices use (RMRR). This memory is mapped one to one for its device before translation begins, or the firmware's devices stop.

For each unit: root table, context entries, second-level page tables with 3, 4 or 5 levels, queued invalidation, faults with their own interrupt, then translation on.

A `Domain` is an address space for devices: `domain_new`, `enter(address, page, rights)`, `remove(range)`, `attach(device)`. Frames are given back only after the unit has confirmed that its memory of the old entries is gone. Some units don't look into the processor's caches: flush the lines after each change.

Remapping of interrupts, too, or a device could still send any vector. As long as it's off, the unit takes every interrupt for one in the old form, and once it's on, it refuses that form. So nothing can be changed over while it is in use. Switch it on at boot, after [M4.1](04-all-processors.md) has found the unit and before the first source is let through, and in the same place after sleep ([M18.6](18-real-machines.md)). From then on everything that sends an interrupt is written in the new form only: the I/O interrupt controllers, the timers, and each device with interrupts by message.

**Done when** QEMU's `intel-iommu` with `caching-mode=on` works; the `edu` device can reach exactly what it was given, and an access beyond it is in the log with the device's name.

**Must catch** a frame that is used again before the invalidation has finished; a source that is still written in the old form: its interrupts are refused, and the log has to name it.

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

**After** M12.3, M13.1

**Files** `src/nucleus/{dma,claim}.npk`, `src/kernel/processor.npk`

**Do** Each claimed device gets a domain of its own, and `DmaMemory`, `Lent` and `Pinned` return addresses in it. From now on the promise of [the architecture](../architecture.md#devices-and-drivers) is true: a driver or a device can't reach anything that it wasn't given.

- Entering and removing costs time. Compare three ways with NVMe and network at full speed: each time; keep pools of pages entered; remove late, in bundles, which leaves a short window. Choose the first that costs less than 10%, and write a decision.
- A virtio device that doesn't offer bit 33, `ACCESS_PLATFORM`, isn't behind the unit, whatever the firmware's tables say. It takes each address for a physical one, and would write somewhere else in memory. So it gets physical addresses, and the log says that it isn't confined. In QEMU the option is `iommu_platform`, and it is off by default. The tests run with both.
- `ATS` and `PRI` are off. Devices that can talk to each other without passing the unit form a group (access control services in bridges).
- `iommu=off` for broken machines, with a warning.

**Done when** all drivers work behind the unit; a driver changed on purpose to write to a wrong address is stopped and named, and npkos goes on.

**Must catch** a page that a device can still write after `take_back`.

**State** open

### M13.4 Devices for programs

**After** M7.13, M9.14, M13.3

**Files** `src/files/vfio/{group,device,container,iommufd}.npk`, `tests/linux/vfio.c`

**Read** Linux's [VFIO](https://docs.kernel.org/driver-api/vfio.html) and [iommufd](https://docs.kernel.org/userspace-api/iommufd.html) documents, `linux/vfio.h`

**Do** Binding a device to `vfio-pci` through `/sys` gives it to programs: `/dev/vfio/vfio`, `/dev/vfio/N`, and the newer `/dev/vfio/devices/vfioN` with `/dev/iommu`. The 12 requests that [the test](../../research/2026-12-31-linux-drivers.md#what-it-asks-of-the-kernel) used, reset, bus reset, and information about capabilities.

- **Who may have it.** Devices of one group ([M13.3](#m133-every-device-behind-it)) can reach each other. In `/sys`, each device has a link `iommu_group` to `/sys/kernel/iommu_groups/N`, and QEMU and the test find the number there. A group is given away only if the kernel drives none of its devices (`VFIO_GROUP_FLAGS_VIABLE`). A device for which the firmware keeps memory (RMRR) is never given away, except for graphics cards and USB controllers. Their firmware needs it only until a driver takes over, so the memory leaves the device's domain when a program gets it.
- **Registers.** The program maps them itself, but only whole pages that belong to this device alone and don't contain the table of the message interrupts. The answer about a region names these parts (`VFIO_REGION_INFO_CAP_SPARSE_MMAP`). All others are read and written through the descriptor, and the kernel looks at each access.
- **Configuration space** goes through the kernel, which protects the address registers and emulates what must not be changed.
- **Memory** that the device may reach is pinned ([M9.16](09-devices.md)) and counts as locked.
- **Interrupts** arrive as `eventfd`s.

When the program ends in any way: stop the device, reset it, take back the memory, in this order.

**Done when** the driver test in [research/linux-drivers/](../../research/linux-drivers/) runs on npkos with all five devices; DPDK's `testpmd` and SPDK work.

**Must catch** a program that ends while the device writes: the frames mustn't be used again before the reset; a second device in the group that the kernel still drives.

**State** open

### M13.5 Virtio devices from programs

**After** M7.10, M9.5, M11.2, M11.13

**Files** `src/files/vduse.npk`, `src/drivers/virtio/transport_process.npk`, `tests/linux/vduse.c`

**Read** Linux's [VDUSE document](https://docs.kernel.org/userspace-api/vduse.html), `linux/vduse.h`

**Do** `/dev/vduse/control` creates a device, `/dev/vduse/NAME` serves it: the process gets messages about the state, maps the queues and the memory, and is told through `eventfd`s. The rest of the system sees the device once it was attached with the netlink family `vdpa`, as `vdpa dev add name NAME mgmtdev vduse` does. On the other side npkos's own virtio drivers use it like any other device. So a process can offer a network interface or a disk, and nothing above notices.

The process may be hostile. The queue code of M9.5 already takes no answer on trust. Data is copied through a bounce area, so the process never sees a page that isn't meant for it. A process that doesn't answer in time breaks its own device only.

Small first step: the same network interface through TAP, as a comparison.

**Done when** the test on Linux and npkos serves an interface and a disk; `qemu-storage-daemon` exports an image this way; `iperf3` through it reaches 5 Gbit/s.

**Must catch** a process that changes the length in a descriptor after the kernel has checked it.

**State** open

### M13.6 Input from programs

**After** M12.8

**Files** `src/drivers/input/{uinput,uhid}.npk`, `tests/linux/uinput.c`

**Read** Linux's documents for [uinput](https://www.kernel.org/doc/Documentation/input/uinput.rst) and [uhid](https://docs.kernel.org/hid/uhid.html)

**Do** `/dev/uinput`: a program describes a device and sends events; force feedback and lights go the other way. Used by `libei`, `ydotool`, Steam and remote desktops. `/dev/uhid`: a program is the transport for HID reports; BlueZ and driver processes use it for keyboards and touchpads.

**Done when** `evemu-play` repeats recorded events, and the readers see the same as on Linux.

**Must catch** a device whose program ends while keys are pressed: they must be released.

**State** open

### M13.7 Disks from programs

**After** M7.26, M9.6, M11.13

**Files** `src/files/block/nbd.npk`, `src/linux/netlink/nbd.npk`

**Read** the [NBD protocol](https://github.com/NetworkBlockDevice/nbd/blob/master/doc/proto.md)

**Do** `/dev/nbd0`: requests go through a socket to a server, on this machine or another one; several sockets; timeouts; `ioctl`s and the netlink family. The simplest path for a disk controller in a driver process, and for `qemu-nbd` with its image formats. `ublk` needs `io_uring` and may follow [M16.9](16-performance.md).

**Done when** `qemu-nbd -c` mounts a `qcow2` image; the server is killed and the requests fail in time.

**Must catch** a server in a process that waits for memory which only the write to its own disk would free.

**State** open

### M13.8 The driver process

**After** M6.21, M13.4, M13.5, M13.6, M13.7

**Files** a package outside of the kernel: `linux-driver` with its build script, its patches and its source; `docs/`

**Do** One program, one device: Linux as a library ([LKL](https://github.com/lkl/linux)), with only the drivers it needs. It gets the device by a descriptor for VFIO, starts Linux, waits for the device to appear inside, and serves it outside: network by VDUSE, disks by VDUSE or NBD, input by `uhid` and `uinput`.

- It is developed **on Linux** first, where everything it needs exists. Then a difference on npkos is a bug of npkos.
- It runs without rights: no root, `seccomp`, no files, and namespaces of its own once [M14](14-containers.md) has them. Whoever starts it raises its limit for locked memory first (`RLIMIT_MEMLOCK`), or the device can't reach any.
- Check whether the pinned LKL still needs `__GFP_ZERO` ([experiment](../../research/2026-12-31-linux-drivers.md#linux-as-a-process), [LKL issue 662](https://github.com/lkl/linux/issues/662)). Send fixes upstream first. List each patch we carry and link to where it was sent.
- It is under the GPL, version 2, and is published with its complete source. It never becomes part of npkos's image without its license next to it. Its home is [npkos-linux-drivers](https://github.com/shaglama/npkos-linux-drivers).
- Measure how little memory is enough, and how long the start takes.

**Done when** `e1000e`, `igb`, `ahci` and `nvme` serve npkos in QEMU for a night under load, with the same program that works on Linux.

**Must catch** a driver that waits for an interrupt that came before it was ready.

**State** open

### M13.9 Which driver for which device

**After** M12.18, M13.8

**Files** `src/drivers/list.npk`, a small service outside of the kernel, `docs/`

**Read** the [linux-firmware](https://git.kernel.org/pub/scm/linux/kernel/git/firmware/linux-firmware.git/about/) repository's `WHENCE` file for the licenses

**Do** The order: native driver, else a driver process, else nothing, with a line in the log. The list of Linux's drivers comes from the `modules.alias` of the same build. Udev rules start the service for a device, and `driver_override` or a file decides otherwise.

The process has the folder with the devices' files ([M12.13](12-native-drivers.md)) read-only.

A table for users: numbers of the device, which way, tested or not, on which version. Count with public statistics of hardware how many devices have a way.

**Done when** a machine with a native disk, a native network card and a Wi-Fi card finds all three without settings.

**Must catch** a device that two sides want at the same moment.

**State** open

### M13.10 Parts of the kernel's interface served by a process

**After** M11.13, M13.5

**Files** `src/net/served.npk`, `docs/`, `tests/kernel/served_test.npk`

**Do** Programs control Wi-Fi through generic netlink (`nl80211`) and Bluetooth through sockets of the family `AF_BLUETOOTH`. Both are in Linux's kernel, but for us they are inside the driver process. So npkos needs a way that Linux doesn't have: a process with the right to it registers for a part, and gets what programs ask of it, much like FUSE does for files. There are three kinds: a netlink family with its groups, a socket family, and an interface that follows.

This is npkos's only interface that isn't Linux's. Keep it small, describe it completely, and give it a name that says so: `/dev/npkos-serve`.

- **An interface that follows** has a partner inside of the process. If a program sets it up or down, or changes its address, its MTU or its groups, the process gets a request with a number and answers it. The program's call waits for that, at most 5 seconds, and fails without an answer. No lock is held meanwhile, because the process may be making another interface. Requests for one interface go one after the other.
- The kernel says when a client's socket ends. Some things last only as long as the socket that asked for them, such as a connection made with `NL80211_ATTR_SOCKET_OWNER`.
- The kernel adds to each message who sent it, with which rights and from which namespace. It doesn't look inside. Interfaces have other numbers inside of the process than outside. Only the process knows where in a message such a number is, so it translates them.
- A socket family may have datagrams, or connections: `bind`, `listen`, `accept`, `connect`, `poll`, `shutdown`, options, and a limit for the data that waits.
- Descriptors pass only where that is meant. Answers are input from outside.

**Done when** a test process serves a small netlink family that `genl` can list and talk to, a socket family with datagrams and with connections, and an interface that follows; it is killed, and its clients get an error, not silence.

**Must catch** a message that reaches a namespace of the network it doesn't belong to.

**State** open

### M13.11 Wi-Fi

**After** M11.18, M13.9, M13.10

**Files** the package of M13.8, `tests/machines/`

**Do** Linux's `cfg80211`, `mac80211` and the driver of the card run in the process, with firmware. The interface appears outside as `wlan0` with the attributes in `/sys` that programs use to recognize Wi-Fi (`phy80211`, `uevent` with `DEVTYPE=wlan`). `nl80211` is served through M13.10.

- **Two interfaces that must agree.** Programs set `wlan0` up and down in npkos, and Linux has its own interface inside. So `wlan0` is an interface that follows: the program's call returns only when the one inside has changed, too. In the other direction go the state of the link, and interfaces that a program makes through `nl80211`.
- **Keys in the right order.** The last frame of the key exchange (`EAPOL`) must leave before the new key is set. The process offers to carry these frames over netlink, in one queue with the keys (`NL80211_EXT_FEATURE_CONTROL_PORT_OVER_NL80211`). For programs that send them through a packet socket, it sends all that waits at `wlan0` before it sets a key.
- **`/dev/rfkill`** with its class in `/sys`: the switches of the computer and of the user.

Begin with `mac80211_hwsim`, a driver for cards that don't exist: two processes, one access point with `hostapd`, one client. No hardware is needed, so CI can do it. Then `iwlwifi`, `ath11k`, `mt76`, `rtw89`, whichever cards are there.

**Done when** `wpa_supplicant`, `iwd` and `NetworkManager` connect with WPA2 and WPA3, unmodified; a day of use on a real laptop; sleeping and waking comes with [M18.18](18-real-machines.md).

**Must catch** the key that is set after the first encrypted frame arrives.

**State** open

### M13.12 Bluetooth

**After** M12.7, M13.6, M13.11

**Files** the package of M13.8

**Do** Linux's Bluetooth core and `btusb` in a process, sockets of `AF_BLUETOOTH` (HCI with its management channel, L2CAP, RFCOMM, SCO, ISO) through M13.10, so that BlueZ's `bluetoothd` runs unchanged. Keyboards come back through `uhid`, sound goes from PipeWire through the sockets.

The adapter is a USB device, and the USB controller belongs to npkos. But Linux has a driver for USB devices that are at another computer, `vhci_hcd`, with a [documented protocol](https://docs.kernel.org/usb/usbip_protocol.html). Our program is that other computer: it speaks this protocol to the Linux inside, and passes each transfer on through `/dev/bus/usb`. So Linux stays unchanged, and all of its drivers for USB devices work this way, also those for Wi-Fi sticks. [The experiment](../../research/2026-12-31-linux-drivers.md#devices-on-usb) has a list of the requests it takes. Speech needs one thing more: transfers at a fixed rate (isochronous).

Begin with `btvirt`, BlueZ's emulator.

**Done when** `bluetoothctl` pairs a real keyboard and headphones; a Wi-Fi stick works as in M13.11; the emulator's test runs in CI.

**Must catch** descriptors of sockets that stay when the process has ended; a transfer that is cancelled in the moment in which it completes.

**State** open

### M13.13 When a driver dies

**After** M13.9

**Files** `src/drivers/virtio/*.npk`, the package of M13.8, the service of M13.9

**Do** A program that crashes is restarted. For a driver this means: npkos stops and resets the device, the interface stays with its name, addresses and routes, but without a link; requests to a disk wait; the service starts a new process, which serves the same virtio device again; what was on its way is sent again. After 5 crashes in a minute it stays off, and the log says so. If the process serves the disk with the root, nothing can be read from there to start it anew. So everything that is needed stays in memory. The service keeps the program and the device's files in `memfd`s, and starts it from there. Both have locked their memory with `mlockall`: a page of theirs in swap could only come back through the disk that they serve.

The virtio drivers learn to stop and to begin again while the disk or the interface above them stays. [Sleep](18-real-machines.md) needs the same.

The process may answer a write only when the device has. So it opens the disk inside with `O_DIRECT`. If the write were only in the cache of the Linux inside, it would be gone with the process, and the next flush, which goes to the new one, would succeed all the same.

Nobody can know whether a write that got no answer has reached the disk. So it's sent again, and may happen twice. That does no harm if nothing newer for the same place came in between: new writes begin only when the repeated ones have their answers.

Linux can't do that. Show it: a video of a download that goes on while the driver is killed is worth more than a page of text.

**Done when** the driver is killed every 10 seconds for an hour during a download and a copy to a disk, and both end with the right content.

**Must catch** a write that was answered, and is gone when the driver is killed before the next flush; a repeated write that overtakes a newer one.

**State** open

### M13.14 Virtual machines on Intel

**After** M4.10, M6.18, M7.16

**Files** `src/nucleus/vmx/*.npk`, `src/floor/x86_64/vmx.asm`, `src/files/kvm/{system,machine,processor}.npk`, `tests/linux/kvm.c`

**Read** Intel SDM volume 3C, "Virtual Machine Extensions"; [KVM's API](https://docs.kernel.org/virt/kvm/api.html)

**Do** `/dev/kvm`, version 12. Start with what a hundred lines of C need: a machine, a region of memory, one processor with its shared page, registers, `KVM_RUN`, and the exits for ports, `hlt` and shutdown. Memory without a backing follows in [M13.18](#m1318-a-guests-instructions).

The nucleus owns all of it: `VMXON`, the control structure of each virtual processor, entry and exit in the floor. Whatever a guest or its program asks for, it reaches only what the program itself can reach. `cpuid` as the program sets it, exceptions and interrupts injected, and a list of the MSRs that a guest may touch: any other leads to an exit.

- **The second level of page tables** repeats entries of the program's address space: memory, and registers of devices that it got through M13.4, with their kind of caching. So the space says so before it takes away or changes an entry: `munmap`, `mprotect`, `fork`, swapping. The rest is as with the root tables of programs ([M4.5](04-all-processors.md)): a set of the processors that run the guest right now, and a generation. Before each entry a processor puts itself into the set, reads the generation, and does `INVEPT` if it isn't the one it saw last. One that ran the guest earlier may still have old entries, and this way never uses them. A processor remembers a guest by a number that no other one ever gets, not by the address of its tables.
- **A control structure is loaded on one processor.** When its thread moves, the old processor does `VMCLEAR` first.
- **What an exit doesn't bring back** is where mistakes hide: `cr2`, the debug registers, `xcr0`, `PKRU`, vector registers, the MSRs for `syscall`, `TSC_AUX`, and `KERNEL_GS_BASE`. With a guest's value there, the next `swapgs` gives the kernel a stack limit that the guest chose. The limits of the descriptor tables are `0xFFFF` after each exit: load them again.
- **Real mode.** Guests start in it, and the processor runs it only if it has "unrestricted guest". Those without it, from before 2010, are refused.

**Done when** the example of [Using the KVM API](https://lwn.net/Articles/658511/) prints "4"; `kvm-unit-tests` runs with a list of expected failures, inside a Linux host with nested virtualization.

**Must catch** a page that the program gives back while the guest still has it, also when the guest then comes back to a processor that it had left; a guest that writes `KERNEL_GS_BASE`.

**State** open

### M13.15 Virtual machines on AMD

**After** M13.14

**Files** `src/nucleus/svm/*.npk`, `src/floor/x86_64/svm.asm`

**Read** AMD's manual, volume 2, chapter 15, "Secure Virtual Machine"

**Do** The same trait with AMD's structures: the control block, nested page tables, ASIDs, and its own list of what the processor doesn't save: `VMSAVE` and `VMLOAD` do `FS`, `GS`, `TR`, `LDTR`, `KERNEL_GS_BASE` and the MSRs for `syscall`, all others are up to us. Encrypted guests (SEV) are [for later](../later.md#memory-and-processes).

**Done when** the tests of M13.14 pass on an AMD machine.

**Must catch** the global interrupt flag that is still off after an exit.

**State** open

### M13.16 What QEMU and Firecracker expect

**After** M4.8, M7.13, M9.13, M11.14, M13.4, M13.14, M13.18

**Files** `src/files/kvm/*.npk`, `src/kernel/kvm/{apic,ioapic,pic,pit,clock}.npk`, `src/files/vhost_net.npk`

**Read** [KVM's API](https://docs.kernel.org/virt/kvm/api.html), completely

**Do** The 56 requests that QEMU uses, and those of Firecracker and cloud-hypervisor. Interrupt controllers in the kernel, routing, `irqfd` and `ioeventfd`, so that virtio in the guest needs no exit to the program; the timer; KVM's clock; a log of changed pages; saving and loading everything; several processors with kicks by signals; posted interrupts where the processor has them. A capability that npkos lacks is answered with 0.

Three flaws of processors are also about guests, and [M17.4](17-security.md) leaves that part to this card. With "iTLB multihit" a guest can stop the whole machine through a large executable page of the second level: cut such a page into small ones when code runs in it. With L1TF the first cache is emptied before a guest is entered. Against VMSCAPE there is a barrier on the way from a guest to its program.

Devices passed through join with M13.4. `/dev/vhost-net` and `/dev/vhost-vsock` make the network of guests fast.

**Done when** QEMU starts Debian with 4 processors in less than twice the time of Linux's KVM; Firecracker starts its example; a guest runs for a day; and npkos runs inside of npkos.

**Must catch** a guest's timer that is lost when its virtual processor moves.

**State** open

### M13.17 The rest of the devices

**After** M13.11

**Files** `research/`, `docs/`

**Do** Go through the classes of devices of ordinary computers and decide for each whether it comes natively, through a driver process, through a program with `libusb`, or not at all: printers and scanners (programs do it already), webcams ([M15.14](15-screen-and-sound.md)), card readers, fingerprint readers (`libfprint`), modems, Thunderbolt, TV cards, remote controls (`lirc`), FireWire, tapes, floppy disks, sensors, special keys of laptops.

Servers have devices of their own: network cards from 10 Gbit/s on, for which one processor of Linux as a library isn't enough; RAID controllers; the small computer that watches over the machine (IPMI); memory on the bus (CXL). Either one family of network cards gets a native driver, or 1.0 says plainly that its servers are virtual machines.

Write one card for each class that is worth it, in the milestone where it belongs.

**Done when** the table is in this file, with the share of machines that need each class, and where the number comes from.

**Must catch** a class that nobody thought of: compare with the device classes in Linux's `modules.alias`.

**State** open

### M13.18 A guest's instructions

**After** M13.14

**Files** `src/formats/x86_instruction.npk`, `src/files/kvm/instruction.npk`, `tests/host/x86_instruction.npk`

**Read** Intel SDM volume 2, chapter 2, "Instruction Format", and appendix A, "Opcode Map"; [KVM's API](https://docs.kernel.org/virt/kvm/api.html) on `KVM_EXIT_MMIO`

**Do** When a guest touches memory without a backing, such as the registers of a device that QEMU plays, the processor names the address and whether it was a read or a write. But the program wants to know the bytes as well, and how many. So the kernel reads the guest's instruction and carries it out.

- The decoder is pure: up to 15 bytes and the mode (16, 32 or 64 bits) go in; the operation, its operands and the length come out. It gets a fuzzer.
- Carried out are all forms of `mov`, `movzx`, `movsx`, `xchg` and `cmpxchg`, simple arithmetic and `test` with memory, `movs`, `stos`, `lods`, `ins` and `outs` with `rep`, and moves of vector registers of 16 and 32 bytes.
- The bytes come from the guest's memory through its own page tables, with its rights. If they aren't there, the guest gets the page fault. An instruction can lie across two pages.
- A read is finished with the next `KVM_RUN`, when the program has put the answer into the shared page.
- Everything else ends in `KVM_EXIT_INTERNAL_ERROR` with the bytes of the instruction, never in a guess.

**Done when** the length agrees with `llvm-objdump` for 100,000 instructions that `llvm-mc` made; each instruction on the list, run once by the processor and once by our function, leaves the same registers, flags and memory in a host test; the part about it in `kvm-unit-tests` has a list of expected failures; an hour of fuzzing.

**Must catch** an instruction that another processor of the guest changes while it is read; one with so many prefixes that it is longer than 15 bytes.

**State** open
