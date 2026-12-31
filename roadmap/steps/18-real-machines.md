# M18: Real computers

npkos already starts on ordinary PCs and laptops ([M12](12-native-drivers.md)). Now it uses what their firmware offers, saves power, sleeps and wakes up.

**Ends with**: ten different computers on a list, each with what works; one laptop with which somebody has worked for a week.

**Read first**: [verification.md](../verification.md), "Machines"; the [ACPI](https://uefi.org/specs/ACPI/6.5/) and [UEFI](https://uefi.org/specs/UEFI/2.10/) specifications.

Debugging without a serial port: a card with one where there is a slot, the text on the screen ([M12.2](12-native-drivers.md)), and the last messages kept in the firmware's variables ([M18.9](#m189-when-the-hardware-fails)).

### M18.1 What the firmware offers while running

**After** M10.8, M12.1

**Files** `src/nucleus/efi.npk`, `src/files/efivarfs.npk`, `src/drivers/rtc.npk`

**Read** the UEFI specification, chapters 8 and 23

**Do** Variables (`efivarfs`, which `efibootmgr` and systemd use), time, restart. The firmware's code runs in an address space of its own with only its own memory, interrupts on, and a time limit; a fault in it is caught, and from then on the firmware isn't called any more. It may also use vector registers, which in npkos hold the values of a program. So save these first, set the control words to `0x037F` and `0x1F80` as UEFI demands, and bring them back afterwards. It is code from outside, with more rights than anything else: call it as rarely as possible. Never let a program delete variables that a machine needs to start: `efivarfs` marks unknown ones as immutable.

SMBIOS tables for `/sys/class/dmi` and `dmidecode`. The table of firmware that can be updated (ESRT) in `/sys/firmware/efi/esrt/`, where `fwupd` looks. It installs the update itself, through the EFI partition and a variable.

**Done when** `efibootmgr -v` and `bootctl` work in QEMU and on real machines; `fwupdmgr get-devices` lists the same firmware on a real machine as under Linux.

**Must catch** firmware that writes into memory it said it had left.

**State** open

### M18.2 The language of the firmware

**After** M4.1, M9.2

**Files** `src/formats/aml/*.npk`, `src/kernel/firmware_objects.npk`, `tests/host/aml.npk`, `tests/data/acpi/`

**Read** the ACPI specification, chapters 5, 6, 19 and 20

**Do** Which interrupt line belongs to which slot, how to switch the machine off, how full the battery is: the firmware answers with small programs in AML. An interpreter: names in a tree, objects, methods, references, buffers and fields, packages, mutexes and events, loops with a limit, access to memory, ports, PCI configuration and the embedded controller. The parser and the interpreter are pure over a trait for access; the nucleus allows only what isn't the kernel's.

Say that npkos is "Windows 2015" and later when asked (`_OSI`), because firmware is only tested with Windows.

The first use: `_PRT` for interrupt lines, `_CRS` for resources, `_STA`, `_HID`, and the list of devices.

**Done when** the tests of ACPICA's suite run as data against our interpreter; the tables of 50 real machines (there are collections of them) load, and `_PRT`, `_STA` and `_CRS` of each device give the same as `acpiexec` from ACPICA; an hour of fuzzing.

**Must catch** a method that calls itself without end.

**State** open

### M18.3 Events of the firmware

**After** M4.2, M5.11, M9.15, M18.2

**Files** `src/kernel/firmware_events.npk`, `src/drivers/acpi/{events,generation}.npk`, `tests/host/acpi_events.npk`

**Read** the ACPI specification, 4.8, 5.6, 5.8.1 and 6.5; Microsoft's "Virtual Machine Generation ID"

**Do** The interpreter can answer questions. For lids, batteries, docks and new cards, the firmware has to be able to speak first.

- **Order at the start.** All tables are loaded, ACPI is switched on ([M9.15](09-devices.md) has done that already), then `\_PIC(1)`: it says that the new interrupt controllers are in use, and `_PRT` gives other lines without it. Then `_INI` for each device that is there, parents first, and `_REG` for each kind of access that has a driver by now.
- **One interrupt for all**, the SCI, on the line that `FADT` names, usually by level. Its handler reads the status bits. For a general event it switches this event off, lets a thread run its method (`_Lxx` or `_Exx`), clears the bit, and switches it on again.
- **`Notify`** reaches the driver that has asked for this device: batteries, lids, slots.
- Machines with "reduced hardware" have no SCI. Their events come through a pin (`_AEI`) or an interrupt of their own (`_EVT`).
- **A number for each life of a virtual machine.** After a snapshot is started twice, two guests would give out the same random numbers. The device "VM Generation ID" has a number of 128 bits in memory and reports when it has changed. Then the pool of [M5.11](05-first-programs.md) gets new input before anybody gets another number, also in the vDSO of [M16.4](16-performance.md).

**Done when** the lid of a laptop and a card that is plugged into QEMU's old PC (`-machine pc`) report themselves; two guests from one snapshot give different random numbers; `_PRT` is right on every machine of the list.

**Must catch** an event whose cause stays: it would come back without end. After 1,000 in a second it's switched off, and the log names it.

**State** open

### M18.4 Processors off and on

**After** M4.10, M9.14

**Files** `src/kernel/hot/processors.npk`, `src/nucleus/start_processors.npk`

**Read** Linux's document on [processors that come and go](https://docs.kernel.org/core-api/cpu_hotplug.html), its part for users

**Do** `/sys/devices/system/cpu/cpuN/online`, and before that the same thing for sleep. A processor that goes off hands everything over: threads that wait to run, timers, interrupts, jobs, its stocks of frames and memory, its part in the epochs. Then it stops in the deepest state with interrupts off. It comes back through the start of [M4.3](04-all-processors.md).

A thread that is bound only to this processor may run on all others from then on, as on Linux. The first processor stays on.

**Done when** processors go off and on at random for an hour during the torture test.

**Must catch** a timer that stays on a processor which is off.

**State** open

### M18.5 Slower and colder

**After** M16.2, M18.3

**Files** `src/kernel/power/{idle,speed}.npk`

**Read** Intel SDM volume 3B, "Power and Thermal Management"; AMD's processor manuals (PPR); ACPI chapter 8

**Do** Idle: `mwait` with the states from `cpuid` leaf 5 or `_CST`, chosen by a prediction of how long the pause will be, limited by who needs quick answers (`/dev/cpu_dma_latency`). Speed: let the processor decide by itself (HWP, CPPC) and only pass on the wish between power and speed; without that, the steps of `_PSS`. `/sys/devices/system/cpu/cpufreq` and `cpuidle`, which `power-profiles-daemon` uses. Devices that aren't used sleep, one kind after the other: disks, USB, network.

A graphics card without a driver keeps the processor from sleeping deeply. So the goal below counts for machines whose card has one ([M15.18](15-screen-and-sound.md)) or that have none. For others, write down the number.

**Done when** an idle laptop needs at most 20% more power than with Linux, measured with its battery over an hour; full speed is the same as with Linux.

**Must catch** a timer that comes late because the processor slept too deeply.

**State** open

### M18.6 Off, restart, sleep

**After** M12.16, M17.5, M18.3, M18.4, M18.5

**Files** `src/kernel/power/*.npk`, `src/floor/x86_64/wake.asm`, `src/files/sys/power.npk`

**Read** the ACPI specification, chapters 7 and 16

**Do** Off (`_S5` and the registers), restart in five ways. **Sleep**: stop all programs, then devices in the order of the tree, children first; other processors off; then either `s2idle`, where the processors just idle deeply, or S3, where memory stays and the processor starts again in 16-bit mode at an address that we give. Then everything back in the reverse order. Each driver gets two functions, `suspend` and `resume`; its state must not depend on what the device remembers.

`/sys/power/state`, `mem_sleep`, `wakeup_count`, wake-up sources, `rtcwake`, inhibitors of systemd. Many newer laptops have no S3. Their firmware wants to be told that the machine is about to idle, by the method `_DSM` of the device `PNP0D80`.

Sleeping onto the disk (hibernation) doesn't come with 1.0. `/sys/power/state` doesn't list `disk`, so systemd switches off instead.

**Done when** QEMU sleeps and wakes 100 times (S3) under load; a laptop does it 50 times, with a network that comes back.

**Must catch** a request to a disk that is lost during sleep.

**State** open

### M18.7 Laptops

**After** M15.3, M15.8, M18.3, M18.6

**Files** `src/drivers/acpi/{battery,buttons,thermal,backlight,embedded_controller}.npk`

**Read** the ACPI specification, chapters 10, 11, 12 and appendix B

**Do** The embedded controller with its commands and queries. Battery and charger (`/sys/class/power_supply`), lid and buttons as input devices, temperatures with their limits and fans (`/sys/class/thermal`): at the critical one the machine is switched off. Events over netlink.

Brightness (`/sys/class/backlight`), where the firmware can change it (`_BCM`). On most laptops since about 2012 only the driver of the graphics card can: there it comes with [M15.18](15-screen-and-sound.md).
 Keys that makers handle in ways of their own (WMI): the most common ones.

**Done when** GNOME or KDE shows the right battery on three laptops, closing the lid lets them sleep, and the keys for brightness work where the firmware changes it.

**Must catch** a battery that isn't there any more.

**State** open

### M18.8 The rest of a laptop

**After** M18.7

**Files** `src/drivers/acpi/platform.npk`, `src/files/sys/{leds,platform_profile,powercap,sensors,typec}.npk`

**Read** Linux's documents on [lights](https://docs.kernel.org/leds/leds-class.html), [profiles](https://docs.kernel.org/userspace-api/sysfs-platform_profile.html) and [limits for power](https://docs.kernel.org/power/powercap/powercap.html)

**Do** What one notices after a day:

- the light of the keyboard and the lamp in the key that turns off the microphone (`/sys/class/leds`),
- quiet, balanced or fast (`/sys/firmware/acpi/platform_profile`),
- sensors for rotation and brightness of the room (`/sys/bus/iio`),
- what is plugged into a USB-C port (`/sys/class/typec`, only for reading),
- how much energy the processor has used (`/sys/class/powercap`).

Most are behind methods of the firmware that each maker names in another way. Take what is documented or can be found out by asking the firmware, on the machines that are there.

**Done when** `power-profiles-daemon`, `iio-sensor-proxy`, `upower` and the settings of GNOME show them on three laptops.

**Must catch** a program without rights that reads the energy counter: with it one can find out keys.

**State** open

### M18.9 When the hardware fails

**After** M10.13, M16.2, M16.3, M18.1

**Files** `src/nucleus/machine_check.npk`, `src/kernel/hardware_errors.npk`, `src/files/pstore.npk`

**Read** Intel SDM volume 3B, "Machine-Check Architecture"; ACPI chapter 18; the PCI Express specification on error reporting

**Do** Machine checks: read all banks, tell what can be corrected from what can't. A broken frame that belongs to a program: end the program (`SIGBUS`, `BUS_MCEERR_AR`) and never use the frame again. In the kernel: stop, with a clear report. Corrected errors are counted and reported (`/dev/mcelog`'s successor is a trace event; `rasdaemon` reads it). Errors of PCI Express, too.

The last messages before a panic go to the firmware's variables or its log (ERST), and appear in `/sys/fs/pstore` after the next start.

**Done when** `mce-inject`-like tests in QEMU (`mce` in its monitor) for each kind do the right thing; a panic on a real machine can be read after the restart.

**Must catch** a second machine check while the first one is handled.

**State** open

### M18.10 Touchpads, and what else hangs on small buses

**After** M12.8, M18.7

**Files** `src/drivers/i2c/*.npk`, `src/drivers/gpio/*.npk`, `src/drivers/input/i2c_hid.npk`

**Read** the DesignWare I²C data in Intel's chipset manuals; Microsoft's "HID over I2C Protocol Specification"

**Do** The touchpad of nearly every laptop since 2015 is a HID device on an I²C bus, with its interrupt on a GPIO pin, and only AML knows where. Controllers from Intel (LPSS) and AMD, the pin controllers of both, HID over I²C with the parser of M12.8. Touchpads report several fingers; `libinput` makes gestures of them. `/dev/i2c-N` and `/dev/gpiochipN` for programs.

**Done when** the touchpads of three laptops work with two-finger scrolling.

**Must catch** a bus that hangs because a device holds its line.

**State** open

### M18.11 Next to a Linux

**After** M8.13, M12.17, M14.13

**Files** `packaging/debian/`, `docs/`

**Read** `kernel-install(8)`, `installkernel(8)`; the [Boot Loader Specification](https://uapi-group.org/specifications/specs/boot_loader_specification/)

**Do** The easiest way to try npkos on one's own computer: a package for Debian that puts npkos into `/boot`, as one more entry of the menu. The same system starts with one kernel or the other.

- `/boot/vmlinuz-6.18.0-npkos`, an initramfs made by the distribution's own tool, and the list of [M8.13](08-linux-userland.md), so that the scripts of GRUB, systemd-boot, `installkernel` and `kernel-install` treat it like any kernel.
- Linux stays the first entry until the user changes it. The package starts npkos once (`grub-reboot`, `bootctl set-oneshot`), so a start that fails leads back to Linux.
- A page says what is known not to work, and how to get rid of it.

**Done when** Debian on three computers starts with both in turn, 20 times, and `fsck` finds nothing; removing the package leaves nothing behind.

**Must catch** a file system or a disk that Linux can't use any more afterwards.

**State** open

### M18.12 Trust from the start

**After** M10.16, M12.17, M14.13, M17.10

**Files** `src/drivers/tpm.npk`, `scripts/sign.sh`, `docs/`

**Read** the [TPM 2.0 library](https://trustedcomputinggroup.org/resource/tpm-library-specification/) and PC client specifications; the UEFI specification, chapter 32; [unified kernel images](https://uapi-group.org/specifications/specs/unified_kernel_image/)

**Do** `/dev/tpm0` and `/dev/tpmrm0` over the two hardware interfaces (CRB and TIS) and the event log in `/sys/kernel/security`, so that `systemd-cryptenroll` can bind a disk to the machine. Secure Boot: the kernel as a signed unified image with its own keys; what it would take to be signed by the key that all PCs know (`shim` and its review) is written down, not promised.

**Done when** a machine with our keys enrolled starts npkos and refuses a changed one; LUKS opens by TPM.

**Must catch** a changed command line that isn't noticed.

**State** open

### M18.13 Parts that come and go

**After** M9.14, M18.3, M18.4

**Files** `src/kernel/hot/{memory,slots}.npk`

**Do** Virtual machines in clouds get more processors and memory while running, servers and laptops get PCI Express cards (Thunderbolt docks). New processors, which go on like those of [M18.4](#m184-processors-off-and-on). Memory added; removing it is refused, except through `virtio-mem` and `virtio-balloon`. Slots: native PCIe hot-plug and the one of ACPI. Thunderbolt only behind the IOMMU, and only after the user agreed (`bolt`).

**Done when** a processor, a disk, a network card and 1 GiB are added in QEMU while it is busy; a dock with a network card is plugged in and pulled out 50 times.

**Must catch** a card that is pulled out while its driver waits for an answer.

**State** open

### M18.14 The list of computers

**After** M12.14, M12.17, M12.20, M12.21, M13.11, M13.13, M15.10, M15.12, M18.6, M18.8, M18.10, M18.13

**Files** `tests/machines/`, `docs/`

**Do** A script on the image tries everything it can find and writes a report: devices, drivers, sound, picture, network, sleep, speed. People can send it in as an issue; private data such as serial numbers and addresses is left out. The table on the website or in `docs/` grows from that.

Choose ten machines that differ: desktop and laptop, Intel and AMD, old (2015) and new, a server, a mini PC, a virtual machine in each of the three clouds of [M12](12-native-drivers.md).

**Done when** the milestone's goal is reached.

**Must catch** a report that contains a serial number.

**State** open

### M18.15 Five levels of page tables

**After** M2.6, M17.3

**Files** `src/nucleus/{tables,space}.npk`, `src/floor/x86_64/boot.asm`

**Read** Intel's "5-Level Paging and 5-Level EPT" white paper; SDM volume 3A, "Paging"

**Do** Not before 1.0. For programs that want more than 128 TiB of addresses. (Machines with more than 16 TiB of memory would also need larger numbers for frames: [M2.4](02-memory.md).) The mode can only be changed outside of long mode, so the start code decides. All places of the upper half are computed, not constant. A program gets addresses above 47 bits only if it asks for them with a hint in `mmap`, because many programs keep notes in the upper bits.

**Done when** all tests pass with `-cpu max,la57=on` and `off`.

**Must catch** an address above 47 bits that is given to a program which didn't ask.

**State** open

### M18.16 After a crash

**After** M18.9, M18.12

**Files** `src/kernel/second_kernel.npk`, `src/linux/calls_kexec.npk`

**Read** `kexec_load(2)`, `kexec_file_load(2)`

**Do** Not before 1.0. Start another kernel without going through the firmware: `kexec_file_load` with npkos or Linux, for quick restarts of servers. It takes only a kernel that one of our keys has signed, and `kexec_load`, which gets loose pieces, answers `EPERM` ([M17.12](17-security.md)). And with a second kernel that waits in reserved memory, a picture of memory after a panic, in the form that `makedumpfile` and `crash` read, as far as they don't need Linux's structures. Decide first whether a dump that only our own tools read is more useful.

**Done when** `systemctl kexec` works; after a panic in QEMU there is a file from which a script reads the log and the stacks of all threads.

**Must catch** a device that still writes to memory of the old kernel.

**State** open
