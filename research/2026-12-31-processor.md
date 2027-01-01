# The boot processor, compared with Linux

On 2026-12-31 an Intel Xeon Gold 6146 at 3.20 GHz ran a Linux guest and the [npkos processor test](../tests/kernel/processor_test.npk) in turn. Each guest had one processor, a Q35 machine and 512 MiB. Linux was Ubuntu's binary `linux-image-7.0.0-56-generic` version `7.0.0-56.56`. A static BusyBox in a small initial archive mounted proc and printed `/proc/cpuinfo`.

The [comparison](../scripts/compare-cpu.py) checks the vendor, family, model, brand, stepping, physical and linear address widths and the flags from [M1.13](../roadmap/steps/01-machine.md#m113-what-the-processor-can-do) plus `pat` from [M2.21](../roadmap/steps/02-memory.md#m221-page-attribute-table). It compares both optimization levels against a fresh Linux boot with the same QEMU and CPU. To repeat it with a readable kernel image, a static `busybox` and GNU `cpio` on the path, run

```sh
scripts/test.sh
scripts/compare-cpu.py --kvm build/m113/linux-root/boot/vmlinuz-7.0.0-56-generic
```

The image above was extracted with `dpkg-deb -x` under `build/m113/linux-root`. Use the path to your image and omit `--kvm` for emulation alone. The comparison is separate from CI so ordinary builds need no Linux guest image.

All fields matched in each of the twelve comparisons. Counts below include only the 25 named flags. All six guest configurations reported `pat`.

| CPU | Execution | Family, model, stepping | Physical, linear bits | QEMU 8.2.2 flags | QEMU 10.2.1 flags |
| :--- | :--- | :--- | :--- | ---: | ---: |
| `qemu64` | TCG | 15, 107, 1 | 40, 48 | 7 | 7 |
| `max` | TCG | 6, 6, 3 | 40, 57 | 18 | 19 |
| `host` | KVM | 6, 85, 4 | 46, 48 | 22 | 22 |

QEMU 10.2.1 exposes `x2apic` on its emulated `max` CPU. Version 8.2.2 leaves it out. KVM can also add it to `qemu64` on this host, so the fixed serial test specifies `-x2apic` explicitly. The live comparison uses each model's defaults.

The [decoder](../src/nucleus/cpu.npk) follows the CPUID entry in [Intel SDM volume 2A](https://cdrdv2-public.intel.com/671110/325383-sdm-vol-2abcd.pdf) and appendix E of [AMD APM volume 3](https://www.scs.stanford.edu/~zyedidia/docs/x86/amd-manual-v3.pdf). It uses the invariant TSC bit for both `constant_tsc` and `nonstop_tsc`. The three default models here did not expose that bit. This comparison covers those guest configurations only. Linux can also [suppress flags for features it cannot use](https://docs.kernel.org/arch/x86/cpuinfo.html).

## Timer test configurations

On 2026-12-31 on the same Xeon host, the pinned QEMU 8.2.2 ran the processor test with the PIT disabled. Repeat for `O0` and `O2`. Pair `qemu64` and `max` with `tcg,thread=multi`, and `host` with `kvm`. The debug exit for success gives shell status 1.

```sh
source build/ci-qemu/env
level=O2 cpu=host accel=kvm
qemu-system-x86_64 -nodefaults -no-user-config -display none -serial stdio -no-reboot \
    -machine q35,pit=off -accel "$accel" -cpu "$cpu" -smp 1 -m 128M \
    -device isa-debug-exit,iobase=0x501,iosize=4 -kernel "build/$level/processor_test.elf" -append cpuinfo
```

All six guests printed the CPU report. Only the KVM guest exposed `x2apic` and `tsc_deadline_timer` at either level. None reported `constant_tsc`. This checks the configurations for [M3.22](../roadmap/steps/03-threads-and-time.md#m322-measuring-the-cycle-counter) and [M3.24](../roadmap/steps/03-threads-and-time.md#m324-one-interrupt-at-a-deadline). The test never arms a timer.
