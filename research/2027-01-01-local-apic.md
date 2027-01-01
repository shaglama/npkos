# Two ways to reach the local APIC

The [Intel SDM, volume 3A](https://cdrdv2-public.intel.com/874249/253668-090-sdm-vol-3a.pdf)
(253668-090US, chapter 13) supplies the programming rules.

- Sections 13.4 and 13.12.5 distinguish the CPUID features from the two
  enable bits in IA32_APIC_BASE. The [mode selection](../src/formats/apic_registers.npk)
  accepts the current enabled mode or sets bit 10 to enter x2APIC.
  It preserves the BSP bit and page number. It refuses a disabled
  controller and never tries to downgrade a running x2APIC.
- Tables 13-1, 13-6 and 13-7 give the two register maps. In xAPIC
  mode [external.npk](../src/nucleus/external.npk) admits one page in
  a hole in the complete Q35 map below 4 GiB. The area registry rejects
  even a second uncached mapping. In x2APIC mode there is no area.
  The [accessors](../src/nucleus/local_irq.npk) use the MSR at
  `0x800 + offset / 16`. Writes set only defined bits.
- Section 13.4.7.2 and figure 13-7 describe software disable and the
  version field. [Setup](../src/nucleus/apic.npk) masks the implemented
  local entries and refuses any pending or in-service vector before
  enabling the controller. The error handler writes zero to latch ESR
  before reading it (section 13.5.3). The error source stays masked.
- Sections 13.8.5 and 13.9 explain the nested test. An EOI removes
  the highest in-service request. A spurious interrupt has no such
  request. The [assembly hook](../tests/kernel/apic_test.asm) takes
  vector `0xff` while `0xfa` is still in service. On return, bit 26 of
  ISR bank seven must still be set. After the real handler it must be clear.
- The [probe](../src/nucleus/apic_probe.npk) uses fixed delivery to self
  and bounds both waits for the xAPIC command register (table 13-3).
  In x2APIC mode it serializes with CPUID before writing the vector to
  SELF IPI at MSR `0x83f` (sections 13.12.3 and 13.12.11).

## Guest checks

On 2027-01-01 the host was a KVM guest on an Intel Xeon Gold 6146
at 3.20 GHz. QEMU 8.2.2 booted Q35 guests with one processor and
128 MiB. At both optimization levels the `report` command printed
the following modes after readback and both self interrupts completed.

| Accelerator and CPU | Preferred mode | With `clearcpuid=x2apic` |
| :--- | :--- | :--- |
| TCG max | xAPIC | xAPIC |
| KVM host | x2APIC | xAPIC |

The four cases at both levels passed five times on each accelerator.
KVM with `qemu64,-apic` still reported x2APIC in CPUID. Setup refused
both interfaces. With `clearcpuid=apic` the processor table also hides
x2APIC and the TSC deadline feature. The [comparison](../scripts/compare-cpu.py)
of 27 named flags with a running Linux 7.0.0-56-generic guest (512 MiB)
agreed on qemu64, max and KVM host at both levels.

```sh
source build/ci-qemu/env
for level in O0 O2; do
    scripts/build.sh "-$level" tests/kernel/processor_test.npk
    scripts/build.sh "-$level" tests/kernel/apic_test.npk
done
scripts/compare-cpu.py --kvm build/m113/linux-root/boot/vmlinuz-7.0.0-56-generic
scripts/boot-test.py --repeat 5 'local APIC'
scripts/boot-test.py --kvm --repeat 5 'local APIC'
for level in O0 O2; do
    for pair in "tcg max" "kvm host"; do
        read -r accel model <<<"$pair"
        status=0
        timeout 15 qemu-system-x86_64 -nodefaults -no-user-config -display none -serial stdio \
          -no-reboot -device isa-debug-exit,iobase=0x501,iosize=4 -machine q35 -accel "$accel" \
          -cpu "$model" -smp 1 -m 128M -kernel "build/$level/apic_test.elf" -append report || status=$?
        test "$status" = 1 || exit 1
    done
done
```

Temporarily setting `eoi` in the spurious response made the
[host test](../tests/host/apic_test.npk) exit with 3 at both levels.
Each delivery case in `scripts/boot-test.py 'local APIC register' 'local APIC prefer'`
stopped at unexpected interrupt 250, also with `--kvm`. The clean runs
above followed removal of that change. Error delivery is modeled on
the host. No hardware error was forced in the guest.
