# M12: Real hardware, with drivers in Nitpick

npkos starts on ordinary computers and uses what most of them have. The drivers are for classes of devices with a public standard, so that one driver serves the devices of all makers: disks, USB, and the most common network cards. Then the devices that only exist in clouds and other hypervisors.

**Ends with**: a USB stick with npkos starts a PC, which then uses its screen, disk, keyboard, mouse, USB sticks and wired network with native drivers. The same system starts at two large clouds, in Hyper-V, in VMware and in VirtualBox.

**Read first**: [Devices and drivers](../architecture.md#devices-and-drivers) and all of [M9](09-devices.md). The manual that a card names is the source. FreeBSD's and OpenBSD's drivers may be read to find out about broken hardware; name them in the file, and keep their notice if the code follows them closely.

Use QEMU where it models the device. Record the exact model and test unsupported features with a simulated peer and then on [real devices](#m1218-on-real-devices). A driver must tolerate removal during any operation. All ones can be a legal register value. Check the device's rules and the bus state before declaring it gone. Stop submissions, drain handlers and finish each request once. Keep every DMA owner until the nucleus can prove that the device has stopped or can no longer reach the memory.

### M12.1 Started by the firmware

**After** M1.12, M2.7, M4.1

**Files** `src/floor/x86_64/efi_start.asm`, `src/formats/{pe,boot_params}.npk`, `src/nucleus/boot.npk`, `scripts/{build.sh,make-image.py}`

**Read** the UEFI specification, chapters 2, 4, 7 and 12; Linux's [boot protocol](https://docs.kernel.org/arch/x86/boot.html), which is a public interface

**Do** Boot loaders know how to start a Linux: `bzImage` with its header, and, for UEFI, a PE file with an entry point. If npkos looks like that, then GRUB, systemd-boot, the firmware itself and QEMU's `-kernel` can start it, with an initramfs and a command line.

- A PE file with the sections `.text`, `.data`, `.reloc` and `.sbat`, whose code gets the memory map, the screen's framebuffer, the ACPI address and the files (`LoadFile2` with Linux's GUID for the initramfs), leaves the boot services, and goes on in long mode. The firmware loads it anywhere, so this code runs from any address, and moves the kernel to where the memory map has room for it. This part is assembly plus Nitpick with the calling convention of UEFI, if `npkc` can do it; else a small loader of its own.
- The header at `0x1f1` for machines without UEFI. The file has two parts, one for 16-bit code and the kernel itself, and three entries. GRUB on an old BIOS jumps to the first byte of the second part in 32-bit mode; a loader in 64-bit mode jumps to `0x200` bytes behind that. The third is at `0x200` in the first part, in 16-bit mode, for loaders that let the kernel ask the BIOS itself. It gets the memory map and goes on in 32 bits, or says on the screen that this way isn't supported.
- PVH stays for QEMU: `-kernel` takes it if the file is an ELF with the right note.

All ways end in the same start data, a value that `src/formats/` makes and tests.

**Done when** QEMU starts npkos in each of these ways: by OVMF alone, systemd-boot, GRUB with UEFI and with SeaBIOS, and `-kernel`; a small loader of the test jumps to each of the three entries; the start data are the same but for what the ways can't know; real maps of memory from five computers (`/sys/firmware/memmap`) pass the test of [M2.1](02-memory.md).

**Must catch** a memory map that has changed between asking and leaving: ask again.

**State** open

### M12.2 Text on the firmware's picture

**After** M9.10, M12.1

**Files** `src/drivers/screen/framebuffer.npk`, `src/kernel/panic.npk`, `tests/boot/cases.toml`, `tests/machines/`

**Read** the UEFI specification, "Graphics Output Protocol"

**Do** Real computers have no serial port. What they have is a picture that the firmware leaves in memory: its address, width, height, the length of a line, and the order of the colours. [M12.1](#m121-started-by-the-firmware) finds them, whichever way npkos was started.

- Check the numbers: a line isn't shorter than its pixels, and the whole picture lies outside of ordinary memory. Map it write-combining.
- The text console of [M9.10](09-devices.md) draws there. It keeps a copy in ordinary memory, because reading from the screen is very slow. On screens with more than 2,560 pixels in a line, letters are twice as large.
- The panic report goes there, without a lock.
- The log is shown from the moment when the final address space is in use. So a machine that stops early shows why.

The size can't be changed. That takes a driver for the graphics card ([M15.18](15-screen-and-sound.md)).

**Done when** the log appears in QEMU with OVMF in three sizes and both orders of colours, compared with stored pictures in CI; npkos starts from a USB stick with GRUB on three real computers, and a photo of each screen is in `tests/machines/`.

**Must catch** a picture whose lines are longer than its width: the text leans to one side.

**State** open

### M12.3 NVMe

**After** M9.4, M9.6

**Files** `src/drivers/nvme/*.npk`, `src/formats/nvme.npk`, `tests/host/nvme.npk`

**Read** the [NVM Express base specification](https://nvmexpress.org/specifications/), chapters on controller properties, queues and the identify command; the PCIe transport specification

**Do** Reset the controller (`CC.EN` 0, wait for `CSTS.RDY` 0 within the time that `CAP.TO` names), the admin queue, enable, identify the controller and its namespaces, as many queues as processors, each with its vector. Entries of 64 bytes to submit and 16 to complete, with a phase bit; doorbells at `0x1000`. Pages in two pointers and lists (PRP). Read, write, flush, discard (dataset management), write zeros, FUA; limits from `MDTS`.

Errors: a command without an answer after 30 seconds is aborted, then the controller is reset, and its requests are started again or fail. Shutdown before power goes (`CC.SHN`). Temperature and health for `nvme-cli` through the admin `ioctl`s, which only a user with rights may use, and only for commands on a list.

**Done when** `fio` verifies for 10 minutes in QEMU; reading in random order with 32 on their way costs less than twice Linux's time; `nvme list` and `smart-log` work.

**Must catch** a completion with a number that nobody waits for.

**State** open

### M12.4 SATA

**After** M12.3

**Files** `src/drivers/ahci/*.npk`, `src/formats/ata.npk`, `tests/host/ata.npk`

**Read** "Serial ATA AHCI 1.3.1 Specification" from Intel; the ATA command set, ACS-3

**Do** Take the controller over from the firmware, find ports with a device, spin up, identify. Command lists of 32, frames, tables of memory. Native command queuing, 48-bit addresses, flush, `DATA SET MANAGEMENT` for discard, FUA. Errors: read the log page 10h, start the port again, slow down from 6 to 3 Gbit/s if it keeps happening. Disks that come and go. CD drives through packets come with M12.5.

**Done when** `fio` verifies in QEMU with 1 and 32 commands at once; pulling a disk out in QEMU's monitor fails its requests and nothing else.

**Must catch** a port that is started before its engine has stopped.

**State** open

### M12.5 SCSI

**After** M9.7, M12.4

**Files** `src/drivers/scsi/{core,disk,cd,generic}.npk`, `src/drivers/virtio/scsi.npk`, `src/formats/scsi.npk`, `tests/host/scsi.npk`

**Read** the virtio standard, 5.6; the SCSI commands in Seagate's freely available "SCSI Commands Reference Manual"

**Do** USB sticks, CD drives and the disks of many clouds speak SCSI. Find units (`REPORT LUNS`, `INQUIRY`), size and block size, read and write with 10, 16 and 32 bytes, flush, unmap, sense data and what to do for each kind. `sda`, `sr0`, and `SG_IO` on both and on `/dev/sg0`, with a list of the commands that users without rights may send.

First through `virtio-scsi`, then `ahci` for CD drives.

**Done when** `fio` verifies on `virtio-scsi`; `sg_inq`, `sdparm` and `smartctl` work; a CD in QEMU gives the same bytes as its image, on `virtio-scsi` and on `ahci`, also after the image was changed in the monitor.

**Must catch** sense data that says "again", handled as an error.

**State** open

### M12.6 The USB controller

**After** M9.4

**Files** `src/drivers/usb/xhci/*.npk`, `tests/host/xhci_ring.npk`

**Read** Intel's "eXtensible Host Controller Interface for USB", 1.2

**Do** Registers for capabilities, operation, runtime and doorbells; take over from the firmware; scratch pages; rings of entries of 16 bytes with a cycle bit, for commands, events and each endpoint; contexts of 32 or 64 bytes; ports for USB 2 and 3 and how they pair. Commands: enable a slot, address, configure, evaluate, reset, stop. Transfers of the four kinds, large ones in chains, streams for UASP. Interrupts are held back by 40 µs.

The older controllers (EHCI and before) are [for later](../later.md#devices): machines since about 2015 don't need them.

**Done when** in QEMU a device on each port gets an address and answers with its descriptor, 10,000 times plugged in and out by a script.

**Must catch** an event for a transfer that has been taken back.

**State** open

### M12.7 USB devices and hubs

**After** M9.14, M12.6

**Files** `src/drivers/usb/{core,hub,files}.npk`, `src/formats/usb.npk`, `tests/host/usb.npk`, `tests/data/usb/`

**Read** USB 2.0, chapters 8, 9 and 11; USB 3.2, chapter 10

**Do** Reset, address, descriptors, choose a configuration, find a driver for each interface. The descriptors come from the device, which can be an attack in a plug: every length is checked, nothing nests deeper than 6. Hubs with up to 5 between, power, overcurrent, devices that need a second try, languages of texts, sleep of unused devices off at first.

`/dev/bus/usb/BBB/DDD` with its `ioctl`s, so that `libusb` works, and with it scanners, phones, programmers and printers.

**Done when** `lsusb -t -v` agrees with a Linux guest that has the same devices; the parser survives an hour of fuzzing and the descriptors of 100 real devices; `usbredir` passes a real device through.

**Must catch** a descriptor of length 0.

**State** open

### M12.8 Keyboards, mice and game controllers

**After** M9.11, M12.7

**Files** `src/drivers/usb/hid.npk`, `src/drivers/input/hid.npk`, `src/formats/hid.npk`, `tests/host/hid.npk`, `tests/data/hid/`

**Read** "Device Class Definition for HID 1.11", and the "HID Usage Tables" from usb.org

**Do** The description of the reports is a small language: items that push, pop and repeat. Turn it into a list of fields (where, how many bits, which use, which range), with limits for each number. Fields become events of [M9.11](09-devices.md): keys, buttons, axes, wheels with high resolution, several fingers on touch devices, and lights in the other direction. `/dev/hidraw0`.

The parser is separate from USB, because Bluetooth, I²C and `uhid` use it as well.

**Done when** 50 descriptions of real devices give the same capabilities as on Linux (`evtest`); keyboard, mouse and tablet of QEMU work; an hour of fuzzing.

**Must catch** a field that is said to have 2³¹ bits.

**State** open

### M12.9 USB sticks and disks

**After** M12.5, M12.7

**Files** `src/drivers/usb/{storage,uas}.npk`

**Read** "USB Mass Storage Class Bulk-Only Transport", 1.0; "USB Attached SCSI", from usb.org and T10

**Do** The simple protocol: a wrapper of 31 bytes, the data, a status of 13 bytes, with its rules for resets, which many sticks get wrong. Then UASP with streams. Both are carriers for M12.5. When the stick is pulled out while mounted, its requests fail, and the file system says so once.

**Done when** `fio` verifies on both of QEMU's devices, and on three real sticks by pass-through; pulling out at any time does no harm.

**Must catch** a status with the number of another command.

**State** open

### M12.10 Network and serial ports over USB

**After** M11.18, M12.7

**Files** `src/drivers/usb/{cdc_net,cdc_serial,serial_chips}.npk`

**Read** the CDC specifications for ECM, NCM and ACM from usb.org; Microsoft's RNDIS documentation

**Do** Network: ECM, NCM, and RNDIS for phones. So an unsupported laptop gets a network through a cheap adapter or a phone. Serial: ACM for modems and boards, and the common chips FTDI, CP210x, CH340 and PL2303 as `ttyUSB0`, with speeds, control lines and breaks.

**Done when** QEMU's `usb-net` and `usb-serial` work; a real phone shares its connection; an Arduino can be programmed.

**Must catch** a frame in an NCM block whose offset lies outside.

**State** open

### M12.11 PS/2

**After** M4.2, M9.11

**Files** `src/drivers/input/i8042.npk`, `src/drivers/input/{ps2_keyboard,ps2_mouse}.npk`

**Do** Ports `0x60` and `0x64`, both channels, tests, translation off if possible, set 2 of the key codes with `e0` and `e1`. Mice with wheel and five buttons; touchpads in their simple mode as a mouse. Laptops still have their keyboard here. The controller also restarts a machine.

The key combination for the functions of [M3.34](03-threads-and-time.md#m334-panic-restart-and-diagnostic-snapshots) works from here on.

**Done when** QEMU's default keyboard and mouse work without virtio and USB; a script sends every key.

**Must catch** a byte that is lost between two parts of a key: the state must recover.

**State** open

### M12.12 Network cards from Intel

**After** M9.4, M11.20

**Files** `src/drivers/net/intel/{e1000e,igb,igc}.npk`

**Read** Intel's data sheets for the 82574, 82576, I210 and I225/I226

**Do** The three families that desktops, laptops and small servers have. They resemble each other: registers, rings of descriptors, the management of the physical layer, address from the EEPROM. Reset, link and its speed, receive and send with checksums and segments, several queues, statistics, `ethtool`, groups. Wake on LAN and sleeping links with [M18.6](18-real-machines.md).

Put what they share into one module, as pure functions over the layout of descriptors.

**Done when** all three work in QEMU (`e1000e`, `igb`; `igc` on real hardware) with `iperf3` for an hour in both directions; the link goes down and up again.

**Must catch** a ring that is full and overwrites a descriptor in use.

**State** open

### M12.13 Files for devices

**After** M7.19, M9.2, M10.9

**Files** `src/kernel/device_files.npk`, `src/linux/settings.npk`, `tests/linux/device_files.c`

**Read** Linux's description of the [search path](https://docs.kernel.org/driver-api/firmware/fw_search_path.html)

**Do** Many devices are computers of their own and get their program from the driver at each start. Distributions ship these files, and their names are fixed: `rtl_nic/rtl8125b-2.fw`. A driver asks `device_file(name)` and gets the contents or an error.

- Look into the folder from `firmware_class.path=`, then `updates/6.18.0-npkos`, `updates`, `6.18.0-npkos` below `/lib/firmware`, and `/lib/firmware` itself. A file can be packed: `.zst`, `.xz`.
- A driver can start before the root is there. Then the archive in memory is asked first, and whoever doesn't find a file there is asked again after the root was mounted.
- A name never has `..` in it, and a file has at most 128 MiB. Its contents are input from outside for the kernel, but the device trusts them. So only user 0 may be able to write these folders: say so in the log if that isn't true.
- If a file is missing, the log names it once, with the package that has it, if that is known.

Processes that drive a device get their files in the same way ([M13.9](13-linux-drivers.md)).

**Done when** a driver of the test gets files from each place in the right order, plain and packed; one that asks early gets its file from the root.

**Must catch** a name that a device has sent, with `..` in it.

**State** open

### M12.14 Network cards from Realtek

**After** M12.12, M12.13

**Files** `src/drivers/net/realtek.npk`

**Read** the data sheet of the RTL8111B/8168B; FreeBSD's `re` and OpenBSD's `rge` drivers, both under the BSD license, for the many versions

**Do** The most common chips on cheap mainboards: RTL8111/8168 with 1 Gbit/s and RTL8125 with 2.5. There is no complete manual, so this driver follows the BSD ones, and says so with their notices. Recognize versions by the register for the configuration; those that need a file ask for it ([M12.13](#m1213-files-for-devices)) and run without it if possible.

QEMU has none of them: develop on real hardware by VFIO.

**Done when** two real cards of different versions run `iperf3` for an hour.

**Must catch** a version that isn't known: refuse it, and name it in the log.

**State** open

### M12.15 Memory cards

**After** M9.4, M9.6

**Files** `src/drivers/sd/*.npk`

**Read** the "SD Host Controller Simplified Specification" and the "Physical Layer Simplified Specification" from the SD Association

**Do** Cards in laptops and the built-in memory (eMMC) of cheap ones: find the voltage, the relative address, the bus width, the speeds up to UHS-I and HS400 with tuning, transfers with ADMA2, cards that come and go. `mmcblk0`.

**Done when** QEMU's `sdhci-pci` verifies with `fio`; a real reader in a laptop works.

**Must catch** a card that is removed while tuning.

**State** open

### M12.16 The small things of a PC

**After** M4.8, M9.14

**Files** `src/drivers/{rtc,watchdog,sensors}.npk`

**Read** the MC146818 data sheet; Intel's chipset manuals for the TCO timer; `rtc(4)`; Linux's [watchdog interface](https://docs.kernel.org/watchdog/watchdog-api.html)

**Do** `/dev/rtc0` with alarms, so that `hwclock` and sleeping until a time work. `/dev/watchdog` for the timer in Intel's chipsets and QEMU's `i6300esb`, plus one in software. Temperatures of processors (`coretemp`, `k10temp`) and the common chips on mainboards in `/sys/class/hwmon`. The speaker, for a beep.

In a virtual machine, `/dev/ptp0` shows the host's clock, from KVM (its call that reads both clocks at once) or from virtio's clock device. `chrony` keeps the time with it, much better than over the network.

**Done when** `hwclock`, `sensors` and `wdctl` work; `chrony` follows `/dev/ptp0` in QEMU to within 100 µs; a machine whose program stops feeding the watchdog restarts.

**Must catch** a watchdog that is closed without the letter `V` and stops.

**State** open

### M12.17 An image that starts

**After** M8.9, M11.18, M12.2, M12.8, M12.9, M12.11

**Files** `scripts/make-image.py`, `images/live.toml`, `docs/`

**Read** the [Boot Loader Specification](https://uapi-group.org/specifications/specs/boot_loader_specification/)

**Do** One file that is written to a USB stick or burnt to a disc, and starts PCs with UEFI and with the old BIOS.

- Everything is in memory: the kernel, and a system in its archive. So npkos needs no driver for the stick that it came from, and the stick can be pulled out. This is how to look at a computer whose disk doesn't work yet.
- For UEFI, the kernel is its own loader: `EFI/BOOT/BOOTX64.EFI` on a FAT partition, with a menu by systemd-boot if there is more than one entry. For the old BIOS, a free boot loader, named with its license. The disc needs the same files once more in the way of "El Torito".
- Entries: normal; with `nomodeset`, all other processors off and the oldest interrupt lines, for machines that don't start; and one that writes the log to the stick, into a partition of its own without a file system. A script prints it on another computer.
- The system gets an address by DHCP on every wired card that npkos knows by then, and has `ssh`, an editor and the tools that show devices.
- Made without root, and the same to the byte each time.

**Done when** the image starts in QEMU with OVMF and SeaBIOS, as a disk, as a stick and as a disc, and on five real computers.

**Must catch** an image that starts only in QEMU because it needs a virtio disk.

**State** open

### M12.18 On real devices

**After** M12.3, M12.4, M12.9, M12.14, M12.15, M12.17

**Files** `tests/machines/`, `scripts/pass-through.sh`

**Do** Pass real devices into QEMU with VFIO and run the same tests as with emulated ones, on a developer's machine. A list in `tests/machines/devices.tsv`: maker, numbers, version, which tests passed, date. Then start npkos directly on a machine, with the image of [M12.17](#m1217-an-image-that-starts), and run them again.

Real devices are slower, faster, and wrong in other ways than QEMU's. Each finding becomes a test with a made-up device, if possible.

**Done when** at least three disks, two USB controllers and two network cards are on the list.

**Must catch** nothing new: the tests are those of the other cards.

**State** open

### M12.19 VMware and VirtualBox

**After** M12.5, M12.12, M12.17

**Files** `src/drivers/net/{vmxnet3,intel/e1000}.npk`, `src/drivers/scsi/pvscsi.npk`

**Read** Intel's manual for the "PCI/PCI-X Family of Gigabit Ethernet Controllers" (82540EM); OpenBSD's `vmx` and `vmwpvs` drivers, under the ISC license

**Do** Many people try a new system in VirtualBox or VMware. VirtualBox emulates AHCI, which works already, and a network card from 2002, the Intel 82540EM. It has the rings of [M12.12](#m1212-network-cards-from-intel) in an older form, and only one interrupt line. Where that one arrives, VirtualBox's firmware says in AML, which npkos reads from [M18.2](18-real-machines.md) on. Until then there is a fixed table, like the one for QEMU in [M9.4](09-devices.md). To make it, let the card interrupt by its register `ICS`, and see which line comes.

VMware has devices of its own: `vmxnet3` for the network, `pvscsi` for disks.

QEMU emulates all three.

**Done when** `iperf3` and `fio` with verification run for an hour with each in QEMU; the image of [M12.17](#m1217-an-image-that-starts) starts in VirtualBox and in a product of VMware, and gets an address.

**Must catch** the 82540EM's register with the causes of an interrupt, read twice: the first read clears it.

**State** open

### M12.20 The network cards of two clouds

**After** M12.3, M12.5, M12.12, M12.17

**Files** `src/drivers/net/{ena,gve}.npk`, `src/formats/{ena,gve}.npk`, `tests/host/{ena,gve}.npk`

**Read** Linux's descriptions of [ENA](https://docs.kernel.org/networking/device_drivers/ethernet/amazon/ena.html) and [gVNIC](https://docs.kernel.org/networking/device_drivers/ethernet/google/gve.html); FreeBSD's `ena` and `gve` drivers, both under a BSD license

**Do** Amazon's machines have NVMe disks and a serial console, which npkos knows, and ENA for the network, without which nobody can reach them. Google's newer types have gVNIC. Both cards work alike: a queue for orders, one for news from the device, and pairs of rings for packets. ENA sends a sign of life each second, and is reset if it stops. On newer types of machines, the first bytes of each packet are written into the device's own memory.

There is no emulation. So the parts that talk to the device are pure and get a made-up device in a host test, with all errors that the descriptions name.

Trying it costs money. The maintainer decides when.

**Done when** npkos starts on two types of machines at each of both clouds, gets its address, lets `ssh` in, and runs `iperf3` for an hour; how to make the images is written down.

**Must catch** a device that stops giving signs of life.

**State** open

### M12.21 Hyper-V

**After** M11.20, M12.2, M12.5, M12.10, M12.17

**Files** `src/drivers/hyperv/{bus,net,disk,input,services}.npk`, `src/formats/hyperv.npk`, `src/nucleus/hypercall.npk`, `tests/host/hyperv.npk`

**Read** Microsoft's [Hypervisor Top-Level Functional Specification](https://learn.microsoft.com/en-us/virtualization/hyper-v-on-windows/tlfs/tlfs); Linux's [description of Hyper-V guests](https://docs.kernel.org/virt/hyperv/index.html); FreeBSD's `hyperv` drivers, under a BSD license

**Do** Azure, and the virtual machines of Windows itself. They have no PCI devices at first: disk, network and keyboard are reached through VMbus, a set of channels in shared memory that the host offers by number.

The page for calls to the hypervisor, its interrupt controller with pages for messages and events, the clock page; then the channels with their two rings. On top: disks, which speak the SCSI of [M12.5](#m125-scsi); the network, whose messages are RNDIS as in [M12.10](#m1210-network-and-serial-ports-over-usb); keyboard; and the services for shutting down, time and signs of life. The picture comes from the firmware.

The second generation has no 8254 to count the processor's cycles against ([M3.22](03-threads-and-time.md#m322-measuring-the-cycle-counter)). If bit 8 of `edx` in leaf `0x40000003` is set, MSR `0x40000022` has the rate. Otherwise compare with MSR `0x40000020`, which counts 100 ns.

Azure's faster way past this network, straight to a card, isn't used in 1.0. The slow way works without it.

**Done when** npkos starts in a virtual machine of the second generation on a Windows computer and in Azure; `fio` verifies for an hour, `iperf3` runs for an hour, and Windows can shut it down.

**Must catch** a message whose length goes beyond its ring.

**State** open
