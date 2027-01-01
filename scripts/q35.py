"""Independent Q35 expectations from research/2026-12-31-pvh.md."""

from functools import cache

from symbols import Image

MODULE = bytes(range(251)) * 49 + bytes(range(46))
MIB = 1 << 20
GIB = 1 << 30


@cache
def memory_report(image, size, kvm, module, capped, detail):
    kernel = Image(image)
    installed = {"64M": 64 * MIB, "128M": 128 * MIB, "3G": 3 * GIB, "6G": 6 * GIB}[size]
    low = min(installed, 2 * GIB)
    stop = low - 0x20000
    ceiling = 64 * MIB if capped else 16 * 1024 * GIB
    # All loader metadata except a payload is below the first MiB here.
    regions = [("occupied", 0, 0x9fc00), ("reserved", 0x9fc00, MIB),
               ("occupied", MIB, kernel.end)]
    if module:
        start = low - 0x2c000
        regions += [("ram", kernel.end, start), ("occupied", start, start + len(MODULE)),
                    ("ram", start + len(MODULE), stop)]
    else:
        regions.append(("ram", kernel.end, stop))
    regions += [("reserved", stop, low), ("reserved", 0xb0000000, 0xc0000000),
                ("reserved", 0xfed1c000, 0xfed20000)]
    if kvm:
        regions.append(("reserved", 0xfeffc000, 0xff000000))
    regions.append(("reserved", 0xfffc0000, 4 * GIB))
    if installed > low:
        regions.append(("ram", 4 * GIB, 4 * GIB + installed - low))
    if not kvm:
        regions.append(("reserved", 0xfd00000000, 0x10000000000))

    runs = []
    limited = occupied = alignment = 0
    for kind, start, end in regions:
        if kind == "occupied":
            occupied += end - start
        if kind == "ram":
            allowed = max(start, min(end, ceiling))
            limited += end - allowed
            first = (start + 4095) & ~4095
            last = allowed & ~4095
            if last > first:
                runs.append(("free", first, last))
            alignment += allowed - start - max(0, last - first)
    free = sum(end - start for _, start, end in runs)
    total = occupied + limited + alignment + free
    if total + 0x80400 != installed:
        raise ValueError(f"Q35 accounting does not recover {size}")
    lines = []
    if detail:
        lines = [f"memory {kind} {start:#x} +{end - start:#x}" for kind, start, end in regions + runs]
    lines.append(f"RAM {total:#x} occupied {occupied:#x} limited {limited:#x} "
                 f"alignment {alignment:#x} omitted 0x0 in 0 runs free {free:#x}")
    return "\n".join("[    0.000000] " + line for line in lines)
