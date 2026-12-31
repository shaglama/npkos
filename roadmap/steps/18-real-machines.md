# M18: Real computers

npkos starts from a USB stick on ordinary PCs and laptops, uses what the firmware offers, saves power, sleeps and wakes up.

**Ends with**: ten different computers on a list, each with what works; one laptop with which somebody has worked for a week.

**Read first**: [verification.md](../verification.md), "Machines"; the [ACPI](https://uefi.org/specs/ACPI/6.5/) and [UEFI](https://uefi.org/specs/UEFI/2.10/) specifications.

Debugging without a serial port: a USB cable for debugging or a serial card where possible, a network console, the picture on the screen, and the last messages kept in the firmware's variables ([M18.9](#m189-when-the-hardware-fails)).

### M18.1 Started by the firmware

**After** M9.10, M2.3

**Files** `src/floor/x86_64/efi_start.asm`, `src/formats/{pe,boot_params}.npk`, `src/nucleus/boot.npk`, `scripts/{build.sh,make-image.py}`

**Read** the UEFI specification, chapters 2, 4, 7 and 12; Linux's [boot protocol](https://docs.kernel.org/arch/x86/boot.html), which is a public interface

**Do** Boot loaders know how to start a Linux: `bzImage` with its header, and, for UEFI, a PE file with an entry point. If npkos looks like that, then GRUB, systemd-boot, the firmware itself and QEMU's `-kernel` can start it, with an initramfs and a command line.

- A PE file with the sections `.text`, `.data`, `.reloc` and `.sbat`, whose code gets the memory map, the screen's framebuffer, the ACPI address and the files (`LoadFile2` with Linux's GUID for the initramfs), leaves the boot services, and goes on in long mode. The firmware loads it anywhere, so this code runs from any address, and moves the kernel to where the memory map has room for it. This part is assembly plus Nitpick with the calling convention of UEFI, if `npkc` can do it; else a small loader of its own.
- The header at `0x1f1` for GRUB in the old way, with 64-bit entry at `+0x200`. Older BIOS machines: through GRUB.
- PVH stays for QEMU.

All ways end in the same start data, a value that `src/formats/` makes and tests.

**Done when** QEMU with OVMF, GRUB, systemd-boot and `-kernel` each start npkos; it starts on three real computers and shows its log on the screen.

**Must catch** a memory map that has changed between asking and leaving: ask again.

**State** open

### M18.2 What the firmware offers while running

**After** M18.1

**Files** `src/nucleus/efi.npk`, `src/files/efivarfs.npk`, `src/drivers/rtc.npk`

**Read** the UEFI specification, chapter 8

**Do** Variables (`efivarfs`, which `efibootmgr` and systemd use), time, restart. The firmware's code runs in an address space of its own with only its own memory, interrupts on, and a time limit; a fault in it is caught, and from then on the firmware isn't called any more. It is code from outside, with more rights than anything else: call it as rarely as possible. Never let a program delete variables that a machine needs to start: `efivarfs` marks unknown ones as immutable.

SMBIOS tables for `/sys/class/dmi` and `dmidecode`.

**Done when** `efibootmgr -v` and `bootctl` work in QEMU and on real machines.

**Must catch** firmware that writes into memory it said it had left.

**State** open

### M18.3 An image that starts

**After** M18.1, M10.8

**Files** `scripts/make-image.py`, `docs/`

**Do** A file that is written to a USB stick or burnt to a disc and starts on PCs with UEFI and with the old BIOS: a partition with a boot loader, the kernel, and a read-only system. The way of the [Boot Loader Specification](https://uapi-group.org/specifications/specs/boot_loader_specification/). Made without root and the same to the byte each time.

Then: Debian installed with npkos next to its Linux as a second entry in the menu. `installkernel` and `kernel-install` get a package.

**Done when** the image starts in QEMU in all three ways and on five real computers.

**Must catch** an image that starts only in QEMU because it needs a virtio disk.

**State** open

### M18.4 The language of the firmware

**After** M4.1, M9.2

**Files** `src/formats/aml/*.npk`, `src/kernel/firmware_objects.npk`, `tests/host/aml.npk`, `tests/data/acpi/`

**Read** the ACPI specification, chapters 5, 6, 19 and 20

**Do** Which interrupt line belongs to which slot, how to switch the machine off, how full the battery is: the firmware answers with small programs in AML. An interpreter: names in a tree, objects, methods, references, buffers and fields, packages, mutexes and events, loops with a limit, access to memory, ports, PCI configuration and the embedded controller. The parser and the interpreter are pure over a trait for access; the nucleus allows only what isn't the kernel's.

Say that npkos is "Windows 2015" and later when asked (`_OSI`), because firmware is only tested with Windows.

The first use: `_PRT` for interrupt lines, `_CRS` for resources, `_STA`, `_HID`, and the list of devices.

**Done when** the tests of ACPICA's suite run as data against our interpreter; the tables of 50 real machines (there are collections of them) load, and `_PRT`, `_STA` and `_CRS` of each device give the same as `acpiexec` from ACPICA; an hour of fuzzing.

**Must catch** a method that calls itself without end.

**State** open

### M18.5 Off, restart, sleep

**After** M18.4, M12.13

**Files** `src/kernel/power/*.npk`, `src/floor/x86_64/wake.asm`, `src/files/sys/power.npk`

**Read** the ACPI specification, chapters 7 and 16

**Do** Off (`_S5` and the registers), restart in five ways. **Sleep**: stop all programs, then devices in the order of the tree, children first; other processors off; then either `s2idle`, where the processors just idle deeply, or S3, where memory stays and the processor starts again in 16-bit mode at an address that we give. Then everything back in the reverse order. Each driver gets two functions, `suspend` and `resume`; its state must not depend on what the device remembers.

`/sys/power/state`, `mem_sleep`, `wakeup_count`, wake-up sources, `rtcwake`, inhibitors of systemd. Hibernation isn't planned at first.

**Done when** QEMU sleeps and wakes 100 times (S3) under load; a laptop does it 50 times, with a network that comes back.

**Must catch** a request to a disk that is lost during sleep.

**State** open

### M18.6 Laptops

**After** M18.4, M15.3

**Files** `src/drivers/acpi/{battery,buttons,thermal,backlight,embedded_controller}.npk`

**Read** the ACPI specification, chapters 10, 11, 12 and appendix B

**Do** The embedded controller with its commands and queries. Battery and charger (`/sys/class/power_supply`), lid and buttons as input devices, brightness (`/sys/class/backlight`), temperatures with their limits and fans (`/sys/class/thermal`): at the critical one the machine is switched off. Events over netlink. Keys that makers handle in ways of their own (WMI): the most common ones.

**Done when** GNOME or KDE shows the right battery on three laptops, closing the lid lets them sleep, and the keys for brightness work.

**Must catch** a battery that isn't there any more.

**State** open

### M18.7 Slower and colder

**After** M18.4, M16.2

**Files** `src/kernel/power/{idle,speed}.npk`

**Read** Intel SDM volume 3B, "Power and Thermal Management"; AMD's processor manuals (PPR); ACPI chapter 8

**Do** Idle: `mwait` with the states from `cpuid` leaf 5 or `_CST`, chosen by a prediction of how long the pause will be, limited by who needs quick answers (`/dev/cpu_dma_latency`). Speed: let the processor decide by itself (HWP, CPPC) and only pass on the wish between power and speed; without that, the steps of `_PSS`. `/sys/devices/system/cpu/cpufreq` and `cpuidle`, which `power-profiles-daemon` uses. Devices that aren't used sleep, one kind after the other: disks, USB, network.

**Done when** an idle laptop needs at most 20% more power than with Linux, measured with its battery over an hour; full speed is the same as with Linux.

**Must catch** a timer that comes late because the processor slept too deeply.

**State** open

### M18.8 Microcode

**After** M18.1, M7.9

**Files** `src/formats/microcode.npk`, `src/nucleus/microcode.npk`

**Read** Intel SDM volume 3A, "Microcode Update Facilities"; AMD's description in its processor manuals

**Do** Load the update that fits the processor as early as possible, from the first archive of the initramfs (`kernel/x86/microcode/`), on every processor, before features and flaws are looked at. Check signature, version, checksum and family. `/proc/cpuinfo` shows the version. Never while running.

**Done when** two real machines show the new version; a file for another processor is left alone.

**Must catch** an update on only one of the processors.

**State** open

### M18.9 When the hardware fails

**After** M18.2, M16.2

**Files** `src/nucleus/machine_check.npk`, `src/kernel/hardware_errors.npk`, `src/files/pstore.npk`

**Read** Intel SDM volume 3B, "Machine-Check Architecture"; ACPI chapter 18; the PCI Express specification on error reporting

**Do** Machine checks: read all banks, tell what can be corrected from what can't. A broken frame that belongs to a program: end the program (`SIGBUS`, `BUS_MCEERR_AR`) and never use the frame again. In the kernel: stop, with a clear report. Corrected errors are counted and reported (`/dev/mcelog`'s successor is a trace event; `rasdaemon` reads it). Errors of PCI Express, too.

The last messages before a panic go to the firmware's variables or its log (ERST), and appear in `/sys/fs/pstore` after the next start.

**Done when** `mce-inject`-like tests in QEMU (`mce` in its monitor) for each kind do the right thing; a panic on a real machine can be read after the restart.

**Must catch** a second machine check while the first one is handled.

**State** open

### M18.10 Touchpads, and what else hangs on small buses

**After** M18.6, M12.6

**Files** `src/drivers/i2c/*.npk`, `src/drivers/gpio/*.npk`, `src/drivers/input/i2c_hid.npk`

**Read** the DesignWare I²C data in Intel's chipset manuals; Microsoft's "HID over I2C Protocol Specification"

**Do** The touchpad of nearly every laptop since 2015 is a HID device on an I²C bus, with its interrupt on a GPIO pin, and only AML knows where. Controllers from Intel (LPSS) and AMD, the pin controllers of both, HID over I²C with the parser of M12.6. Touchpads report several fingers; `libinput` makes gestures of them. `/dev/i2c-N` and `/dev/gpiochipN` for programs.

**Done when** the touchpads of three laptops work with two-finger scrolling.

**Must catch** a bus that hangs because a device holds its line.

**State** open

### M18.11 Trust from the start

**After** M18.3, M17.9

**Files** `src/drivers/tpm.npk`, `scripts/sign.sh`, `docs/`

**Read** the [TPM 2.0 library](https://trustedcomputinggroup.org/resource/tpm-library-specification/) and PC client specifications; the UEFI specification, chapter 32; [unified kernel images](https://uapi-group.org/specifications/specs/unified_kernel_image/)

**Do** `/dev/tpm0` and `/dev/tpmrm0` over the two hardware interfaces (CRB and TIS) and the event log in `/sys/kernel/security`, so that `systemd-cryptenroll` can bind a disk to the machine. Secure Boot: the kernel as a signed unified image with its own keys; what it would take to be signed by the key that all PCs know (`shim` and its review) is written down, not promised.

**Done when** a machine with our keys enrolled starts npkos and refuses a changed one; LUKS opens by TPM.

**Must catch** a changed command line that isn't noticed.

**State** open

### M18.12 The list of computers

**After** M18.5, M18.6, M18.7, M18.10, M13.13, M15.9

**Files** `tests/machines/`, `docs/`

**Do** A script on the image tries everything it can find and writes a report: devices, drivers, sound, picture, network, sleep, speed. People can send it in as an issue; private data such as serial numbers and addresses is left out. The table on the website or in `docs/` grows from that.

Choose ten machines that differ: desktop and laptop, Intel and AMD, old (2015) and new, a server, a mini PC, a virtual machine of three clouds.

**Done when** the milestone's goal is reached.

**Must catch** a report that contains a serial number.

**State** open

### M18.13 Five levels of page tables

**After** M2.6, M17.3

**Files** `src/nucleus/{tables,space}.npk`, `src/floor/x86_64/boot.asm`

**Read** Intel's "5-Level Paging and 5-Level EPT" white paper; SDM volume 3A, "Paging"

**Do** Machines with more than 64 TiB, and programs that want more than 128 TiB of addresses. The mode can only be changed outside of long mode, so the start code decides. All places of the upper half are computed, not constant. A program gets addresses above 47 bits only if it asks for them with a hint in `mmap`, because many programs keep notes in the upper bits.

**Done when** all tests pass with `-cpu max,la57=on` and `off`.

**Must catch** an address above 47 bits that is given to a program which didn't ask.

**State** open

### M18.14 Parts that come and go

**After** M18.4, M9.14, M4.11

**Files** `src/kernel/hot/{processors,memory,slots}.npk`

**Do** Virtual machines in clouds get more processors and memory while running, servers and laptops get PCI Express cards (Thunderbolt docks). Processors on and off through `/sys/devices/system/cpu/cpuN/online`: move threads, timers, interrupts, stocks. Memory added; removing it is refused, except through `virtio-mem` and `virtio-balloon`. Slots: native PCIe hot-plug and the one of ACPI. Thunderbolt only behind the IOMMU, and only after the user agreed (`bolt`).

**Done when** processors go off and on at random for an hour during the torture test; a disk, a network card and 1 GiB are added in QEMU while it is busy.

**Must catch** a timer that stays on a processor which is off.

**State** open

### M18.15 After a crash

**After** M18.9

**Files** `src/kernel/second_kernel.npk`, `src/linux/calls_kexec.npk`

**Read** `kexec_load(2)`, `kexec_file_load(2)`

**Do** Start another kernel without going through the firmware: `kexec_file_load` with npkos or Linux, for quick restarts of servers. And with a second kernel that waits in reserved memory, a picture of memory after a panic, in the form that `makedumpfile` and `crash` read, as far as they don't need Linux's structures. Decide first whether a dump that only our own tools read is more useful.

**Done when** `systemctl kexec` works; after a panic in QEMU there is a file from which a script reads the log and the stacks of all threads.

**Must catch** a device that still writes to memory of the old kernel.

**State** open
