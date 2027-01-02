# M12: Real hardware, with drivers in Nitpick

npkos starts on ordinary computers and uses what most of them have. The drivers are for classes of devices with a public standard, so that one driver serves the devices of all makers: disks, USB, and the most common network cards. Then the devices that only exist in clouds and other hypervisors.

**Ends with**: a USB stick with npkos starts a PC, which then uses its screen, disk, keyboard, mouse, USB sticks and wired network with native drivers. The same system starts at two large clouds, in Hyper-V, in VMware and in VirtualBox.

**Read first**: [Devices and drivers](../architecture.md#devices-and-drivers) and all of [M9](09-devices.md). The manual that a card names is the source. FreeBSD's and OpenBSD's drivers may be read to find out about broken hardware; name them in the file, and keep their notice if the code follows them closely.

Use QEMU where it models the device. Record the exact model and test unsupported features with a simulated peer and then on [real devices](#m1218-on-real-devices). A driver must tolerate removal during any operation. All ones can be a legal register value. Check the device's rules and the bus state before declaring it gone. Stop submissions, drain handlers and finish each request once. Keep every DMA owner until the nucleus can prove that the device has stopped or can no longer reach the memory.

**Where to start.** The [firmware experiment](../../research/2027-01-01-firmware.md) boots a probe. The kernel starts through PVH and through the [EFI application](../patterns.md#entering-from-efi) in OVMF. Read **After** for the order. M12.50 and M12.51 take the M12.25 placement checks into boot before EFI and setup. Keep the results of the smaller cards with their tests. The original cards still own the final comparisons and hardware runs.

| Work | First checks | Integration |
| :--- | :--- | :--- |
| Boot | M12.22–M12.25 decode, reserve and place, M12.50 copies, M12.51 boots, M12.26–M12.28 and M12.52–M12.56 leave UEFI, M12.29–M12.30 enter through setup, M12.57 checks GRUB under SeaBIOS, M12.58 checks EFI boot managers, M12.59 compares handoffs, M12.60 replays firmware maps | M12.1 and M12.2 |
| Intel Ethernet | M12.31 for ownership, M12.32–M12.34 by family | M12.12 |
| Storage | M12.35–M12.36 for NVMe, M12.37 for SCSI replies | M12.3–M12.5 and M12.9 |
| USB | M12.38 for rings, M12.61 for configuration structure, M12.62 for strings, M12.63 for pipes, M12.39–M12.40 for parsers, M12.41–M12.42 by interface | M12.6–M12.10 |
| Clocks and watchdogs | M12.43–M12.44 | M12.16 |
| Hosted machines | M12.45–M12.46 for the two NICs, M12.47–M12.49 for Hyper-V | M12.20 and M12.21 |

### M12.1 Started by the firmware

**After** M1.12, M2.7, M4.1, M12.56, M12.30, M12.57, M12.58, M12.59, M12.60

**Files** `src/floor/x86_64/{efi,setup}/`, `src/formats/{handoff,pe,boot_params}.npk`, `src/nucleus/boot.npk`, `scripts/{build.sh,make-image.py}`, `tests/boot/loaders/`

**Read** the UEFI specification, chapters 2, 4, 7 and 12; Linux's [boot protocol](https://docs.kernel.org/arch/x86/boot.html), which is a public interface

**Do** Test the same kernel payload, command line and initramfs through every loader. Pin test firmware and loader versions. Build temporary media without root. Record the entry actually taken so a fallback to another route fails the test.

- Boot a relocatable PE32+ application with `.text`, `.data`, `.reloc` and `.sbat` via OVMF, systemd-boot and GRUB EFI. Use the normal PE entry. The [EFI handover protocol](https://docs.kernel.org/arch/x86/boot.html) is deprecated. Exercise LoadFile2 with the Linux initrd GUID and a direct boot with no provider. Check GOP and ACPI when available.
- Boot the setup image with GRUB and SeaBIOS. Test all three entries directly, distinguishing setup + 0x200 in real mode from payload + 0x200 in long mode. Record whether GRUB chose setup or the protected entry. Repeat [the GRUB probe](../../research/2027-01-02-setup.md#grub-on-the-bios-path) and account for the absent boot signature on the direct path.
- Preserve QEMU `-kernel` with the PVH ELF note and check the setup image separately.

Compare the common record, module contents, reservations and first allocations. Compare memory ownership against the input for each route. Different firmware allocations and device holes can legitimately move ranges. For physical maps keep the raw start, inclusive end and type, provenance and any redaction. Convert the end once with checked arithmetic. Virtual maps cannot substitute for the five computers.

**Done when** QEMU starts npkos in each of these ways: by OVMF alone, systemd-boot, GRUB with UEFI and with SeaBIOS, and `-kernel`; a small loader of the test jumps to each of the three entries; the start data are the same but for what the ways can't know; real maps of memory from five computers (`/sys/firmware/memmap`) pass the test of [M2.1](02-memory.md).

**Must catch** a memory map that has changed between asking and leaving: ask again.

**State** open

### M12.2 Text on the firmware's picture

**After** M9.10, M12.1

**Files** `src/drivers/screen/framebuffer.npk`, `src/kernel/panic.npk`, `tests/boot/cases.toml`, `tests/machines/`

**Read** the UEFI specification, "Graphics Output Protocol"

**Do** Many PCs have no usable serial console. Use the optional framebuffer saved by [M12.1](#m121-started-by-the-firmware). With no linear buffer keep the other log destinations usable.

- Check pitch, last pixel and every page of the enclosing mapping against the complete RAM and alias inventory. Use the nucleus mapping interface of M2.28 with write-combining where supported. Reject a conflicting mapping. Never treat an arbitrary firmware address as a device claim.
- The text console of [M9.10](09-devices.md) draws there. It keeps a copy in ordinary memory, because reading from the screen is very slow. On screens with more than 2,560 pixels in a line, letters are twice as large.
- The panic report goes there, without a lock.
- The log is shown from the moment when the final address space is in use. So a machine that stops early shows why.

The size can't be changed. That takes a driver for the graphics card ([M15.18](15-screen-and-sound.md)).

**Done when** the log appears in QEMU with OVMF in three sizes and both orders of colours, compared with stored pictures in CI; npkos starts from a USB stick with GRUB on three real computers, and a photo of each screen is in `tests/machines/`.

**Must catch** a picture whose lines are longer than its width: the text leans to one side.

**State** open

### M12.3 NVMe

**After** M9.4, M9.6, M12.36

**Files** `src/drivers/nvme/*.npk`, `src/formats/nvme.npk`, `tests/host/nvme.npk`

**Read** the [NVM Express base specification](https://nvmexpress.org/specifications/), chapters on controller properties, queues and the identify command; the PCIe transport specification

**Do** Reset the controller (`CC.EN` 0, wait for `CSTS.RDY` 0 within the time that `CAP.TO` names), the admin queue, enable, identify the controller and its namespaces, as many queues as processors, each with its vector. Entries of 64 bytes to submit and 16 to complete, with a phase bit; doorbells at `0x1000`. Pages in two pointers and lists (PRP). Read, write, flush, discard (dataset management), write zeros, FUA; limits from `MDTS`.

Respect negotiated vector and queue limits. Fall back to fewer queues when needed. Advertise optional commands only after checking support. On a 30 second timeout attempt abort, then reset with the M12.36 ownership rules. Fail a request whose effects are uncertain if retry could violate write or flush ordering. Shut down before power goes (`CC.SHN`). Allow privileged `nvme-cli` users to request temperature and health through an explicit list of admin commands.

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

**After** M9.7, M12.4, M12.37

**Files** `src/drivers/scsi/{core,disk,cd,generic}.npk`, `src/drivers/virtio/scsi.npk`, `src/formats/scsi.npk`, `tests/host/scsi.npk`

**Read** the virtio standard, 5.6; the SCSI commands in Seagate's freely available "SCSI Commands Reference Manual"

**Do** USB sticks, CD drives and the disks of many clouds speak SCSI. Find units (`REPORT LUNS`, `INQUIRY`), size and block size, read and write with 10, 16 and 32 bytes, flush, unmap, sense data and what to do for each kind. `sda`, `sr0`, and `SG_IO` on both and on `/dev/sg0`, with a list of the commands that users without rights may send.

First through `virtio-scsi`, then `ahci` for CD drives.

**Done when** `fio` verifies on `virtio-scsi`; `sg_inq`, `sdparm` and `smartctl` work; a CD in QEMU gives the same bytes as its image, on `virtio-scsi` and on `ahci`, also after the image was changed in the monitor.

**Must catch** sense data that says "again", handled as an error.

**State** open

### M12.6 The USB controller

**After** M9.3, M9.4, M12.38

**Files** `src/drivers/usb/xhci/*.npk`, `tests/host/xhci_ring.npk`

**Read** Intel's "eXtensible Host Controller Interface for USB", 1.2

**Do** Registers for capabilities, operation, runtime and doorbells; take over from the firmware; scratch pages; rings of entries of 16 bytes with a cycle bit, for commands, events and each endpoint; contexts of 32 or 64 bytes; ports for USB 2 and 3 and how they pair. Commands: enable a slot, address, configure, evaluate, reset, stop. Transfers of the four kinds, large ones in chains, streams for UASP. Interrupts are held back by 40 µs.

The older controllers (EHCI and before) are [for later](../later.md#devices): machines since about 2015 don't need them.

**Done when** in QEMU a device on each port gets an address and answers with its descriptor, 10,000 times plugged in and out by a script.

**Must catch** an event for a transfer that has been taken back.

**State** open

### M12.7 USB devices and hubs

**After** M9.14, M12.6, M12.39

**Files** `src/drivers/usb/{core,hub,files}.npk`, `src/formats/usb.npk`, `tests/host/usb.npk`, `tests/data/usb/`

**Read** USB 2.0, chapters 8, 9 and 11; USB 3.2, chapter 10

**Do** Reset, address, descriptors, choose a configuration, find a driver for each interface. The descriptors come from the device, which can be an attack in a plug: every length is checked, nothing nests deeper than 6. Hubs with up to 5 between, power, overcurrent, devices that need a second try, languages of texts, sleep of unused devices off at first.

`/dev/bus/usb/BBB/DDD` with its `ioctl`s, so that `libusb` works, and with it scanners, phones, programmers and printers.

**Done when** `lsusb -t -v` agrees with a Linux guest that has the same devices; the parser survives an hour of fuzzing and the descriptors of 100 real devices; `usbredir` passes a real device through.

**Must catch** a descriptor of length 0.

**State** open

### M12.8 Keyboards, mice and game controllers

**After** M9.11, M12.7, M12.40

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

**After** M11.18, M12.7, M12.41, M12.42

**Files** `src/drivers/usb/{cdc_net,cdc_serial,serial_chips}.npk`

**Read** the CDC specifications for ECM, NCM and ACM from usb.org; Microsoft's RNDIS documentation

**Do** Network: ECM, NCM, and RNDIS for phones. So an unsupported laptop gets a network through a cheap adapter or a phone. Serial: ACM for modems and boards, and the common chips FTDI, CP210x, CH340 and PL2303 as `ttyUSB0`, with speeds, control lines and breaks.

**Done when** QEMU's `usb-net` and `usb-serial` work; a real phone shares its connection; an Arduino can be programmed.

**Must catch** a frame in an NCM block whose offset lies outside.

**State** open

### M12.11 PS/2

**After** M3.34, M4.2, M9.11

**Files** `src/drivers/input/i8042.npk`, `src/drivers/input/{ps2_keyboard,ps2_mouse}.npk`

**Do** Ports `0x60` and `0x64`, both channels, tests, translation off if possible, set 2 of the key codes with `e0` and `e1`. Mice with wheel and five buttons; touchpads in their simple mode as a mouse. Laptops still have their keyboard here. The controller also restarts a machine.

The key combination for the functions of [M3.34](03-threads-and-time.md#m334-panic-restart-and-diagnostic-snapshots) works from here on.

**Done when** QEMU's default keyboard and mouse work without virtio and USB; a script sends every key.

**Must catch** a byte that is lost between two parts of a key: the state must recover.

**State** open

### M12.12 Network cards from Intel

**After** M9.4, M11.20, M12.33, M12.34

**Files** `src/drivers/net/intel/{e1000e,igb,igc}.npk`

**Read** Intel's data sheets for the 82574, 82576, I210 and I225/I226

**Do** Integrate the three families from M12.32–M12.34 through a common interface. Test reset, EEPROM address, link negotiation, checksum and segmentation offloads, multiple queues where supported, statistics, multicast groups and `ethtool`. Compare advertised and actual features before and after link loss. Wake on LAN and sleeping links come with [M18.6](18-real-machines.md).

Use M12.31 for the shared ring invariants. Keep register layouts and descriptor codecs specific to each device. The [model check](../../research/2027-01-01-firmware.md#which-devices-to-expect) lists the QEMU coverage.

**Done when** each family runs `iperf3` for an hour in both directions and recovers after link loss. Use QEMU for `e1000e` and `igb` and physical hardware for `igc`. Record the actual controller, driver, peer and negotiated speed.

**Must catch** a ring that is full and overwrites a descriptor in use.

**State** open

### M12.13 Files for devices

**After** M7.19, M9.2, M10.9

**Files** `src/kernel/device_files.npk`, `src/linux/settings.npk`, `tests/linux/device_files.c`

**Read** Linux's description of the [search path](https://docs.kernel.org/driver-api/firmware/fw_search_path.html)

**Do** Many devices are computers of their own and get their program from the driver at each start. Distributions ship these files, and their names are fixed: `rtl_nic/rtl8125b-2.fw`. A driver asks `device_file(name)` and gets the contents or an error.

- Look in the optional `firmware_class.path=` directory first. Under `/lib/firmware`, search `updates/<release>`, `updates`, `<release>` and finally the directory itself. Use the release reported by `uname`, currently planned as `6.18.0-npkos`. Support `.zst` and `.xz` and apply the size limit to the decoded bytes too.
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

**After** M4.8, M9.14, M12.43, M12.44

**Files** `src/drivers/{rtc,watchdog,sensors}.npk`

**Read** the MC146818 data sheet; Intel's chipset manuals for the TCO timer; `rtc(4)`; Linux's [watchdog interface](https://docs.kernel.org/watchdog/watchdog-api.html)

**Do** `/dev/rtc0` with alarms, so that `hwclock` and sleeping until a time work. `/dev/watchdog` for the timer in Intel's chipsets and QEMU's `i6300esb`, plus one in software. Temperatures of processors (`coretemp`, `k10temp`) and the common chips on mainboards in `/sys/class/hwmon`. The speaker, for a beep.

In a virtual machine, `/dev/ptp0` shows the host's clock, from KVM (its call that reads both clocks at once) or from virtio's clock device. `chrony` keeps the time with it, much better than over the network.

**Done when** `hwclock`, `sensors` and `wdctl` work; `chrony` follows `/dev/ptp0` in QEMU to within 100 µs; a machine whose program stops feeding the watchdog restarts.

**Must catch** a watchdog that is closed without the letter `V` and stops.

**State** open

### M12.17 An image that starts

**After** M8.9, M11.18, M11.25, M12.2, M12.8, M12.9, M12.11, M12.32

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

**Must catch** testing the emulated controller by mistake. Match the claimed device and hardware revision against the requested one before counting a pass.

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

**After** M12.3, M12.5, M12.12, M12.17, M12.45, M12.46

**Files** `src/drivers/net/{ena,gve}.npk`, `src/formats/{ena,gve}.npk`, `tests/host/{ena,gve}.npk`

**Read** Linux's descriptions of [ENA](https://docs.kernel.org/networking/device_drivers/ethernet/amazon/ena.html) and [gVNIC](https://docs.kernel.org/networking/device_drivers/ethernet/google/gve.html); FreeBSD's `ena` and `gve` drivers, both under a BSD license

**Do** Amazon's machines have NVMe disks and a serial console, which npkos knows, and ENA for the network, without which nobody can reach them. Google's newer types have gVNIC. Both cards work alike: a queue for orders, one for news from the device, and pairs of rings for packets. ENA sends a sign of life each second, and is reset if it stops. On newer types of machines, the first bytes of each packet are written into the device's own memory.

There is no emulation. So the parts that talk to the device are pure and get a made-up device in a host test, with all errors that the descriptions name.

Trying it costs money. The maintainer decides when.

**Done when** npkos starts on two types of machines at each of both clouds, gets its address, lets `ssh` in, and runs `iperf3` for an hour; how to make the images is written down.

**Must catch** a device that stops giving signs of life.

**State** open

### M12.21 Hyper-V

**After** M11.20, M12.2, M12.5, M12.10, M12.17, M12.49

**Files** `src/drivers/hyperv/{bus,net,disk,input,services}.npk`, `src/formats/hyperv.npk`, `src/nucleus/hypercall.npk`, `tests/host/hyperv.npk`

**Read** Microsoft's [Hypervisor Top-Level Functional Specification](https://learn.microsoft.com/en-us/virtualization/hyper-v-on-windows/tlfs/tlfs); Linux's [description of Hyper-V guests](https://docs.kernel.org/virt/hyperv/index.html); FreeBSD's `hyperv` drivers, under a BSD license

**Do** Azure, and the virtual machines of Windows itself. They have no PCI devices at first: disk, network and keyboard are reached through VMbus, a set of channels in shared memory that the host offers by number.

The page for calls to the hypervisor, its interrupt controller with pages for messages and events, the clock page; then the channels with their two rings. On top: disks, which speak the SCSI of [M12.5](#m125-scsi); the network, whose messages are RNDIS as in [M12.10](#m1210-network-and-serial-ports-over-usb); keyboard; and the services for shutting down, time and signs of life. The picture comes from the firmware.

Generation 2 has [no PIT](https://docs.kernel.org/virt/hyperv/clocks.html). M12.47 checks both [feature support](https://learn.microsoft.com/en-us/virtualization/hyper-v-on-windows/tlfs/feature-discovery) and [partition privileges](https://learn.microsoft.com/en-us/virtualization/hyper-v-on-windows/tlfs/datatypes/hv_partition_privilege_mask). Check leaf `0x40000003` EDX bit 8 and AccessFrequencyRegs before reading the rate at MSR `0x40000022`. The fallback at `0x40000020` counts 100 ns and requires AccessPartitionReferenceCounter.

Azure's faster way past this network, straight to a card, isn't used in 1.0. The slow way works without it.

**Done when** npkos starts in a virtual machine of the second generation on a Windows computer and in Azure; `fio` verifies for an hour, `iperf3` runs for an hour, and Windows can shut it down.

**Must catch** a message whose length goes beyond its ring.

**State** open

### M12.22 UEFI memory descriptors

**After** M2.1, M2.17

**Files** `src/formats/efi_map.npk`, `tests/host/efi_map_test.npk`, `tests/data/efi/`

**Read** [UEFI 2.11 §7.2](https://uefi.org/specs/UEFI/2.11/07_Services_Boot_Services.html), the [OVMF captures](../../research/2027-01-01-firmware.md) and [the existing resolver](../../src/formats/memory_map.npk)

**Do** Decode the map bytes, descriptor size and version into caller storage without allocation. Use the reported stride for every row. For version 1 require room for the 40-byte prefix, a nonempty integral row count and a page-aligned start. Check the page count before converting to bytes and the last byte before adding. Reject truncation, unrepresentable lengths and insufficient output. Publish only the successful prefix.

Translate the types explicitly. The EFI type numbers differ from E820. For the map after a successful exit, conventional RAM and eligible loader and boot-services RAM can supply pages only after M2.17 excludes live ranges. Preserve ACPI reclaimable and NVS separately. Keep runtime ranges, MMIO, unusable, unaccepted, persistent and unknown memory unavailable. A runtime attribute overrides a RAM type. Keep the raw descriptor bytes and attributes for M18.1. Feed the translated claims to M2.1 for conflict resolution and rounding.

Keep memory that cannot support the window's write-back policy out of the free runs. Retain the special-purpose and hot-plug hints for placement. Never authorize a device mapping merely because a range was withheld from allocation.

**Done when** both host builds reproduce equivalent maps from 40-, 48- and 64-byte strides with poisoned padding, including a descriptor ending at 2⁶⁴. Replay the maps from `research/efi.py` with an independent expected result. Commit small fixtures so PR CI needs no firmware installation. Cover every type, version refusal, bad counts, overlaps, high addresses and one slot too few.

**Must catch** stepping by 40 through 48-byte descriptors. Put a runtime exclusion in the second record and prove that its frame never reaches a free run.

**State** done (#102)

**As built** [decode_efi_map](../../src/formats/efi_map.npk) checks the entire copy before writing any entry. Its view borrows the original bytes and the translated prefix. Loader, boot services and conventional memory need write-back support and neither the runtime nor the nonvolatile bit to become RAM candidates. The [host test](../../tests/host/efi_map_test.npk) passes them to M2.1 with a reservation for the probe's live loader page. The [independent check](../../scripts/check-efi-map.py) uses [two saved OVMF maps](../../tests/data/efi/) and synthetic cases. With a fixed 40-byte step, the second row's runtime page appeared in a free run at both levels. Replay with `scripts/plant.py efi-stride`. PVH remains the only kernel entry. M12.28 supplies the accepted EFI map to the host test.

### M12.23 One boot record for every loader

**After** M1.12, M2.16, M2.17, M4.1

**Files** `src/formats/{handoff,pvh,reservations}.npk`, `src/nucleus/{boot,door}.npk`, `tests/host/{pvh_test,reservations_test}.npk`, `tests/kernel/boot_test.npk`

**Read** [PVH capture](../../src/formats/pvh.npk) and [publication before main](../../src/nucleus/boot.npk)

**Do** Separate counts of copied ranges and modules from physical spans occupied by the source. Keep command bytes, module payloads and names, RSDP and optional framebuffer, EFI map and system table information. Record the origin and presence of each optional value. Keep source-specific flags out of common decisions. PVH remains the first producer. Validate all capacities before publishing once. Keep the current arrays out of function frames and the heap.

**Done when** PVH boots at both levels keep their exact output and frame inventories, including a high module. Synthetic records with different source strides give identical counts and reservations for equal data. Failed capture exposes no partial result. An absent framebuffer or RSDP is unambiguous.

**Must catch** deriving the entry count from the reserved map length divided by the PVH stride. Two 48-byte EFI descriptors must never expose four entries.

**State** done (#103)

**As built** The [boot record](../../src/formats/handoff.npk) names its producer and counts up to 1,024 copied map entries and 32 modules. Each command has a 2,048-byte slot. The source span distinguishes a supplied empty line from an absent one. The ACPI root address, framebuffer, EFI descriptors and system table each have their own presence flag. Only [PVH](../../src/formats/pvh.npk) supplies a record at boot. It checks the last module and name before writing the first row. The [nucleus](../../src/nucleus/boot.npk) publishes once.

The [reservation tests](../../tests/host/reservations_test.npk) put two 40-byte or two 48-byte descriptors in a 96-byte allocation across a page boundary. Both cases expose two rows and leave the same six free runs. Dividing the allocation by 24 exposed four rows and failed with status 13 at both levels. Replay with `scripts/plant.py boot-count`. The [PVH tests](../../tests/host/pvh_test.npk) check the copy buffers after a bad final name. The [guest](../../tests/kernel/boot_test.npk) checks a high payload and absent firmware fields after the identity mapping is gone.

Moving reservation scratch space into kernel state reduced [boot stack use in the main image](../../research/2027-01-01-handoff.md). The guarded stack setup keeps its own frame under W15.

### M12.24 The x86 zero page

**After** M12.23

**Files** `src/formats/boot_params.npk`, `tests/host/boot_params_test.npk`, `tests/data/boot/`

**Read** the [boot protocol](https://docs.kernel.org/arch/x86/boot.html) and [zero page layout](https://docs.kernel.org/arch/x86/zero-page.html)

**Do** Read a copied zero page and bounded physical spans supplied by the caller. Use the protocol version and advertised fields. Decode E820, command line, initramfs, ACPI pointer and supported screen information. Check both halves of wide addresses and sizes. Walk extended E820 records in the setup data chain with byte and step limits, checked ranges and cycle rejection. Reserve every record used. An incomplete memory map is fatal. Unknown optional records never authorize RAM.

**Done when** host tests cover the full inline table, extensions, missing optional fields, unterminated text, an initramfs above 4 GiB, overlapping ranges and shortened records at every boundary. Compare common fields and reservations with the same boot described by PVH.

**Must catch** a cyclic extension with a valid first record. A prefix that leaves out a reserved page cannot be used.

**State** done (#104)

**As built** The [host decoder](../../src/formats/boot_params.npk) takes a copied page and bounded copies of the other records. It accepts protocol 2.02 and later. It checks the header length, command terminator, both halves of wide fields and the stride and masks of linear VESA and EFI displays. Only E820 records supply memory ranges. The 128 inline slots and all extensions share the 1,024-row limit.

The [setup chain](../patterns.md#reading-an-x86-zero-page) can have 24 nodes and 64 KiB including headers and indirect data. Each visited span stays in the [reservation array](../../src/formats/reservations.npk). The [tests](../../tests/host/boot_params_test.npk) check the same command, module and free runs through PVH. They also cover the last inline row, direct and indirect extensions, a record that crosses a page and a high module with a nonzero upper size. Accepting a repeated node as the end of the list returned a partial map and failed with status 11 at both levels. Replay with `scripts/plant.py setup-cycle`. The [independent generator](../../scripts/check-boot-params.py) also checks every accepted E820 row in 100 seeded cases per build. M12.29 supplies the live page.

### M12.25 Choose a physical home for the kernel

**After** M2.3, M2.4, M12.23

**Files** `src/formats/placement.npk`, `tests/host/placement_test.npk`, `scripts/check-placement.py`

**Read** [the address space](../architecture.md#address-space) and [the linker script](../../src/floor/x86_64/kernel.ld)

**Do** Keep the linked virtual addresses stable. Choose a page-aligned physical destination for the complete load segments including zero fill, respecting the bootstrap mapping and physical limit. Exclude holes, the source, active tables, stacks, handoff, modules and firmware claims. Check every segment and permission before copying anything. Report no fit without partial relocation. Prove the address arithmetic first with a host model.

**Done when** host tests cover fragmented memory and no fit. Compare the proposed ranges for the linked kernels with their program headers. A bad last segment leaves the entire copy plan untouched. [M12.51](#m1251-boot-the-kernel-at-a-different-physical-address) owns the boot proof so the arithmetic can be checked before changing either root.

**Must catch** a destination whose file bytes fit but whose last zero-filled page overlaps a module.

**State** done (#105)

**As built** The [placement model](../../src/formats/placement.npk) checks the four loads in link order and prepares a [copy plan](../patterns.md#placing-the-kernel) without touching physical memory. It checks file bounds, virtual and physical positions, alignment and the two executable loads, read-only constants and writable data. It takes the first whole span of free pages at or above 1 MiB, below the lower of the supplied ceiling and 1 GiB. The source file stays excluded even when the map lists its pages as free.

The [host test](../../tests/host/placement_test.npk) puts 512 longer runs above the identity mapping and still finds the one usable low run. The [byte model](../../scripts/check-placement.py) checks 256 generated maps per build. The full suite tests the headers of each linked kernel at 1 MiB and at 9 MiB plus one page. At each base the test also removes the last byte of RAM and requires refusal.

Counting only file bytes admitted a destination that would overwrite a module with the last byte of zero fill. The test exited with status 11 at both levels. Replay with `scripts/plant.py placement-tail`. The PVH entry stays at its fixed address.

### M12.26 A relocatable EFI application

**After** M1.3, M12.51

**Files** `src/floor/x86_64/efi/start.asm`, `src/formats/pe.npk`, `scripts/{build.sh,make-image.py}`, `tests/host/pe_test.npk`

**Read** [UEFI §2.3.4](https://uefi.org/specs/UEFI/2.11/02_Overview.html), [PE/COFF](https://learn.microsoft.com/en-us/windows/win32/debug/pe-format) and [N40](../../research/findings.md#n40-a-separate-entry-for-firmware)

**Do** Build x64 PE32+ with EFI application subsystem, bounded payload, separate RX and RW sections, relocations and SBAT metadata. Check file and virtual extents, permissions and every relocation target independently. Assemble the firmware entry separately from the floor's ELF objects. Honour the x64 register convention, home space, alignment and nonvolatile registers on return. Enter Nitpick only with its stack, processor state and failure paths ready.

**Done when** OVMF reaches a marker through the fallback filename on a disposable FAT image with the preferred base unavailable. Check a real relocated pointer. Compare the two assemblers and keep the ordinary kernel image checks. A rejected payload returns a useful EFI error before leaving boot services.

**Must catch** omitting a necessary DIR64 fixup. The image check or the live pointer comparison must fail.

**State** done (#109)

**As built** The [Win64 entry](../../src/floor/x86_64/efi/start.asm) runs on the firmware stack. It bounds its own loaded image, checks the relocated pointer, verifies the kernel length, ELF magic and CRC32, then prints `npkos EFI ready`. The application is unsigned. M12.56 continues into the kernel. The return tests retain the preparation checks.

The [packager](../../scripts/make-image.py) embeds up to 8 MiB of checked kernel ELF and links the two assemblers' objects separately with `lld-link`. The [Nitpick checker](../../src/formats/pe.npk) uses the original code length and payload to reconstruct the five sections and the only permitted relocation. The host tests include both size limits and 142 refused inputs.

[Two OVMF versions](../../research/2027-01-02-efi.md) loaded the same files at different addresses. A [test caller](../../tests/boot/efi/return.asm) checks returned status, register preservation and both sides of the loaded size bound. Damaging the length, the last kernel byte or the `DIR64` entry returned `EFI_LOAD_ERROR` before leaving boot services. Removing the fixup at assembly time failed the host test with status 5 at both levels. Replay with `scripts/plant.py efi-fixup`.

### M12.27 Keeping the EFI command

**After** M12.26

**Files** `src/floor/x86_64/efi/`, `src/formats/efi_options.npk`, `tests/host/efi_options_test.npk`, `tests/boot/efi/`

**Read** [Loaded Image](https://uefi.org/specs/UEFI/2.11/09_Protocols_EFI_Loaded_Image.html), [UEFI image services](https://uefi.org/specs/UEFI/2.11/07_Services_Boot_Services.html) and [Unicode §3.9](https://www.unicode.org/versions/Unicode16.0.0/core-spec/chapter-3/)

**Do** Copy bounded options into storage that survives reuse of the caller's buffer. Convert the saved UTF-16 to UTF-8 within the common boot record's command limit. Distinguish an absent command from an empty one. M12.52 and M12.53 cover the separate firmware table, display and initramfs protocols before M12.28.

**Done when** host fixtures reject broken lengths and strings. OVMF runs with and without a command. Decode the actual saved bytes and compare with the original command after the source storage has changed.

**Must catch** retaining a pointer to load options in boot-services memory that the next stage overwrites.

**State** done (#110)

**As built** The [firmware entry](../../src/floor/x86_64/efi/start.asm) saves up to 4,098 bytes in its writable section. It rejects an odd count, a null or wrapping nonempty span and any overlap with the saved command. A zero count clears the span. The [Nitpick decoder](../../src/formats/efi_options.npk) checks the entire copy and the size of the UTF-8 result before filling a command slot. It runs on the host and on the kernel stack in M12.56.

The [test manager](../../tests/boot/efi/parent.asm) starts a child with a multilingual command or a command that fills the slot. The child overwrites the caller's bytes and reports the saved copy. [Both OVMF versions](../../research/2027-01-02-efi.md#reusing-the-command-buffer) preserved the two commands. Lending the original pointer failed the byte comparison at both levels. Replay with `scripts/plant.py efi-borrow`.

### M12.28 Leaving boot services

**After** M12.22, M12.27, M12.52, M12.53

**Files** `src/floor/x86_64/efi/`, `tests/boot/efi/`, `scripts/{make-image,efi}.py`

**Read** [UEFI §7.2.3 and §7.4.6](https://uefi.org/specs/UEFI/2.11/07_Services_Boot_Services.html) and [the stale key experiment](../../research/2027-01-01-firmware.md)

**Do** Preallocate the map storage, retained record and a stack. Allow space for added descriptors. Handle growth within explicit byte and retry bounds. Call ExitBootServices immediately with the latest successful key. On EFI_INVALID_PARAMETER refresh the full map and key. After the first attempt use only permitted memory services and the exit retry. No console, file access or return into a partly shut down loader. Stop safely on other errors or exhaustion. Switch to owned state and publish only the accepted map. Keep the initramfs owner off the firmware stack. M12.54 and M12.56 cover the kernel destination, page tables and entry.

**Done when** an OVMF test caller leaves boot services with both a stable map and an injected allocation. Check the accepted map and retained pages on the new stack. Test repeated refusals, buffer growth and a different error with a fake service table. Check the post-exit path makes no boot service calls.

**Must catch** a refreshed descriptor array paired with the previous key. Save the fault for nightly replay.

**State** done (#113)

**As built** The [exit routine](../../src/floor/x86_64/efi/exit.inc) uses 49 loader pages. It offers up to 128 KiB to GetMemoryMap in at most eight reads. A stale key permits a fresh read and another exit attempt, up to four attempts. Once exit has been attempted, control passes to a continuation on the new stack even on failure. A failed exit leaves no published map.

The [OVMF probe](../../tests/boot/efi/exit.asm) uses the real firmware with and without one injected allocation. The [host](../../scripts/efi_exit.py) checks the resulting map, workspace, initramfs and added page. A substitute service table exercises growth, exhaustion and invalid replies. Reusing the first key on retry stopped both builds at the stale key check. Replay with `scripts/plant.py efi-key`.

The [firmware runs](../../research/2027-01-02-efi.md#leaving-boot-services) stop in the probe. M12.54 stages the kernel and M12.56 continues into the kernel after exit.

### M12.29 The setup header and two protected entries

**After** M12.24, M12.51

**Files** `src/floor/x86_64/setup/`, `src/nucleus/setup_start.npk`, `scripts/setup_image.py`, `scripts/setup_boot.py`, `tests/boot/setup/`

**Read** [the x86 boot protocol](https://docs.kernel.org/arch/x86/boot.html), especially the 32-bit and 64-bit entry conditions

**Do** Emit a bzImage-compatible header beginning at file offset 0x1f1. Check setup length, payload size, alignment, command limit, init_size and flags against the image. Advertise only supported modes. Test loaders pass a zero page in ESI to the start of the protected payload with paging off or RSI to payload + 0x200 with long mode and identity mappings active. Check segment setup, masked interrupts and the safe transition to owned tables. Pass M12.23 the copied data before releasing loader storage.

**Done when** independent loaders reach the kernel through both offsets with known text and module bytes. Verify the mapped extents, including the last byte of init_size. Check a high zero page on the 64-bit path, or copy it into reach before replacing the loader mappings.

**Must catch** counting the 64-bit entry offset from the start of the file.

**State** done (#117)

**As built** The [image builder](../../scripts/setup_image.py) checks the header against the linked kernel and emits an uncompressed fixed-load image for protocol 2.12. Its [two entries](../patterns.md#using-the-protected-entries) share the fixed bootstrap with PVH. The [Nitpick reader](../../src/nucleus/setup_start.npk) keeps the original zero page address for reservations, even when long mode copied it from above the initial mapping. M12.30 supplies the separate real-mode entry.

The [Q35 tests](../../research/2027-01-02-setup.md) use separate 32-bit and 64-bit builds of a test ROM. They check the saved module, E820 extensions, command and initial memory bounds. Counting from the start of the file put the 64-bit target inside the ROM. Replay with `scripts/plant.py setup-offset`.

### M12.30 Real mode setup

**After** M12.29

**Files** `src/floor/x86_64/setup/real.asm`, `tests/boot/setup/`, `scripts/setup_real.py`, `scripts/setup_image.py`

**Do** Enter at setup segment + 0x20, offset zero. Keep the stack and copied data clear of the boot sector, BIOS workspace, command and payload. Collect E820 with its continuation and returned lengths checked, enable A20, mask interrupts, load a GDT and continue through the protected entry. Report unsupported firmware on screen before stopping. Keep the setup header jump and the payload's 64-bit entry distinct.

**Done when** a small real-mode loader under SeaBIOS reaches the same boot report as M12.29. A failed memory query, repeated continuation or exhausted space never publishes a partial map.

**Must catch** assuming a successful final E820 reply with zero continuation contains no data. Reserve a page in that last reply.

**State** done (#118)

**As built** [Real-mode setup](../patterns.md#entering-in-real-mode) builds a fresh zero page, checks up to 128 E820 rows and enables A20 through port 92h. It passes ESI to the same 32-bit entry as M12.29. It requires an explicit final zero continuation. A carry, even after good rows, gives a screen diagnostic and a halt.

The [SeaBIOS tests](../../research/2027-01-02-setup.md#real-mode-under-seabios) use a small disk loader, real and scripted firmware replies and QEMU's own loader. Skipping the last successful reply left the page at 6 MiB free in both builds. Replay with `scripts/plant.py e820-last`.

### M12.31 Intel descriptor ownership

**After** M9.3, M9.4, M11.2

**Files** `src/formats/intel_ring.npk`, `tests/host/intel_ring_test.npk`

**Do** Model receive and transmit slots independently of registers. Keep ownership, generation and packet extents in private memory. Reserve the entire descriptor chain before publishing, including offload context. Use a bounded completion walk. Reject excess receive lengths and stale completions. Make the shared part independent of the descriptor layout chosen by each family.

**Done when** A simulated device wraps rings of several sizes a million times at both levels, with partial chains, delayed status, cancellation, reset and repeated completions. Every page has exactly one owner at the end.

**Must catch** a full ring that looks empty when the indices coincide. A rejected submission must leave each outstanding descriptor unchanged.

**State** open

### M12.32 The 82574L in QEMU

**After** M11.20, M12.31

**Files** `src/drivers/net/intel/e1000e.npk`, `tests/boot/e1000e/`

**Do** Use the 82574 data sheet. Claim registers around the MSI-X table, reset with a deadline, read the address and establish one RX and TX path. Replenish before running dry. Separate link events from completion work. Stop DMA before releasing memory. Add checksums and segmentation only after plain frames work.

**Done when** QEMU's e1000e obtains an address and transfers checked packets in both directions. Compare wire bytes with offloads on and off. Force cable loss during traffic and recover with no leaked requests.

**Must catch** enabling bus mastering while a descriptor can still point at unowned storage.

**State** open

### M12.33 The 82576 and I210

**After** M12.32

**Files** `src/drivers/net/intel/igb.npk`, `tests/boot/igb/`

**Do** Use the two data sheets for distinct queue counts, reset sequences and PHYs. Negotiate queue pairs against available vectors and CPUs. Keep link service working with one vector. Exercise RSS, statistics and interrupts during queue shutdown.

**Done when** QEMU's igb runs on one and several queues with checked bidirectional traffic. Exercise I210 differences in a host model and on an I210. Record the board and revision.

**Must catch** one fewer MSI-X vector than requested. No queue may wait on an uninstalled vector.

**State** open

### M12.34 The I225 and I226

**After** M11.20, M12.31

**Files** `src/drivers/net/intel/igc.npk`, `tests/host/igc_test.npk`, `tests/machines/`

**Do** Keep device identifiers, NVM access, reset, link negotiation and descriptor differences explicit. Use the I225 and I226 data sheets. Model status transitions, unplug during reset and timeout on the host. Record unavailable features by revision.

**Done when** Real hardware negotiates the supported speeds with a suitable peer and runs checked RX and TX after repeated link changes. Keep a separate result for each tested revision. Record which revisions still need a machine.

**Must catch** reusing queue state from the previous link after reset.

**State** open

### M12.35 NVMe controller and admin commands

**After** M9.3, M9.4

**Files** `src/drivers/nvme/admin.npk`, `src/formats/nvme.npk`, `tests/host/nvme.npk`

**Do** Read the controller limits before enabling queues. Validate queue depth, doorbell stride and register extents. Perform the reset and ready waits of M12.3. Own both admin queues and identify buffers until disabled. Decode supported namespace formats, rejecting unsupported metadata and invalid shifts.

**Done when** QEMU identifies several namespaces with 512 and 4096 byte sectors. Host tests cover empty slots, phase wrap, missing ready and a namespace larger than the representable byte count.

**Must catch** a completion carrying an outstanding command ID from a different queue.

**State** open

### M12.36 NVMe I/O queues

**After** M9.6, M12.35

**Files** `src/drivers/nvme/{queue,prp}.npk`, `tests/host/prp_test.npk`

**Do** Build transfers with a first-page offset, a second page or chained PRP lists. Bound the count by controller and queue limits. Retain every list and data page through completion. Publish before ringing a doorbell. Tie cancellation and abort replies to the original request and serialize reset against submissions.

**Done when** Host tests reconstruct the original bytes across page and list boundaries. QEMU reads, writes and flushes both sector sizes. Inject late completions across reset and count requests and free pages.

**Must catch** using the last pointer as data when the next PRP list is required.

**State** open

### M12.37 Commands shared by SCSI transports

**After** M9.6

**Files** `src/formats/scsi.npk`, `src/drivers/scsi/core.npk`, `tests/host/scsi.npk`

**Do** Encode the command sizes in M12.5 and decode inquiry, capacity, sense and residual counts from bounded replies. Keep transport failure separate from device status. Limit retries to defined conditions with a deadline and no duplicate completion.

**Done when** A simulated target handles media change, unit attention, absent targets, the 32-bit capacity sentinel, short replies, partial transfers and permanent errors. Test both sense formats.

**Must catch** a residual count larger than the submitted buffer.

**State** open

### M12.38 Command and transfer rings for xHCI

**After** M9.3, M9.4

**Files** `src/formats/xhci.npk`, `src/drivers/usb/xhci/ring.npk`, `tests/host/xhci_ring.npk`

**Do** Separate producer and event cycle state. Check link targets, segment boundaries and the complete transfer before publishing its first entry. Validate event addresses against owned slots and endpoint state. Stop the endpoint and settle events before recycling any cancelled entry. Bring up the QEMU controller and event and command rings with bounded reset and ownership waits.

**Done when** A host controller model wraps every segment, completes short and split transfers, cancels at each position and injects stale and duplicate events. A QEMU command ring completes a no-op after reset.

**Must catch** a late transfer event whose address has been recycled for a new request.

**State** open

### M12.39 USB configurations from bytes

**After** M1.8, M12.61, M12.62, M12.63, M12.64, M12.67

**Files** `src/formats/usb.npk`, `tests/host/usb_test.npk`, `tests/data/usb/`

**Do** Parse device, configuration, interface, endpoint, companion and string descriptors from bounded copies. Check each length against the enclosing total. Select alternate settings without combining endpoints from different settings. Bound nesting, interfaces and string conversion. Return explicit failure before binding any driver.

**Done when** Run the parser on the hundred device captures required by M12.7, every truncation of small examples and an hour of generated inputs. Include repeated endpoint addresses and unknown descriptor kinds.

**Must catch** a zero length inside a configuration that otherwise ends at the right byte.

**State** open

### M12.40 HID report layouts

**After** M1.8, M12.65, M12.66

**Files** `src/formats/hid.npk`, `tests/host/hid_test.npk`, `tests/data/hid/`

**Do** Decode short and long items with explicit bounds on stack depth, usage ranges, report IDs, field counts and total bits. Track offsets per report ID and direction. Account for constant padding. Return checked fields for the transport-independent input layer.

**Done when** Decode the 50 descriptions in M12.8. Compare locations and values with recorded reports. Exercise truncation at each byte, invalid pops and an hour of generated inputs.

**Must catch** multiplying a large report count by the field width before checking the bound.

**State** open

### M12.41 USB network interfaces

**After** M11.18, M12.7

**Files** `src/drivers/usb/cdc_net.npk`, `src/formats/usb_net.npk`, `tests/host/usb_net_test.npk`

**Do** Pair CDC control and data interfaces. Decode ECM, NCM and RNDIS separately. Bound every NCM pointer table, chain and datagram against the received byte count. Track link status and endpoint shutdown independently of data completion.

**Done when** Transfer checked packets over QEMU usb-net and exercise all three formats against a simulated peer. Use a real NCM peer for aggregation and disconnection.

**Must catch** a datagram that fits the allocation but exceeds the block received.

**State** open

### M12.42 USB serial ports

**After** M7.14, M12.7

**Files** `src/drivers/usb/{cdc_serial,serial_chips}.npk`, `tests/boot/usb_serial/`

**Do** Bind ACM and the four chip families of M12.10 through separate tables of requests. Keep port settings, modem status, flow control and break handling in the terminal layer. Wake blocked readers and writers on removal.

**Done when** A QEMU usb-serial loopback transfers every byte. Test line coding and control transitions for each family with recorded replies. Exercise the real programming cable in M12.10.

**Must catch** reusing a disconnected port number while an earlier control request can still complete.

**State** open

### M12.43 RTC alarms and watchdogs

**After** M3.23, M4.8, M9.14

**Files** `src/drivers/{rtc,watchdog}.npk`, `tests/linux/rtc_watchdog.c`

**Do** Share CMOS access with the existing civil clock reader. Route alarms to the file interface. Implement the software, i6300esb and TCO watchdogs with explicit ownership, keepalive, timeout, nowayout and magic close semantics. Keep reset trials inside disposable guests or designated test machines.

**Done when** Test hwclock, alarms across midnight, wdctl, owner death, disabling when permitted and a guest reset after missed keepalives. Record the reset cause independently of the stopped guest.

**Must catch** a write containing V followed by a normal keepalive and close. A stale permission to disarm must not survive.

**State** open

### M12.44 A host clock for guests

**After** M3.38, M4.8, M9.14

**Files** `src/nucleus/guest_clock.npk`, `src/drivers/ptp.npk`, `tests/boot/ptp/`

**Do** Use an advertised KVM clock pairing operation or supported virtual clock to capture a cross timestamp. Keep shared storage owned through the last host access. Reject unavailable service and incoherent samples. Expose the device to chrony without changing the monotonic clock.

**Done when** Compare chrony against the host as required in M12.16 and log the clock source, sampling error and worst offset. Test a host with neither service.

**Must catch** publishing the last successful pair after the host refused the next request.

**State** open

### M12.45 ENA queues and reset

**After** M9.3, M9.4, M11.20

**Files** `src/drivers/net/ena.npk`, `src/formats/ena.npk`, `tests/host/ena.npk`

**Do** Use the ENA description linked in M12.20. Negotiate queue limits, DMA width, notifications and optional device-memory headers. Keep the watchdog separate from packet idleness. Quiesce every queue before reinitializing after a lost heartbeat.

**Done when** A simulated device exercises each documented error, queue wrap, link changes, missing heartbeat, reset during transmit and both header placements. Real instances remain on M12.20.

**Must catch** a silent control queue while packet completions still arrive.

**State** open

### M12.46 gVNIC queue formats

**After** M9.3, M9.4, M11.20

**Files** `src/drivers/net/gve.npk`, `src/formats/gve.npk`, `tests/host/gve.npk`

**Do** Use the gVNIC description linked in M12.20. Decode GQI descriptors as big-endian and DQO descriptors as little-endian. Track registered page lists separately from direct addressing. Validate offsets, notification indices and completion lengths. Refuse unsupported combinations before enabling DMA.

**Done when** A simulated device covers the documented error statuses, registration rollback, a page boundary split, link changes and reset. Retain M12.20's tests on real instances.

**Must catch** using an offset from a previous page registration after a reset.

**State** open

### M12.47 Time without a PIT on Hyper-V

**After** M3.39, M4.8, M12.56

**Files** `src/formats/hyperv.npk`, `src/nucleus/{clock,hypercall}.npk`, `tests/host/hyperv_clock.npk`

**Do** Check the hypervisor interface, highest leaf and partition privileges before any synthetic register access. Use the frequency register only with both support and access. Otherwise use a permitted reference counter with bounded calibration. Preserve a no-clock result if neither is available. Keep KVM and native selection unchanged.

**Done when** Fake CPUID and MSR providers cover each permission independently including zero rate, a stuck counter and an absent PIT. Check monotonic readings and timer delivery on a generation 2 guest.

**Must catch** frequency support set with access denied. The register must never be read.

**State** open

### M12.48 VMBus channels

**After** M4.4, M9.3, M12.47

**Files** `src/drivers/hyperv/bus.npk`, `src/formats/hyperv_ring.npk`, `src/nucleus/hypercall.npk`, `tests/host/hyperv_ring.npk`

**Do** Set up the hypercall page and synthetic interrupt controller, negotiate a bus version and track offered channels. Validate lengths and wrapped ring indices before reading. Hold the pages described to the host through channel teardown and release acknowledgement.

**Done when** A simulated host offers, rescinds and repeats channels with transfers outstanding. A generation 2 guest enumerates offers and opens and closes a channel with no leaked pages.

**Must catch** a packet that wraps and advertises more bytes than the ring holds.

**State** open

### M12.49 Storage and network over VMBus

**After** M11.20, M12.5, M12.41, M12.48

**Files** `src/drivers/hyperv/{disk,net}.npk`, `tests/boot/hyperv/`

**Do** Bind the synthetic storage and network offers independently. Use the SCSI core and share the RNDIS parser where the wire format agrees. Keep host receive sections separate from transmit pages. Check offsets, transfer IDs and negotiated versions before returning ownership.

**Done when** Test synthetic SCSI and network peers separately under rescind, reset and reordered completion. Boot from the synthetic disk and obtain a lease on a generation 2 machine before the M12.21 endurance runs.

**Must catch** one receive section returned twice to the host while still in use.

**State** open

### M12.50 Copy the kernel into reserved RAM

**After** M12.25

**Files** `src/formats/kernel_image.npk`, `src/nucleus/loader_probe.npk`, `tests/kernel/loader_test.npk`, `scripts/loader.py`

**Read** [the placement model](#m1225-choose-a-physical-home-for-the-kernel) and [the linker script](../../src/floor/x86_64/kernel.ld)

**Do** Load a second copy of the linked kernel from a PVH module. Check its native ELF header, Xen note and four loads. Keep the loader, active tables and stacks, handoff, modules and firmware out of the destination. Reserve the whole footprint before the first write. Copy file bytes and clear zero fill. Leave the active root alone.

**Done when** compare the destination byte for byte from outside QEMU at 9 MiB plus one page. Check the source and both neighbours. A malformed last load or no fit must leave the destination untouched. Keep the [two-base boot](#m1251-boot-the-kernel-at-a-different-physical-address) and its alias checks ahead of EFI and setup.

**Must catch** skipping the last byte of zero fill when copying into dirty RAM.

**State** done (#107)

**As built** The [loader test](../../tests/kernel/loader_test.npk) receives its own ELF file as the only PVH module. The [decoder](../../src/formats/kernel_image.npk) reads it in place. [The loader](../../src/nucleus/loader_probe.npk) claims the unpublished map, reserves low loader storage, finds space for the four loads, then repeats the survey with the destination included. Only then does it write RAM. The original boot stack and root stay active. A failed load keeps allocation closed.

Run `scripts/boot-test.py 'kernel copy'` with and without `--kvm`. The [host](../../scripts/loader.py) reads the original module descriptor and checks the source, both adjacent pages and the entire destination. It covers a mixed data load and a load with only BSS. A short table, foreign ELF class, mismatched entry, invalid last permission and a valid image too large for RAM all left the dirty bytes intact. Ending the clear one byte early left the last byte of BSS nonzero at both compiler levels. Replay with `scripts/plant.py kernel-tail`.

### M12.51 Boot the kernel at a different physical address

**After** M12.50

**Files** `src/floor/x86_64/{kernel.ld,boot.asm,floor.ll}`, `src/nucleus/{tables,table_probe,physical,boot,loader_probe}.npk`, `scripts/{boot-test,loader,tables,frames}.py`, `tests/kernel/`

**Read** [the address space](../architecture.md#address-space), [the linker script](../../src/floor/x86_64/kernel.ld) and [the placement model](#m1225-choose-a-physical-home-for-the-kernel)

**Do** Reuse the [checked copy](#m1250-copy-the-kernel-into-reserved-ram) and the M12.25 placement checks. Keep the linked virtual addresses stable. Account for the source, active tables and stacks, handoff, modules and firmware. Refuse an invalid segment or no fit before any destination write. Copy file bytes, clear zero fill and reserve the whole destination.

Keep the copy-only cases. The Xen note names the fixed 32-bit PVH entry. It does not supply a second entry for a running 64-bit loader. Establish a separate handoff for the relocated test image. Preserve the boot record before switching. Keep every live table and stack reserved until the last reference to it is gone. Leave ordinary module data non-executable.

Carry the actual base through the temporary and final roots, aliases, frame reservations, symbol lookup and panic bounds. Remove assumptions that subtracting KBASE gives a live physical address outside the fixed PVH path. Leave PVH's ELF note and entry working. Keep page permissions on the image and its aliases consistent.

Try 9 MiB plus one page as in the [host check](../../scripts/check-placement.py). The current [bootstrap](../../src/floor/x86_64/boot.asm) shares a directory of 2 MiB leaves between the high and identity mappings. This displacement breaks that shortcut. In the [final root](../../src/nucleus/tables.npk) and the [independent walker](../../scripts/tables.py), a large leaf needs both virtual and physical alignment.

**Done when** QEMU boots the same test kernel at two physical bases including one away from 1 MiB. Independently check the new mappings, zero fill, code protection, backtrace and free-frame inventory.

**Must catch** a read-only image page whose window alias becomes writable when the physical base moves. Keep the M12.25 test for a module on the last zero-filled page.

**State** done (#108)

**As built** The [PVH test](../../tests/kernel/loader_test.npk) can run at the fixed load address or continue at 9 MiB plus one page. The [64-bit handoff](../patterns.md#running-the-copy) requires the same test image. It checks the copied instructions and constants, verifies the zero fill, transfers the live boot state and resumes at the same linked address. A different instruction left the original root active and memory allocation closed. The Xen note still names only the original 32-bit entry.

[Temporary tables](../../src/nucleus/handoff_tables.npk) map the high image with 4 KiB leaves and leave both images out of the low mapping. A global bit on the last identity leaf blocks activation. The [kernel root](../../src/nucleus/tables.npk) can use a large page only when both addresses are aligned. The [host walker](../../scripts/loader.py) checks both trees and 3 MiB of untouched zero fill. It reconstructs the frame inventory from the ELF, Q35 RAM and the module descriptor. The original loader range stays reserved.

Run `scripts/boot-test.py 'kernel handoff'` with and without `--kvm`. A write through the window faults at the shifted physical address. The trace still names the linked caller. Making the last read-only page writable in the window failed the independent walk at both levels. Replay with `scripts/plant.py moved-alias`.

### M12.52 EFI configuration tables and display

**After** M12.27

**Files** `src/floor/x86_64/efi/`, `src/formats/efi_tables.npk`, `tests/host/efi_tables_test.npk`, `tests/boot/efi/`

**Read** [UEFI system tables](https://uefi.org/specs/UEFI/2.11/04_EFI_System_Table.html) and [graphics output](https://uefi.org/specs/UEFI/2.11/12_Protocols_Console_Support.html)

**Do** Save the system table address and extent, ACPI 2.0 or legacy RSDP and GOP mode for M12.23. Bound the configuration table walk. Validate pitch, colour masks and framebuffer extent. A blit-only mode supplies no linear buffer. Copy data needed after exit, track each allocation and finish every protocol call before the final map.

**Done when** host fixtures reject broken lengths, tables, masks and pitches. OVMF runs with and without a display. Check the ACPI choice and the captured mode against the live configuration. Missing graphics leaves the serial path usable.

**Must catch** calculating the framebuffer extent from visible width when the actual scan line is longer.

**State** done (#111)

**As built** The [entry](../../src/floor/x86_64/efi/start.asm) looks up the first graphics output and copies the mode, its information prefix, the system table and up to 256 configuration entries. It uses storage in the loaded application. The [reader](../../src/formats/efi_tables.npk) checks the header CRC, prefers ACPI 2.0 and derives the byte pitch and masks from the active mode. Neither a missing protocol nor a blit-only mode supplies a linear buffer.

The [OVMF test](../../tests/boot/efi/return.asm) compares the capture with the live tables and a fresh graphics lookup. The [host test](../../scripts/efi_tables.py) checks the resulting addresses and fields. It runs the same decoder as M12.56 on the kernel stack. See the [firmware runs](../../research/2027-01-02-efi.md#configuration-tables-and-current-mode).

A seven-pixel row at four bytes per pixel needs 32 bytes when the scan line holds eight pixels. Using the visible width accepted an 84-byte buffer for three rows. The test expects refusal at both levels. Replay with `scripts/plant.py efi-pitch`.

### M12.53 An initramfs from EFI

**After** M12.52

**Files** `src/floor/x86_64/efi/`, `src/formats/efi_initrd.npk`, `tests/host/efi_initrd_test.npk`, `tests/boot/efi/`

**Read** [UEFI file loading](https://uefi.org/specs/UEFI/2.11/13_Protocols_Media_Access.html) and [the EFI stub interface](https://docs.kernel.org/arch/x86/boot.html)

**Do** Find the Linux initrd media device path and use LoadFile2 with size discovery, a bounded allocation and checked returned length. Distinguish absent from failed. Keep the bytes and every live allocation for M12.23. Release rejected allocations before returning. Finish all protocol calls before the final map.

**Done when** host fixtures reject broken lengths and resized replies. OVMF runs with and without a display, command and initramfs. The requested module bytes and command match the caller's originals after it reuses its buffers.

**Must catch** publishing a module longer than its allocation after a changed second reply.

**State** done (#112)

**As built** The [EFI loader](../../src/floor/x86_64/efi/initrd.inc) looks up the vendor media path before loading. A matched provider must give the same nonzero size twice. The loader caps the request at 64 MiB, saves the page count before reading and releases the full allocation on return to firmware. The [Nitpick decoder](../../src/formats/efi_initrd.npk) gives M12.56 separate spans for the module and all its pages. The kernel and host tests both use it.

The [OVMF manager](../../tests/boot/efi/parent.asm) overwrites its archive before the read returns. The [probe](../../tests/boot/efi/return.asm) reports the live bytes and reclaims the same pages after cleanup on success, two size changes and a read error. See the [firmware runs](../../research/2027-01-02-efi.md#an-initramfs-from-the-boot-manager).

Removing the size check published 8,193 bytes in two pages. Using the wrong boot service missed the installed provider. Both faults failed at both levels. Replay with `scripts/plant.py efi-growth` and `scripts/plant.py efi-path`.

### M12.54 Reserving the EFI kernel destination and page tables

**After** M12.28, M12.51

**Files** `src/floor/x86_64/efi/`, `src/formats/{kernel_image,placement}.npk`, `scripts/make-image.py`, `tests/boot/efi/`

**Read** [Placing the kernel](../patterns.md#placing-the-kernel), [running the copy](../patterns.md#running-the-copy) and [UEFI memory services](https://uefi.org/specs/UEFI/2.11/07_Services_Boot_Services.html)

**Do** Before the final map reserve space for all four loads, the temporary page tables and the kernel stack. Check the placement against the embedded ELF and M12.25. Retain the application, M12.28 storage and every allocation. Check the copy, zero fill and temporary mappings before loading CR3. Release rejected claims on any return to firmware before the first exit attempt.

**Done when** the OVMF probe verifies the copied kernel, owned tables, stack and the whole footprint in the accepted map. Cover no room, a conflicting allocation and a destination crossing the bootstrap limit. Check both optimization levels against the host planner.

**Must catch** a page table covering the last destination page with the wrong physical frame.

**State** done (#114)

**As built** The [loader](../../src/floor/x86_64/efi/kernel.inc) obtains one run for the four loads, including the kernel stack, and fourteen table pages. It checks the extent and live reservations before writing. It checks the copied bytes, zero fill and tables before releasing the map buffer for use by the exit routine. The [test caller](../../tests/boot/efi/exit.asm) exercises exhaustion, a claim across 1 GiB, an overlap with the source and a second allocation at a live address. That same allocation succeeds after release.

The [host check](../../scripts/efi_kernel.py) gives the actual source and claim to the Nitpick placement test and reconstructs every destination byte and table word from the ELF. Both the stable and refreshed maps have to account for the application, workspace, archive, kernel and tables. The [placement probe](../../research/2027-01-02-efi.md#staging-the-kernel) can stop before loading CR3 for this inspection. See [staging the EFI kernel](../patterns.md#staging-the-efi-kernel) for the stack addresses M12.56 needs.

After an EFI build run `scripts/make-image.py -O2 --boot-exit` and repeat at `-O0`. Changing the last high leaf to a neighboring frame made the loader refuse the copy and give the pages back at both levels. Replay with `scripts/plant.py efi-frame`.

### M12.55 Reading the accepted EFI boot record

**After** M12.54

**Files** `src/formats/efi_boot.npk`, `src/floor/x86_64/efi/`, `tests/host/`, `scripts/efi_exit.py`

**Read** [UEFI §7.4.6](https://uefi.org/specs/UEFI/2.11/07_Services_Boot_Services.html), [the boot record](../patterns.md#a-boot-record) and [staging the kernel](../patterns.md#staging-the-efi-kernel)

**Do** Give the kernel a bounded record of the accepted map, successful submission and live allocations. Decode the saved command, tables and optional module into the common snapshot in Nitpick. Validate capacities, ownership and the complete reservation prefix before publication. Keep the exact module span separate from its pages.

**Done when** the same reader on the host consumes the stable and changed OVMF records. Check the UTF-8 command, firmware spans and every free run after reservation against independent expectations. Exercise a missing module, insufficient space, overlapping or missing claims, malformed metadata and a stale key. Keep the kernel boot checks in M12.56.

**Must catch** shortening the live initramfs reservation to the file length when the last page is only partly used.

**State** done (#115)

**As built** The [reader](../../src/formats/efi_boot.npk) checks the retained header against the successful submission and the expected kernel layout. It validates every claimed page against the original descriptor types, including claims spanning several rows. It converts the saved command and validates the tables and module before publishing a common snapshot. The EFI use of `setup_count` preserves the live prefix through [reserve](../../src/formats/reservations.npk).

The [host test](../../tests/host/efi_boot_test.npk) runs on generated cases and the records left in RAM by both real [OVMF exits](../../research/2027-01-02-efi.md#the-accepted-boot-record). It compares every free run and checks the unrounded lengths separately. A stale key paired with the refreshed map failed. Substituting the exact archive bytes for the full page claim lost the tail at both levels. Replay with `scripts/plant.py efi-tail`.

See [the calling sequence](../patterns.md#an-accepted-efi-record). M12.56 moves it onto the kernel stack and retains the stale-key fault on that path.

### M12.56 Entering the kernel after EFI exit

**After** M12.55

**Files** `src/floor/x86_64/`, `src/nucleus/efi_start.npk`, `src/nucleus/efi_root.npk`, `tests/boot/efi/`, `scripts/make-image.py`, `scripts/efi*.py`

**Read** [UEFI §7.4.6](https://uefi.org/specs/UEFI/2.11/07_Services_Boot_Services.html), [the boot record](../patterns.md#a-boot-record) and [the EFI map](../patterns.md#reading-an-efi-memory-map)

**Do** Connect M12.28 and M12.54 to the ordinary application. Finish protocol calls and allocation before the final map. Use `efi_finish` only when returning to firmware before the first exit attempt. Keep the loaded application and the [initramfs record](../patterns.md#loading-an-efi-initramfs) through every attempt. Switch to owned tables and stack. On the kernel stack decode only the accepted map, convert the saved command and validate the tables and initramfs before publishing. Pass every live allocation including the full module pages to [reserve_loader](../../src/formats/reservations.npk) in the live prefix. Include the original system table and any framebuffer. Publish only the exact module bytes.

**Done when** the actual kernel reaches the normal start marker and validates the saved command and reservations in OVMF with both a stable map and an injected allocation. Verify the initramfs bytes and the reservation through the last page with a provider installed. Check the post-exit path makes no boot service calls. Keep the M12.28 refusal and growth tests.

**Must catch** a refreshed descriptor array paired with the previous key on the kernel boot path. Save the kernel fault for nightly replay.

**State** done (#116)

**As built** The [EFI application](../../src/floor/x86_64/efi/start.asm) now starts the ordinary kernel. It checks processor support and stages the kernel before the first map read. After exit the [continuation](../../src/floor/x86_64/efi/enter.inc) sets up the processor, loads the private root and jumps to the high entry. The [kernel](../../src/nucleus/efi_start.npk) validates the accepted record on its own stack and preserves the reservation prefix. It [checks all fourteen table pages](../../src/nucleus/efi_root.npk) before installing the permanent root.

The [entry tests](../patterns.md#entering-from-efi) trap calls through the boot service proxy after exit. They check the command, the exact module and its full pages, and the free ranges on stable and refreshed maps. Run `scripts/make-image.py -O2 --boot-entry` after the EFI build and repeat at `-O0`. The full `--boot` run also checks the ordinary application, the return paths and the exit failures. See the [kernel entry results](../../research/2027-01-02-efi.md#kernel-entry).

Publishing the previous key alongside the refreshed descriptors stopped both kernels before main. Replay with `scripts/plant.py efi-stale`.

### M12.57 GRUB on a BIOS machine

**After** M12.30

**Files** `scripts/setup*.py`, `scripts/loader-tools.sh`, `src/floor/x86_64/{boot.asm,setup/}`, `tests/boot/{loaders,setup}/`, `.github/ci/`

**Read** [the GRUB command pairs](https://www.gnu.org/software/grub/manual/grub/grub.pdf#page=27), [the x86 boot protocol](https://docs.kernel.org/arch/x86/boot.html) and [the GRUB probe](../../research/2027-01-02-setup.md#grub-on-the-bios-path)

**Do** Pin GRUB and use the pinned SeaBIOS. Build temporary BIOS media without root. Boot the checked setup image and the same archive with both command pairs. Record the actual entry independently of the requested command. Compare the physical zero page, command, module contents and reservations with the kernel's copy. Keep the signature check and account for the direct handoff observed in M12.30.

**Done when** the real-mode route reaches the normal report at both levels, with its module pages held. Prove where the direct route entered and whether the signature was present before decoding. A rejected record must never reach main. Keep the EFI loaders, cross-loader comparisons and five physical machines in M12.1.

**Must catch** silently substituting the real-mode command pair for the direct pair, even when that preserves the requested text and module.

**State** done (#119)

**As built** The [GRUB BIOS tests](../patterns.md#checking-the-grub-bios-entry) use GRUB 2.12-1ubuntu7 with SeaBIOS 1.17.0. The `linux16` pair reaches the normal report. The `linux` pair enters setup32 with a zero `boot_flag` and stops before publishing a record. The [test ROM](../../research/2027-01-02-setup.md#checking-both-grub-commands) reproduces that refusal. Restoring only the file signature in a separate control copy yields the normal report and the expected free pages.

Substituting the real-mode commands for the direct pair left the menu label, command and archive unchanged. The real-mode workspace exposed the wrong entry at both levels. Replay with `scripts/plant.py grub-entry`.

### M12.58 EFI boot managers

**After** M12.56, M12.57

**Files** `scripts/efi*.py`, `scripts/make-image.py`, `scripts/loader-tools.sh`, `tests/boot/loaders/`, `.github/ci/`

**Read** [GRUB chainloader](https://www.gnu.org/software/grub/manual/grub/grub.pdf#page=85), [boot loader entries](https://uapi-group.org/specifications/specs/boot_loader_specification/), [systemd-boot configuration](https://www.freedesktop.org/software/systemd/man/255/loader.conf.html), [EFI loaded images](https://uefi.org/specs/UEFI/2.11/09_Protocols_EFI_Loaded_Image.html) and [the EFI entry tests](../patterns.md#entering-from-efi)

**Do** Start the ordinary PE application through GRUB EFI and systemd-boot with pinned packages and firmware on disposable FAT volumes. Keep the manager at the fallback path and the kernel elsewhere. Confirm the selected route and command. Give systemd-boot an initramfs. Compare with a boot that supplies the option without a provider. Check the accepted record, published reservations and free pages against each guest's own map.

**Done when** both managers start the same kernel at both optimization levels. The host verifies ACPI, the display when present and every delivered archive byte and page. Keep the direct firmware and synthetic service checks. Leave cross-protocol comparisons and five physical machines in M12.1.

**Must catch** a correct-looking initrd option without the expected LoadFile2 payload, even when the kernel reaches its normal startup message.

**State** done (#120)

**As built** [GRUB EFI and systemd-boot](../../research/2027-01-02-efi.md#efi-boot-managers) start the same application with and without VGA. The [runner](../patterns.md#testing-efi-boot-managers) checks the accepted map and live reservations against guest memory and compares every free range. All three configurations pass the same command. Only the systemd-boot Linux entry supplies the archive.

Replacing the `initrd` directive with a literal option preserved the command and allowed normal startup. The missing two-page allocation failed the check at both levels. Replay with `scripts/plant.py efi-option`.

### M12.59 Comparing loader handoffs

**After** M12.58, M2.2, M2.17, M2.4

**Files** `scripts/boot_*.py`, `scripts/make-image.py`, `scripts/setup*.py`, `scripts/efi*.py`, `scripts/test-loader.py`, `tests/boot/loaders/`

**Read** [PVH](../patterns.md#a-boot-record), [x86 setup](https://docs.kernel.org/arch/x86/boot.html), [EFI managers](../patterns.md#testing-efi-boot-managers), [reservations](../../src/formats/reservations.npk) and [early allocations](../../src/formats/early_frames.npk)

**Do** Compare the ordinary kernel through PVH, the three setup entries, BIOS GRUB, direct OVMF, GRUB EFI and systemd-boot. Supply one command and archive wherever the route allows. Check any loader additions explicitly. Check each source record, published copy, reservations and free ranges before predicting the first allocations. Keep the existing refusal and firmware retry tests.

**Done when** both levels agree on the common data. Each root and its first 256 permanent children follow the allocation policy for that guest's own available pages. Check the frame table backing as well. Leave the five physical maps in M12.1.

**Must catch** placing the first page table one free page late, even if the kernel reaches its normal report with unchanged free ranges.

**State** done (#121)

**As built** The [thirteen comparison boots](../../research/2027-01-02-handoffs.md) use the same checked ELF and archive at each level. The [host](../patterns.md#comparing-loader-handoffs) checks the exact command for each route, the source rows, the published record and the reservations in bytes. It predicts the root and permanent children from the reconstructed free runs, checks the frame table backing and verifies the frozen grants against ownership records.

Moving the first grant by one free page preserved startup and the initial free runs. Both PVH boots failed the independent root check. Replay with `scripts/plant.py first-root`.

### M12.60 Capturing and replaying firmware memory maps

**After** M2.1, M12.59

**Files** `scripts/firmware_map.py`, `scripts/check-firmware-map.py`, `tests/host/firmware_map_test.npk`, `tests/data/memmap/`

**Read** [M2.1](02-memory.md#m21-the-map-of-memory), [the resolver](../../src/formats/memory_map.npk) and the three attributes in each directory of `/sys/firmware/memmap` on a running Linux system.

**Do** Keep the original start, inclusive end and type with each index. Record the machine, date, source and redactions. Reject incomplete or changing inputs. Convert the inclusive end once with checked arithmetic. Treat unknown labels as unavailable. Use the ordinary resolver and an independent model of the source intervals.

**Done when** the host tests at both levels check every region, claim, free run and total. Include a captured virtual control, overlapping and touching ranges, the last address and more than 512 free runs. The five physical machines still belong to M12.1.

**Must catch** dropping the last byte of a reservation and making a page available.

**State** done (#122)

**As built** Use the [standalone collector](../../scripts/firmware_map.py) on a running Linux machine. The [replay](../patterns.md#replaying-a-firmware-memory-map) compares every region, claim, run and total before boot reservations. Both optimization levels accept the [KVM control](../../tests/data/memmap/README.md) in either order. No physical machine is credited by this card.

The [fault](../../tests/faults/m12.60-inclusive-end.toml) turned the final byte of a reservation into free RAM. Both builds rejected the extra page with exit 11.

### M12.61 USB configuration structure and alternate settings

**After** M1.8

**Files** `src/formats/usb.npk`, `tests/host/usb_test.npk`, `scripts/check-usb.py`

**Read** [USB 2.0](https://www.usb.org/document-library/usb-20-specification), chapter 9, especially sections 9.5 and 9.6, and [bytes from outside](../patterns.md#bytes-from-outside).

**Do** Decode a complete device descriptor and walk one complete configuration in a stable copy. Bound every descriptor by the returned total. Skip extensions and unknown descriptors by their declared lengths. Check interface numbers, default and alternate settings, endpoint counts and ownership before returning a view. Control endpoints use both directions.

**Done when** both host builds check every prefix of small examples, a descriptor above byte 255, exhausted scratch space, unknown types, repeated endpoints, different alternates and malformed tails. No endpoint of an unselected setting is returned. M12.62 handles language IDs and strings. M12.63 checks speeds and companions. M12.39 retains integration of the readers, the hundred real captures and the hour of generated inputs before binding.

**Must catch** a descriptor of length zero in a configuration with a correct total, after a complete default setting.

**State** done (#123)

**As built** The [reader](../../src/formats/usb.npk) checks the entire configuration in one pass with four scratch words per interface. It records every alternate in a bitmap and keeps endpoint ownership across settings. [Selection](../patterns.md#reading-a-usb-configuration) borrows the original copy. Only the endpoints of the requested setting are visible through `usb_endpoint`.

The [host cases](../../scripts/check-usb.py) reach 65,535 bytes, 255 interfaces and all 256 alternate values in separate examples. They include controls in both directions and check offsets from construction. A [separate replay](../../research/2027-01-02-usb.md) covers ten settings in five published examples. The [fault](../../tests/faults/m12.61-usb-zero.toml) advanced two bytes on a zero length after a complete setting. Both builds then accepted the malformed copy and the test caught the unexpected success.

### M12.62 USB language IDs and counted strings

**After** M12.27, M12.61

**Files** `src/formats/{usb,utf16,efi_options}.npk`, `tests/host/usb_string_test.npk`, `scripts/check-usb-strings.py`

**Read** [USB 2.0](https://www.usb.org/document-library/usb-20-specification) §9.6.7, [USB 3.2 revision 1.1](https://www.usb.org/document-library/usb-32-revision-11-june-2022) §9.6.9, [Unicode chapter 3](https://www.unicode.org/versions/Unicode16.0.0/core-spec/chapter-3/) and [EFI commands](../patterns.md#keeping-the-efi-command).

**Do** Read the language IDs in descriptor zero separately from the ordinary strings. Require a complete bounded copy. Decode UTF-16LE to counted UTF-8 in caller storage. Preserve every scalar including zero. On a bad length, invalid encoding or insufficient space leave the output unchanged. Share the conversion with EFI and keep EFI's own size and terminator rules.

**Done when** both host builds agree with a separate codec for every Unicode scalar, reject isolated surrogates and every proper prefix of small descriptors, and check the longest language list, the largest UTF-8 result and short buffers. Repeat the EFI option tests and OVMF boots at both levels. M12.63 checks speeds and companions. M12.39 still requires integration, the hundred captures and the hour of generated inputs.

**Must catch** silently dropping a final U+0000 from a USB string as if it terminated an EFI command.

**State** done (#124)

**As built** The [USB reader](../../src/formats/usb.npk) returns each raw language ID by position. For a nonzero request index it returns the exact UTF-8 length or `NIL`. A 254-byte descriptor can require up to 378 bytes of output. The [converter](../../src/formats/utf16.npk) verifies the complete copy and output size on the first pass. [EFI](../../src/formats/efi_options.npk) bounds its own output slice and permits a final terminator. [USB](../patterns.md#reading-usb-strings) counts every scalar including U+0000.

The [host test](../../scripts/check-usb-strings.py) checks every scalar and all isolated surrogates at both levels. The [comparison](../../research/2027-01-02-usb.md#counted-strings-and-efi-commands) repeats the same inputs with the previous EFI reader. Applying the [wrong zero rule](../../tests/faults/m12.62-usb-terminator.toml) shortened a two-byte result to one byte. Both builds detected the length mismatch at exit 6.

### M12.63 USB packet sizes and service intervals

**After** M12.61

**Files** `src/formats/usb.npk`, `tests/host/usb_pipe_test.npk`, `scripts/check-usb-pipes.py`

**Read** [USB 2.0](https://www.usb.org/document-library/usb-20-specification) §§5.5–5.9, 8.3.2.2 and 9.6, [USB 3.2 revision 1.1](https://www.usb.org/document-library/usb-32-revision-11-june-2022) §§4.4, 9.6 and 9.7 and [configuration selection](../patterns.md#reading-a-usb-configuration).

**Do** Take the negotiated link speed explicitly. Check endpoint zero, then the packet size and interval of every endpoint across all settings. Interpret high-speed transactions and SuperSpeed bursts, streams and periodic byte counts. Bind each SuperSpeed and SuperSpeedPlus isochronous companion to its immediate predecessor. Return only the requested setting's pipe with checked units. Leave the raw reader available before speed checks.

**Done when** both host builds cover low, full, high and Enhanced SuperSpeed, size and interval boundaries, the default and alternate settings, companions missing, separated, short, repeated or misplaced, and every encoded packet word for a high-bandwidth endpoint. Reject an invalid unselected setting before exposing any pipe. M12.39 retains integration, the hundred real captures and the hour of generated inputs before binding.

**Must catch** treating the two-bit value 3 in a high-speed periodic packet size as four transactions in one microframe.

**State** done (#125)

**As built** The [reader](../../src/formats/usb.npk) checks the negotiated speed against endpoint zero and all endpoints of every alternate. Each SuperSpeed endpoint consumes its own companion, including any extension bytes. The [checked view](../patterns.md#checking-usb-pipes) keeps the speed and borrows the configuration. A lookup copies the endpoint limits, including bytes per service interval and the requested period in microseconds.

The [host test](../../scripts/check-usb-pipes.py) covers every endpoint zero code at each speed and every packet word for a high-speed interrupt endpoint. The [replay](../../research/2027-01-02-usb.md#pipe-limits-at-the-negotiated-speed) checks the published devices at their reported connection speeds. The [planted fault](../../tests/faults/m12.63-usb-transactions.toml) allowed four transactions in one microframe. Both builds caught the unexpected success at exit 5. M12.39 still needs to connect the readers, resolve string references and feedback relationships, and check power before binding.

### M12.64 USB power, associations, feedback and string references

**After** M12.62, M12.63

**Files** `src/formats/usb.npk`, `tests/host/usb_bind_test.npk`, `scripts/check-usb-bind.py`

**Read** [USB 2.0](https://www.usb.org/document-library/usb-20-specification) §§5.12.4, 9.6.3, 9.6.6 and 9.6.7, [USB 3.2 revision 1.1](https://www.usb.org/document-library/usb-32-revision-11-june-2022) §§9.6.3, 9.6.4, 9.6.6 and 9.6.9, and [USB pipe checks](../patterns.md#checking-usb-pipes).

**Do** Connect the device, configuration, pipe and string readers into a single binding check before exposing a configuration to drivers. Validate configuration attributes and scale `bMaxPower` by the negotiated link speed (2 mA at USB 2.0 speeds, 8 mA at Enhanced SuperSpeed) against the caller's power budget. Validate Interface Association Descriptors (type 11): minimum length, nonzero count and class, bounded disjoint interface ranges and contiguous placement immediately before their interfaces. Check reserved bits in endpoint `bmAttributes`, verify explicit and implicit isochronous feedback relationships and feedback packet minimums, and resolve feedback targets for data endpoints. Collect deduplicated nonzero string references across the device, configuration, associations and interface settings, and select a language ID from descriptor zero.

**Done when** both host builds check configuration attributes, 2 mA and 8 mA power budgets across speeds, IAD bounds, overlaps and ordering, endpoint reserved bits, explicit and implicit feedback pairing (including multi-endpoint ascending numbers and cross-interface implicit feedback within a function), string index collection and language selection. Compiler tests refuse returning a binding view backed by local storage or modifying checked binding fields. M12.39 retains the hundred physical device captures and the hour of generated inputs before driver binding.

**Must catch** scaling `bMaxPower` by 2 mA instead of 8 mA at Enhanced SuperSpeed so a configuration that exceeds the port budget is accepted.

**State** done (#126)

**As built** The [binding check](../../src/formats/usb.npk) runs `usb_pipes` first, validates configuration `bmAttributes` and scales `bMaxPower` by 2 mA at USB 2.0 speeds and 8 mA at Enhanced SuperSpeed against the caller's `budget_ma`. It validates Interface Association Descriptors (type 11) for length, nonzero count and class, bounds, disjointness and contiguous placement immediately before their interfaces, checks reserved bits in endpoint `bmAttributes`, verifies explicit and implicit isochronous feedback pairs and minimum feedback packet sizes, and exposes lookups through the [checked binding view](../patterns.md#binding-a-usb-configuration). It also deduplicates nonzero string indices across device, configuration, association and interface descriptors and chooses a language ID from descriptor zero.

The [host test](../../scripts/check-usb-bind.py) passes 5,091 cases at both optimization levels (and 14,797 cases with `--generated 5000`), including all 256 `bmAttributes` and `bMaxPower` values, 255 and 256 IADs, multi-endpoint ascending feedback numbers and cross-interface UAC2-style implicit feedback. Both builds also match the three virtual USB devices on the development guest without crediting them toward M12.39. Scaling SuperSpeed `bMaxPower` by 2 mA instead of 8 mA let a 400 mA configuration pass a 150 mA budget and failed both builds with exit 5; replay with `scripts/plant.py usb-power`. M12.39 retains the hundred physical device captures and the hour of generated inputs before driver binding.

### M12.65 HID report descriptor items, state and bounded layout

**After** M1.8

**Files** `src/formats/hid.npk`, `tests/host/hid_test.npk`, `scripts/check-hid.py`

**Read** [Device Class Definition for HID 1.11](https://www.usb.org/document-library/device-class-definition-hid-111) §§5.8 and 6.2.2, and [bytes from outside](../patterns.md#bytes-from-outside).

**Do** Decode HID short and long items from a bounded byte slice with explicit bounds on Global `Push`/`Pop` stack depth, collection nesting, usage ranges, report count, field count, field width and total report bits. Track bit offsets per `(direction, report_id)` independently, forbid mixing unnumbered reports with Report IDs, advance offsets for Constant padding without emitting data fields, and reset Physical limits to Logical when both are zero. Return a checked `Layout` view borrowing caller-owned `Report`, `Field` and `UsageRange` buffers without heap allocation, plus lookup helpers for report byte length, `(direction, report_id)` and field usages.

**Done when** both host builds check short and long items, every truncation of keyboard, mouse, tablet and numbered-report examples, invalid pops and unclosed collections, delimiter rules, 32-bit extended usages, overflow-prone counts and widths including 2³¹-bit fields, exhausted caller buffers and generated inputs. Compiler tests refuse returning a `Layout` backed by local storage or modifying sealed layout fields. Report bit extraction against recorded reports, the 50 real device descriptions in M12.8 and the hour of generated inputs remain ahead in M12.40.

**Must catch** multiplying a large report count by the field width before checking the remaining report bit bound.

**State** done (#127)

**As built** The [HID parser](../../src/formats/hid.npk) decodes HID 1.11 short and long items into caller-owned `Report`, `Field` and `UsageRange` buffers without heap allocation. It bounds Global `Push`/`Pop` depth at 16, collection nesting at 16, usage range width at 4,096, Data element width at 32 bits and each `(direction, report_id)` report at 65,536 bits. It checks both operands against the remaining bit budget before multiplying, forbids mixing unnumbered reports with Report IDs, advances bit offsets for Constant padding without emitting Data fields, resets zero Physical bounds to Logical, and ties the returned [Layout view](../patterns.md#reading-a-hid-report-descriptor) to all three caller slices.

The [host test](../../scripts/check-hid.py) passes 693 default cases and 10,437 cases with `--generated 5000` at both optimization levels, including every truncation of the guest QEMU USB tablet, boot keyboard and sensor descriptors, delimiter sets, 32-bit extended usages and 2³¹-bit fields. A [separate sweep](../../research/2027-01-02-hid.md) checked 118,944 adversarial byte strings at both levels with zero traps and identical accept/reject counts. Multiplying `size *% count` before checking the remaining bit bound accepted a wrapping report count and failed both builds with exit 5; replay with `scripts/plant.py hid-multiply`. M12.40 still needs report value extraction against recorded reports, the 50 physical descriptions in M12.8 and an hour of generated inputs.

### M12.66 HID report value extraction and encoding

**After** M12.65

**Files** `src/formats/hid.npk`, `tests/host/hid_report_test.npk`, `scripts/check-hid-reports.py`

**Read** [Device Class Definition for HID 1.11](https://www.usb.org/document-library/device-class-definition-hid-111) §§5.8, 6.2.2.5 and 8.1, and [reading a HID report descriptor](../patterns.md#reading-a-hid-report-descriptor).

**Do** Match received report packets against a parsed `Layout` by direction, Report ID prefix (when numbered) and complete byte length. Extract arbitrary 1- to 32-bit fields across byte boundaries in LSB-first little-endian order, sign-extending two's-complement fields when `logical_min < 0` and reporting `in_range` and `null_state`. Resolve active Array element usages relative to `logical_min` while ignoring out-of-range and null values. Initialize and encode Output and Feature reports without disturbing neighbouring bits or silently truncating values.

**Done when** both host builds check recorded keyboard, mouse, QEMU USB tablet, multi-ID composite and unaligned 1- to 32-bit reports across every bit offset 0..7, signed and unsigned extremes, Null State handling, short and mismatched packets, and round-trip encode/decode sweeps. M12.40 retains the 50 real device descriptions in M12.8 and the hour of generated inputs.

**Must catch** returning a negative signed report field as an unsigned bit pattern instead of sign-extending it from `bit_size`.

**State** done (#128)

**As built** The [HID reader](../../src/formats/hid.npk) matches received packets by direction, leading Report ID (when numbered) and complete byte length (`hid_report_match`), extracts arbitrary 1- to 32-bit fields across byte boundaries in LSB-first little-endian order (`hid_read_value`) with two's-complement sign extension when `logical_min < 0` plus `in_range` and `null_state` flags, resolves active Array usages relative to `logical_min` (`hid_read_array_usage`), and zero-initializes and encodes reports without disturbing neighbouring bits (`hid_init_report`, `hid_write_value`).

The [host test](../../scripts/check-hid-reports.py) passes 784 default cases and 10,092 cases with `--generated 5000` at both optimization levels, covering the guest QEMU USB tablet, boot keyboard Input and Output LED reports, multi-ID Consumer Control Null State and Feature reports, and all 512 combinations of bit offset 0..7, width 1..32 and signed/unsigned encoding flanked by canary fields. Omitting sign extension on negative `logical_min` caused negative wheel and axis values to decode as positive integers and failed both builds with exit 6; replay with `scripts/plant.py hid-sign`. M12.40 retains the 50 real device descriptions in M12.8 and the hour of generated inputs.

### M12.67 Capturing, replaying and fuzzing USB descriptors

**After** M12.61, M12.62, M12.63, M12.64

**Files** `scripts/usb_capture.py`, `scripts/check-usb-captures.py`, `scripts/test-usb-capture.py`, `tests/host/usb_capture_test.npk`, `tests/data/usb/`, `tests/fuzz/usb.py`

**Read** [USB 2.0](https://www.usb.org/document-library/usb-20-specification) §§9.5–9.6, [USB 3.2 revision 1.1](https://www.usb.org/document-library/usb-32-revision-11-june-2022) §9.6, Linux sysfs `/sys/bus/usb/devices/*/descriptors` and `speed`, [M12.60](#m1260-capturing-and-replaying-firmware-memory-maps) and [M5.22](05-first-programs.md#m522-scripts-and-interpreter-lookup).

**Do** Write a standalone Linux collector that reads each USB device's raw `descriptors` blob and `speed` from sysfs twice, rejects changing, incomplete or structurally mismatched captures, omits serial numbers and hostnames, records provenance and an integrity digest, and outputs TOML. Replay every saved capture in `tests/data/usb/` through the full USB parser stack (device, configuration, settings, endpoints, pipes, power, associations, feedback and string references) alongside an independent Python model, checking every single-byte truncation of each captured device and configuration. Write a reproducible fuzzer covering all USB host readers and arbitrary mutated/random inputs at both optimization levels, checking zero traps, untouched canary buffers, cross-layer invariants and identical `-O0` and `-O2` outcomes.

**Done when** unit tests reject incomplete, changing, malformed and tampered captures; both host builds replay the virtual KVM guest control and every single-byte truncation; and the fuzzer runs for at least one hour at both optimization levels with the seed, command, machine, date and results recorded. The 100 real physical device captures still belong to M12.39 and M12.7.

**Must catch** decoding a SuperSpeed (`5000`) capture at High Speed (`480`), breaking endpoint-zero and companion validation on the captured root hub.

**State** in work (m12.67/usb-capture-fuzz)
