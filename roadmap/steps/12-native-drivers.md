# M12: Drivers in Nitpick for real hardware

Classes of devices with a public standard, so that one driver serves the devices of all makers: disks, USB, and the network cards that most machines have.

**Ends with**: npkos on a real computer (started by GRUB, or with its devices passed into QEMU) uses its disk, keyboard, mouse, USB sticks and wired network with native drivers.

**Read first**: [Devices and drivers](../architecture.md#devices-and-drivers) and all of [M9](09-devices.md). The manual that a card names is the source. FreeBSD's and OpenBSD's drivers may be read to find out about broken hardware; name them in the file, and keep their notice if the code follows them closely.

All of these can be developed in QEMU, which emulates each controller of this milestone but the Realtek cards. The last card tries them on real ones. A driver for a device that can be pulled out must end cleanly at any moment: reading `0xffffffff` from a register means that it is gone.

### M12.1 NVMe

**After** M9.6, M9.4

**Files** `src/drivers/nvme/*.npk`, `src/formats/nvme.npk`, `tests/host/nvme.npk`

**Read** the [NVM Express base specification](https://nvmexpress.org/specifications/), chapters on controller properties, queues and the identify command; the PCIe transport specification

**Do** Reset the controller (`CC.EN` 0, wait for `CSTS.RDY` 0 within the time that `CAP.TO` names), the admin queue, enable, identify the controller and its namespaces, as many queues as processors, each with its vector. Entries of 64 bytes to submit and 16 to complete, with a phase bit; doorbells at `0x1000`. Pages in two pointers and lists (PRP). Read, write, flush, discard (dataset management), write zeros, FUA; limits from `MDTS`.

Errors: a command without an answer after 30 seconds is aborted, then the controller is reset, and its requests are started again or fail. Shutdown before power goes (`CC.SHN`). Temperature and health for `nvme-cli` through the admin `ioctl`s, which only a user with rights may use, and only for commands on a list.

**Done when** `fio` verifies for 10 minutes in QEMU; reading in random order with 32 on their way costs less than twice Linux's time; `nvme list` and `smart-log` work.

**Must catch** a completion with a number that nobody waits for.

**State** open

### M12.2 SATA

**After** M12.1

**Files** `src/drivers/ahci/*.npk`, `src/formats/ata.npk`, `tests/host/ata.npk`

**Read** "Serial ATA AHCI 1.3.1 Specification" from Intel; the ATA command set, ACS-3

**Do** Take the controller over from the firmware, find ports with a device, spin up, identify. Command lists of 32, frames, tables of memory. Native command queuing, 48-bit addresses, flush, `DATA SET MANAGEMENT` for discard, FUA. Errors: read the log page 10h, start the port again, slow down from 6 to 3 Gbit/s if it keeps happening. Disks that come and go. CD drives through packets come with M12.3.

**Done when** `fio` verifies in QEMU with 1 and 32 commands at once; pulling a disk out in QEMU's monitor fails its requests and nothing else.

**Must catch** a port that is started before its engine has stopped.

**State** open

### M12.3 SCSI

**After** M9.7

**Files** `src/drivers/scsi/{core,disk,cd,generic}.npk`, `src/drivers/virtio/scsi.npk`, `src/formats/scsi.npk`, `tests/host/scsi.npk`

**Read** the virtio standard, 5.6; the SCSI commands in Seagate's freely available "SCSI Commands Reference Manual"

**Do** USB sticks, CD drives and the disks of many clouds speak SCSI. Find units (`REPORT LUNS`, `INQUIRY`), size and block size, read and write with 10, 16 and 32 bytes, flush, unmap, sense data and what to do for each kind. `sda`, `sr0`, and `SG_IO` on both and on `/dev/sg0`, with a list of the commands that users without rights may send.

First through `virtio-scsi`, then `ahci` for CD drives.

**Done when** `fio` verifies on `virtio-scsi`; `sg_inq`, `sdparm` and `smartctl` work; a CD image in QEMU can be mounted and changed.

**Must catch** sense data that says "again", handled as an error.

**State** open

### M12.4 The USB controller

**After** M9.4

**Files** `src/drivers/usb/xhci/*.npk`, `tests/host/xhci_ring.npk`

**Read** Intel's "eXtensible Host Controller Interface for USB", 1.2

**Do** Registers for capabilities, operation, runtime and doorbells; take over from the firmware; scratch pages; rings of entries of 16 bytes with a cycle bit, for commands, events and each endpoint; contexts of 32 or 64 bytes; ports for USB 2 and 3 and how they pair. Commands: enable a slot, address, configure, evaluate, reset, stop. Transfers of the four kinds, large ones in chains, streams for UASP. Interrupts are held back by 40 µs.

The older controllers (EHCI and before) aren't planned: machines since about 2015 don't need them.

**Done when** in QEMU a device on each port gets an address and answers with its descriptor, 10,000 times plugged in and out by a script.

**Must catch** an event for a transfer that has been taken back.

**State** open

### M12.5 USB devices and hubs

**After** M12.4, M9.14

**Files** `src/drivers/usb/{core,hub,files}.npk`, `src/formats/usb.npk`, `tests/host/usb.npk`, `tests/data/usb/`

**Read** USB 2.0, chapters 8, 9 and 11; USB 3.2, chapter 10

**Do** Reset, address, descriptors, choose a configuration, find a driver for each interface. The descriptors come from the device, which can be an attack in a plug: every length is checked, nothing nests deeper than 6. Hubs with up to 5 between, power, overcurrent, devices that need a second try, languages of texts, sleep of unused devices off at first.

`/dev/bus/usb/BBB/DDD` with its `ioctl`s, so that `libusb` works, and with it scanners, phones, programmers and printers.

**Done when** `lsusb -t -v` agrees with a Linux guest that has the same devices; the parser survives an hour of fuzzing and the descriptors of 100 real devices; `usbredir` passes a real device through.

**Must catch** a descriptor of length 0.

**State** open

### M12.6 Keyboards, mice and game controllers

**After** M12.5, M9.11

**Files** `src/drivers/usb/hid.npk`, `src/drivers/input/hid.npk`, `src/formats/hid.npk`, `tests/host/hid.npk`, `tests/data/hid/`

**Read** "Device Class Definition for HID 1.11", and the "HID Usage Tables" from usb.org

**Do** The description of the reports is a small language: items that push, pop and repeat. Turn it into a list of fields (where, how many bits, which use, which range), with limits for each number. Fields become events of [M9.11](09-devices.md): keys, buttons, axes, wheels with high resolution, several fingers on touch devices, and lights in the other direction. `/dev/hidraw0`.

The parser is separate from USB, because Bluetooth, I²C and `uhid` use it as well.

**Done when** 50 descriptions of real devices give the same capabilities as on Linux (`evtest`); keyboard, mouse and tablet of QEMU work; an hour of fuzzing.

**Must catch** a field that is said to have 2³¹ bits.

**State** open

### M12.7 USB sticks and disks

**After** M12.5, M12.3

**Files** `src/drivers/usb/{storage,uas}.npk`

**Read** "USB Mass Storage Class Bulk-Only Transport", 1.0; "USB Attached SCSI", from usb.org and T10

**Do** The simple protocol: a wrapper of 31 bytes, the data, a status of 13 bytes, with its rules for resets, which many sticks get wrong. Then UASP with streams. Both are carriers for M12.3. When the stick is pulled out while mounted, its requests fail, and the file system says so once.

**Done when** `fio` verifies on both of QEMU's devices, and on three real sticks by pass-through; pulling out at any time does no harm.

**Must catch** a status with the number of another command.

**State** open

### M12.8 Network and serial ports over USB

**After** M12.5, M11.3

**Files** `src/drivers/usb/{cdc_net,cdc_serial,serial_chips}.npk`

**Read** the CDC specifications for ECM, NCM and ACM from usb.org; Microsoft's RNDIS documentation

**Do** Network: ECM, NCM, and RNDIS for phones. So an unsupported laptop gets a network through a cheap adapter or a phone. Serial: ACM for modems and boards, and the common chips FTDI, CP210x, CH340 and PL2303 as `ttyUSB0`, with speeds, control lines and breaks.

**Done when** QEMU's `usb-net` and `usb-serial` work; a real phone shares its connection; an Arduino can be programmed.

**Must catch** a frame in an NCM block whose offset lies outside.

**State** open

### M12.9 PS/2

**After** M9.11, M4.2

**Files** `src/drivers/input/i8042.npk`, `src/drivers/input/{ps2_keyboard,ps2_mouse}.npk`

**Do** Ports `0x60` and `0x64`, both channels, tests, translation off if possible, set 2 of the key codes with `e0` and `e1`. Mice with wheel and five buttons; touchpads in their simple mode as a mouse. Laptops still have their keyboard here. The controller also restarts a machine.

The key combination for the functions of [M3.12](03-threads-and-time.md) works from here on.

**Done when** QEMU's default keyboard and mouse work without virtio and USB; a script sends every key.

**Must catch** a byte that is lost between two parts of a key: the state must recover.

**State** open

### M12.10 Network cards from Intel

**After** M11.19, M9.4

**Files** `src/drivers/net/intel/{e1000e,igb,igc}.npk`

**Read** Intel's data sheets for the 82574, 82576, I210 and I225/I226

**Do** The three families that desktops, laptops and small servers have. They resemble each other: registers, rings of descriptors, the management of the physical layer, address from the EEPROM. Reset, link and its speed, receive and send with checksums and segments, several queues, statistics, `ethtool`, groups. Wake on LAN and sleeping links with [M18.5](18-real-machines.md).

Put what they share into one module, as pure functions over the layout of descriptors.

**Done when** all three work in QEMU (`e1000e`, `igb`; `igc` on real hardware) with `iperf3` for an hour in both directions; the link goes down and up again.

**Must catch** a ring that is full and overwrites a descriptor in use.

**State** open

### M12.11 Network cards from Realtek

**After** M12.10

**Files** `src/drivers/net/realtek.npk`

**Read** the data sheet of the RTL8111B/8168B; FreeBSD's `re` and OpenBSD's `rge` drivers, both under the BSD license, for the many versions

**Do** The most common chips on cheap mainboards: RTL8111/8168 with 1 Gbit/s and RTL8125 with 2.5. There is no complete manual, so this driver follows the BSD ones, and says so with their notices. Recognize versions by the register for the configuration; those that need a firmware file ask for it ([M13.9](13-linux-drivers.md)) and run without it if possible.

QEMU has none of them: develop on real hardware by VFIO.

**Done when** two real cards of different versions run `iperf3` for an hour.

**Must catch** a version that isn't known: refuse it, and name it in the log.

**State** open

### M12.12 Memory cards

**After** M9.6

**Files** `src/drivers/sd/*.npk`

**Read** the "SD Host Controller Simplified Specification" and the "Physical Layer Simplified Specification" from the SD Association

**Do** Cards in laptops and the built-in memory (eMMC) of cheap ones: find the voltage, the relative address, the bus width, the speeds up to UHS-I and HS400 with tuning, transfers with ADMA2, cards that come and go. `mmcblk0`.

**Done when** QEMU's `sdhci-pci` verifies with `fio`; a real reader in a laptop works.

**Must catch** a card that is removed while tuning.

**State** open

### M12.13 The small things of a PC

**After** M9.14

**Files** `src/drivers/{rtc,watchdog,sensors}.npk`

**Read** the MC146818 data sheet; Intel's chipset manuals for the TCO timer; `rtc(4)`; Linux's [watchdog interface](https://docs.kernel.org/watchdog/watchdog-api.html)

**Do** `/dev/rtc0` with alarms, so that `hwclock` and sleeping until a time work. `/dev/watchdog` for the timer in Intel's chipsets and QEMU's `i6300esb`, plus one in software. Temperatures of processors (`coretemp`, `k10temp`) and the common chips on mainboards in `/sys/class/hwmon`. The speaker, for a beep.

**Done when** `hwclock`, `sensors` and `wdctl` work; a machine whose program stops feeding the watchdog restarts.

**Must catch** a watchdog that is closed without the letter `V` and stops.

**State** open

### M12.14 On real devices

**After** M12.1, M12.2, M12.7, M12.10

**Files** `tests/machines/`, `scripts/pass-through.sh`

**Do** Pass real devices into QEMU with VFIO and run the same tests as with emulated ones, on a developer's machine. A list in `tests/machines/devices.tsv`: maker, numbers, version, which tests passed, date. Then start npkos directly on a machine with GRUB (Multiboot or a small loader; [M18.1](18-real-machines.md) does it properly).

Real devices are slower, faster, and wrong in other ways than QEMU's. Each finding becomes a test with a made-up device, if possible.

**Done when** at least three disks, two USB controllers and two network cards are on the list.

**Must catch** nothing new: the tests are those of the other cards.

**State** open
