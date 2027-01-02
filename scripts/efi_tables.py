"""Check the Nitpick decoder against x64 EFI records and live OVMF captures."""

from struct import pack, pack_into, unpack_from
import subprocess
import sys
from uuid import UUID
from zlib import crc32

ACPI = UUID("8868e871-e4f1-11d3-bc22-0080c73c8881").bytes_le
LEGACY = UUID("eb9d2d30-2d88-11d3-9a16-0090273fc14d").bytes_le
RGB = (255, 65280, 16711680, 4278190080)
BGR = (16711680, 65280, 255, 4278190080)
BASE = 0x180000000
SYSTEM = 0x200000


def snapshot(entries=(), mode=None, address=SYSTEM, size=120, count=None, pointer=0x400000):
    header = bytearray(size)
    pack_into("<8sII", header, 0, b"IBI SYST", 0x2000b, size)
    pack_into("<QQ", header, 104, len(entries) if count is None else count, pointer)
    pack_into("<I", header, 16, crc32(header))
    config = b"".join(guid + pack("<Q", value) for guid, value in entries)
    return (pack("<IIQ", 92 + size + len(config), mode is not None, address)
            + (mode or bytes(76)) + header + config)


def graphics(fmt=0, masks=(0, 0, 0, 0), width=7, height=3, scan=8, length=96, base=BASE,
             maximum=3, index=2, info=0x3000, size=36, version=0):
    return pack("<IIQQQQ9I", maximum, index, info, size, base, length,
                version, width, height, fmt, *masks, scan)


def record(data, expected=None):
    return pack("<I?", len(data), expected is not None) + data + (expected or b"")


def result(rsdp=0, screen=None, address=SYSTEM, size=120):
    return pack("<QQQ", address, size, rsdp) + pack("<QQ8I", *(screen or (0,) * 10))


def check(program, cases, label):
    run = subprocess.run([program], input=b"".join(cases), timeout=30)
    if run.returncode:
        raise SystemExit(f"{label}: EFI tables test exited {run.returncode}")


def fixtures():
    new, old = (ACPI, 0x123456789), (LEGACY, 0x10000)
    other = [(i.to_bytes(16, "little"), i) for i in range(255)]
    for entries, chosen in (([], 0), ([old], old[1]), ([new], new[1]), ([old, new], new[1]),
                            ([new, old], new[1]), (other + [new], new[1])):
        for size in (120, 128, 4096):
            yield record(snapshot(entries, size=size), result(chosen, size=size))
    for entries in ([new, new], [old, old], [(ACPI, 0), old], [(LEGACY, 0)],
                    other + [old, new]):
        yield record(snapshot(entries))
    for kwargs in (dict(size=4097), dict(address=0), dict(address=2**64-119),
                   dict(count=2**64-1), dict(pointer=0), dict(pointer=2**64-23), dict(count=0)):
        yield record(snapshot([new], **kwargs))
    good = snapshot([old, new], graphics())
    for stop in range(len(good)):
        yield record(good[:stop])
    yield record(good + b"\0")
    for at in (0, 5, 92, 104, 108, 112, 152, 196):
        corrupt = bytearray(good)
        corrupt[at] ^= 1
        yield record(corrupt)
    for at in (92, 112):  # Bad signature or reserved field with a good checksum.
        corrupt = bytearray(good)
        corrupt[at] ^= 1
        pack_into("<I", corrupt, 108, 0)
        pack_into("<I", corrupt, 108, crc32(corrupt[92:212]))
        yield record(corrupt)
    stale = bytearray(snapshot(mode=graphics()))
    pack_into("<I", stale, 4, 0)
    yield record(stale)
    extended = bytearray(snapshot(size=4096))
    extended[-1] ^= 1
    yield record(extended)
    for row in range(1, 33):
        scan = (2**32 - 1) // 4
        height = 2**32 - row
        length = 4 * scan * height
        base = 2**64 - length
        data = snapshot(mode=graphics(scan=scan, height=height, length=length, base=base))
        yield record(data, result(screen=(base, length, 7, height, scan * 4, 32, *RGB)))
        yield record(snapshot(mode=graphics(scan=scan, height=height, length=length-1, base=base)))
    yield record(snapshot(mode=graphics(3, base=0, length=0, scan=0)), result())
    for fmt, masks, bits in ((0, RGB, 32), (1, BGR, 32), (2, (224, 28, 3, 0), 8),
                             (2, (0xf800, 0x7e0, 31, 0), 16), (2, (*RGB[:3], 0), 24),
                             (2, (1, 2, 4, 1 << 31), 32)):
        for scan in (7, 8, 17):
            pitch = scan * (bits // 8)
            length = pitch * 3
            data = snapshot([new], graphics(fmt, masks, scan=scan, length=length))
            yield record(data, result(new[1], (BASE, length, 7, 3, pitch, bits, *masks)))
    for kwargs in (dict(scan=6), dict(scan=2**32-1), dict(width=0), dict(height=0),
                   dict(fmt=4), dict(length=0), dict(base=0), dict(base=2**64-95),
                   dict(maximum=0), dict(index=3), dict(info=0), dict(info=2**64-35),
                   dict(size=35), dict(version=1), dict(fmt=2, masks=(1, 2, 0, 4)),
                   dict(fmt=2, masks=(3, 2, 4, 0)), dict(fmt=2, masks=(1, 2, 4, 5))):
        yield record(snapshot(mode=graphics(**kwargs)))


def live_values(data, display):
    length, present, address = unpack_from("<IIQ", data)
    size, = unpack_from("<I", data, 104)
    count, = unpack_from("<Q", data, 196)
    if (length != len(data) or length != 92 + size + 24 * count or present != display
            or not 0 < address < 128 << 20):
        raise SystemExit("wrong live EFI table extent or display presence")
    tables = dict(unpack_from("<16sQ", data, 92 + size + 24*i) for i in range(count))
    rsdp = tables.get(ACPI, tables.get(LEGACY))
    if not rsdp or rsdp >= 128 << 20:
        raise SystemExit("missing OVMF ACPI pointer")
    screen = None
    if display:
        base, span, version, width, height, fmt, *masks, scan = unpack_from("<QQ9I", data, 40)
        if version or fmt not in (0, 1) or not width or not height or scan < width:
            raise SystemExit("unexpected OVMF VGA mode")
        screen = (base, span, width, height, 4 * scan, 32, *(RGB if fmt == 0 else BGR))
    return rsdp, screen, address, size


def live(program, data, display):
    # The probe already compared the complete capture to the live tables.
    rsdp, screen, address, size = live_values(data, display)
    check(program, [record(data, result(rsdp, screen, address, size))], "OVMF")
    mode = f"{screen[2]}x{screen[3]}, pitch {screen[4]}" if screen else "no GOP"
    return f"RSDP {rsdp:#x}, {mode}"


if __name__ == "__main__":
    # Exactly enough bytes for visible pixels, too few for padded scan lines.
    short = snapshot(mode=graphics(length=7 * 4 * 3))
    check(sys.argv[1], [record(short)], "padded scan lines")
    cases = list(fixtures())
    check(sys.argv[1], cases, "generated tables")
    print(f"Checked {len(cases) + 1} EFI table and display cases")
