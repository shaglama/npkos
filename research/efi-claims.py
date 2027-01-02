#!/usr/bin/env python3
"""Split and reorder loader descriptors, then trade a missing page for a duplicate."""

from pathlib import Path
from random import Random
from struct import pack
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import efi_boot as boot
import efi_tables

PAGE = 4096


def pairs():
    rng = Random(1255)
    desc = boot.MODEL["descriptor"]
    image = boot.KERNEL, boot.IMAGE
    data = (pack("<Q", boot.APP + PAGE) + bytes(4112) + efi_tables.snapshot())
    data = data.ljust(4 * PAGE, b"\0") + pack("<II", 4 * PAGE, 0)
    want = ("", efi_tables.SYSTEM, 120, 0, 0, 0)
    for i in range(100):
        stride = rng.choice((40, 48, 56, 64, 128))
        rows = [desc(7, 1 << 20, 512)]
        for tag, base, pages in ((1, boot.APP, 14), (2, boot.WORK, 49), (2, boot.KERNEL, 535)):
            while pages:
                n = 1 if i == 0 else rng.randint(1, min(pages, 16))
                rows.append(desc(tag, base, n))
                pages -= n
                base += n * PAGE
        rows.extend((desc(2, boot.MODULE), desc(2, boot.MODULE + PAGE)))
        order = list(range(len(rows)))
        rng.shuffle(order)
        record = pack(boot.HEADER, stride * len(rows), stride, 1, i, i, 1, 1,
                      boot.MODULE, 2, 4097, 4097, boot.KERNEL, 535, boot.ROOT,
                      boot.STACK, boot.APP + 14 * PAGE, boot.APP, i, 0)
        for expected in (want, None):
            raw = boot.MODEL["padded"]([rows[j] for j in order], stride)
            yield boot.packet(boot.WORK, image, boot.ROOT, boot.STACK, record, data, raw, expected)
            rows[-1] = rows[-2]  # same total bytes, second page of the archive absent


if __name__ == "__main__":
    for level in ("O0", "O2"):
        for i, sample in enumerate(pairs()):
            boot.check(ROOT / "build/host" / ("efi_boot_test." + level), sample, f"{level} sample {i}")
        print(f"{level} passed 100 shuffled maps and 100 refusals for duplicate pages")
