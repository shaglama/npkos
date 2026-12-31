# Linux's drivers without Linux underneath

**Question.** A new kernel has hardly any drivers. Can npkos use Linux's until it has its own?

**Answer.** Yes, but not by loading Linux's modules. Linux can be built as a library and run as an ordinary process that drives one device through VFIO, Linux's own interface for drivers outside of the kernel. Five drivers for PCI devices ran this way without a change: NVMe, AHCI, xHCI with USB storage, igb and e1000e. A single USB device can go into such a process, too, while its controller stays with the kernel. The process needs nothing from the kernel that npkos doesn't want to have anyway. Graphics cards need a whole Linux, in a small virtual machine.

Tried on 2026-12-31 with [LKL](https://github.com/lkl/linux) at commit `81e4bf92d7b9`, which is Linux 6.18, in a virtual machine with QEMU 10.2.1 and an emulated VT-d. The test and its scripts are in [linux-drivers/](linux-drivers/).

## Why not load the modules

A module is compiled for one kernel: the layout of Linux's structures, its inline functions and its configuration are all inside. Linux promises none of them to anybody. A kernel that wants to load `e1000e.ko` has to look like that one build of Linux from the inside.

This many functions and variables a module takes from the kernel, counted in the 6,900 modules of Ubuntu's 7.0.0-56:

| | The module alone | With the modules it needs |
| :--- | --: | --: |
| `ahci` | 94 | 147 |
| `nvme` | 179 | 446 |
| `r8169` | 194 | 278 |
| `e1000e` | 205 | 205 |
| `snd-hda-intel` | 151 | 569 |
| `iwlwifi` | 257 | 373 |
| `ath11k` | 285 | 654 |
| `amdgpu` | 1,143 | 1,363 |
| `i915` | 1,253 | 1,454 |
| all of them | 24,002 | |

Three more reasons:

- **Safety.** A module can write anywhere in the kernel. All that Nitpick's checks prove about npkos would hold only as long as no module is loaded.
- **It never ends.** The next Linux changes these functions, and all this work starts again.
- **The license.** Every one of these modules declares the GPL, a few of them together with another license. Loaded into npkos they would become part of it. A process of its own stays apart.

## Linux as a process

LKL is Linux with a processor architecture called `lkl`, whose "hardware" is a few dozen functions of an ordinary program. VFIO lets a program use a PCI device: it maps the device's registers, gets its interrupts through `eventfd`, and tells the IOMMU which memory the device may touch. LKL has a small backend that puts the two together, and since June 2026 it knows MSI and MSI-X.

The test gives up root first. Then it starts Linux in its own process, with one device, and uses that device through Linux's own system calls:

| Device in QEMU | Linux's driver | What it did | Runs that finished |
| :--- | :--- | :--- | --: |
| NVMe disk | `nvme` | read 64 MiB, the checksum was right | 8 of 8 |
| SATA disk | `ahci` | the same | 8 of 8 |
| USB stick on an xHCI controller | `xhci`, `usb-storage` | the same | 8 of 8 |
| Intel 82576 network card | `igb` | 2,000 blocks of 4 KiB to an echo service and back over TCP | 8 of 8 |
| Intel 82574L network card | `e1000e` | the same | 8 of 8 |

**This needed one word changed in LKL.** Linux promises its drivers that `dma_alloc_coherent` returns zeroed memory, and LKL's `lkl_dma_alloc` in `arch/lkl/drivers/pci.c` returns pages as it finds them. So a driver sometimes found leftovers in its queues and waited forever: NVMe finished only 1 of 6 runs, and `e1000e` got stuck in an earlier build, probably for the same reason. With `gfp | __GFP_ZERO` in the call of `alloc_pages`, all 40 runs finished. The setup and the results are in [LKL issue 662](https://github.com/lkl/linux/issues/662).

The guest's own drivers took about as long as the ones in a process: between 0.1 and 1.3 seconds for the disks, between 1.6 and 3 seconds for the network. The machine was busy and the devices were emulated, so this says only that nothing is terribly slow. (There is no comparison for AHCI. The guest's own driver made QEMU itself stop with a failed assertion.)

LKL also built `igc`, `ixgbe`, `r8169`, `snd-hda-intel`, `iwlwifi`, `ath11k` and `btusb`. Nobody has run them, for want of the hardware.

### What it asks of the kernel

`strace` saw 39 different system calls in a run with `igb`. Three of them are the test giving up root. The other 36 are what any program with threads and timers uses: `mmap`, `futex`, `clone3`, `timer_settime`, `rt_sigtimedwait`, `poll`, `eventfd2`, `pread64` and so on. Then there are 12 requests of VFIO:

`GET_API_VERSION`, `CHECK_EXTENSION`, `GROUP_GET_STATUS`, `GROUP_SET_CONTAINER`, `SET_IOMMU`, `IOMMU_GET_INFO`, `IOMMU_MAP_DMA`, `GROUP_GET_DEVICE_FD`, `DEVICE_GET_INFO`, `DEVICE_GET_REGION_INFO`, `DEVICE_GET_IRQ_INFO` and `DEVICE_SET_IRQS`.

So the kernel's share is a driver for the IOMMU and VFIO itself. VFIO is worth having in any case: QEMU, DPDK and SPDK use it, too.

### Devices on USB

Bluetooth and many Wi-Fi cards are USB devices, and the controller they hang on also has the keyboard. So it can't be given away. But Linux has a driver for USB devices that are plugged into another computer, `vhci_hcd`, and its [protocol](https://docs.kernel.org/usb/usbip_protocol.html) is documented. [usb-bridge.c](linux-drivers/usb-bridge.c) plays the other computer, in 250 lines: it speaks this protocol to the Linux in its own process, over a socket inside of the library, and passes every transfer on through `/dev/bus/usb`. The Linux inside is unchanged.

The same test, with a virtual machine that keeps its xHCI controller, and a process without root that may open one file:

| Device in QEMU | Linux's driver | What it did | Runs that finished |
| :--- | :--- | :--- | --: |
| USB stick | `usb-storage` | read 64 MiB in 0.36 to 0.73 seconds with 263 transfers, the checksum was right | 9 of 9 |
| USB network adapter | `cdc_ether` | 2,000 blocks of 4 KiB to an echo service and back in 14 to 17 seconds, with about 18,500 transfers | 9 of 9 |

The network adapter works at 12 Mbit/s, so its test can't be much faster than that.

The process needs `/dev/bus/usb` with these requests: `GET_SPEED`, `CLAIMINTERFACE`, `RELEASEINTERFACE`, `IOCTL` (to take the device from its driver), `SETCONFIGURATION`, `SETINTERFACE`, `CLEAR_HALT`, `SUBMITURB`, `REAPURB`, and `DISCARDURB` to cancel. Programs with `libusb` use the same ones.

Not tried: a transfer that is cancelled (none was), transfers at a fixed rate, which Bluetooth needs for speech and which the bridge doesn't have yet, and real devices.

### The other end

The disk or network card has to come back to the kernel, so that all programs can use it. Linux has interfaces for this as well, which means that such a driver process can be written and tested on Linux before npkos runs it:

| | Linux's interface |
| :--- | :--- |
| Network cards and disks | VDUSE: a process offers a virtio device to the kernel, over shared queues |
| Network cards, simpler | `/dev/net/tun` |
| Disks, simpler | the network block device, `/dev/nbd0`, over a socket |
| Keyboards, mice, touchscreens | uinput and uhid |
| File systems | FUSE |
| Anything with a device file | CUSE |

### Limits

- **One processor.** LKL has no support for more. That is enough for Wi-Fi, a sound card or a disk controller, and not for 100 Gbit/s.
- **An IOMMU is necessary.** Without one, the device could write anywhere, and the process would be as dangerous as a module. Some machines also put several devices into one group that can only be given away together.
- **Memory.** The test gave Linux 256 MiB, and its program has 18 MB. Nobody has tried how little is enough.
- **No page tables.** By default LKL has none, and then Linux won't build its big graphics drivers.
- **Not tried yet**: real devices, sleep, firmware files, a device that is pulled out.

## Graphics cards

Drivers for graphics cards are different. They want page tables, share memory with programs, and have hundreds of requests that Mesa and Vulkan drivers call directly. `amdgpu`'s code alone is 11.5 MiB.

They fit into a small virtual machine that runs a normal Linux, gets the card through the same VFIO, and offers it to the outside as a virtio-gpu device. Mesa already has such a mode, called native contexts: the real user-space driver runs in the program, and only its requests travel to the machine that has the card. For this npkos has to be able to run virtual machines, with Linux's interface for them, `/dev/kvm`. QEMU needs 56 of its requests to start a Linux.

The screen itself doesn't wait for that. The firmware's framebuffer and a virtual machine's virtio-gpu can have drivers in Nitpick early.

## What follows for the plan

1. **Native drivers come first where a published standard covers a whole class of devices**: NVMe, AHCI, xHCI with the USB classes, HD Audio, and virtio. After them come network cards whose manuals are public.
2. **Everything else runs as Linux's own driver, in a process of its own**: one device, one process, one IOMMU domain. Wi-Fi is the most important one. USB devices come through `/dev/bus/usb` and need no IOMMU.
3. **Graphics cards run in a virtual machine**, until there are native drivers.
4. **npkos doesn't load Linux's modules.**

A native driver can replace any of these one at a time, and nothing above it notices.
