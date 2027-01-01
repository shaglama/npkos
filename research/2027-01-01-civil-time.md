# Reading the battery clock

## The hardware contract

The [MC146818A time and calendar registers](https://www.scs.stanford.edu/23wi-cs212/pintos/specs/mc146818a.pdf#page=12)
store a two-digit year. In 12-hour mode bit 7 of the hour marks PM. The
[control registers](https://www.scs.stanford.edu/23wi-cs212/pintos/specs/mc146818a.pdf#page=15)
give the encoding and update state. Reading C would acknowledge interrupts,
so the [sampler](../src/formats/rtc_sample.npk) only consults A, B and D.
It rejects invalid battery status, SET, unsupported divider selections and
impossible fields, including nondecimal nibbles in BCD.

A clear update flag in A gives a short window to read the fields. A preempted
virtual processor can miss the whole update. The sampler checks status before
and after the fields, then requires two consecutive identical snapshots including
the format and weekday. It accepts weekdays 1 through 7 and derives the date
from the year, month and day. It spends at most 32,768 polling iterations and
starts at most eight complete reads. Neither bound needs a working clock.

The [Intel chipset manual, sections 13.7 and 13.7.2](https://www.intel.com/content/dam/www/public/us/en/documents/datasheets/7-series-chipset-pch-datasheet.pdf#page=523)
describes bit 7 of port 70h and restrictions on index readback. The kernel
owns the policy after installing its NMI handler and stack. It keeps NMIs
enabled on every index write. It cannot infer an arbitrary firmware mask
from a read of 70h. The boot CPU claims the index and data ports together
with maskable interrupts disabled. It only writes the index. The calendar and
battery-backed RAM stay untouched.

npkos interprets the clock as UTC. It uses 1970 through 2069 until
[M4.12](../roadmap/steps/04-all-processors.md#m412-fixed-firmware-registers) can
identify the optional century byte from the
[ACPI FADT](https://uefi.org/specs/ACPI/6.5/05_ACPI_Software_Programming_Model.html#fixed-acpi-description-table-fadt).
It makes no assumption about a century register at a particular CMOS address.
The initial observation has one-second resolution. Fractional time comes
from the monotonic clock after the observation.

## Verification

On 2027-01-01 the host was a 16-vCPU Linux guest on an Intel Xeon Gold 6146
at 3.20 GHz. The pinned QEMU 8.2.2 ran Q35 guests with one processor and
128 MiB. KVM ran inside the host VM.

```sh
source build/ci-qemu/env
scripts/host-test.sh
for level in O0 O2; do
    scripts/build.sh "-$level" tests/kernel/clock_test.npk
    scripts/build.sh "-$level" src/npkos.npk
done
scripts/boot-test.py --cpu max --repeat 5 'civil time'
scripts/boot-test.py --cpu qemu64 --repeat 5 'civil time'
scripts/boot-test.py --kvm --repeat 5 'civil time'
scripts/boot-test.py --kvm 'npkos starts' 'monotonic time' 'log during'
```

The [oracle](../scripts/calendar-oracle.py) uses seed `0x323` and checks both
directions against Python's UTC calendar. All 100,000 random dates and 312
month boundaries agreed at each level. In the [register model](../tests/host/rtc_test.npk),
leaving 12 AM at hour 12 produced exit 1. Accepting a single snapshot let
a second from the previous day cross midnight and produced exit 3. Both
faults failed at both levels and were removed.

A separate sweep checked the last second of all 3,067,671 supported days
in both directions, at both levels. All agreed with Python's day numbers.
Run this after the host tests.

```sh
nice -n 19 python3 - <<'PY'
from datetime import date
import runpy
oracle = runpy.run_path('scripts/calendar-oracle.py')
epoch = date(1970, 1, 1).toordinal()
first = date(1601, 1, 1).toordinal()
last = date.max.toordinal()
for start in range(first, last+1, 4096):
    rows = []
    for i in range(start, min(start+4096, last+1)):
        d = date.fromordinal(i)
        rows.append(oracle['ROW'].pack(d.year, d.month, d.day, 23, 59, 59, (i-epoch)*86400+86399))
    for level in ('O0','O2'):
        oracle['check']('build/host/calendar.'+level, rows)
print(last-first+1, 'end-of-day UTC conversions in both directions passed at each level')
PY
```

All 30 civil-time boots passed. The [guest](../tests/kernel/clock_test.npk) starts
at `2000-02-29T12:34:00` with QEMU's virtual clock. It checks the initial time,
steps back to 1.5 seconds before the epoch and refuses an invalid adjustment.
The pending monotonic deadline still converts to the same tick and elapsed
wall time fits between the two surrounding monotonic samples. The other 16
KVM boots passed, including the paths without a usable counter.
