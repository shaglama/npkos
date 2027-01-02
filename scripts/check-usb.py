#!/usr/bin/env python3
"""Check USB descriptor bounds and selection against known configuration layouts."""

import argparse
from random import Random
from struct import pack
import subprocess

DEVICE = bytes.fromhex("12 01 00 02 ef 02 01 40 34 12 cd ab 10 01 01 02 03 02")
REJECT = 2
MISSING = 3


def descriptor(kind, fields=b""):
    return bytes([2 + len(fields), kind]) + fields


def endpoint(address, attributes=2, extra=b""):
    return descriptor(5, pack("<BBHB", address, attributes, 0x0200, 7) + extra)


def interface(number, alternate, count, extra=b""):
    return descriptor(4, bytes([number, alternate, count, 3, 1, 2, 7]) + extra)


def configuration(count, body, extra=b""):
    n = 9 + len(extra) + len(body)
    return descriptor(2, pack("<HBBBBB", n, count, 3, 5, 0xa0, 50) + extra) + body


def request(data, number=0, alternate=0, *, room=1020, start=0, size=0, offsets=()):
    # Expected extents come from construction, independently of bLength.
    return (pack("<BBBHHHB", 1, number, alternate, room, start, size, len(offsets))
            + b"".join(pack("<H", i) for i in offsets) + data)


def examples():
    unknown = descriptor(0xee)
    default = interface(0, 0, 1) + endpoint(0x81)
    # Zero length after the complete setting. A scan that stops at the
    # selected interface or silently skips two bytes accepts this.
    bad = configuration(1, default + b"\x00\xee")
    yield "zero length", request(bad, start=9, size=18, offsets=[9]), REJECT
    for data in (DEVICE, bytes([20]) + DEVICE[1:] + b"\xff\x00"):
        yield "device", b"\0" + data, 0
        for cut in range(len(data)):
            yield f"device prefix {cut}", b"\0" + data[:cut], REJECT
    for data in (DEVICE + b"\0", DEVICE[:-1] + b"\0", bytes([17]) + DEVICE[1:17],
                 bytes([18, 2]) + DEVICE[2:]):
        yield "bad device", b"\0" + data, REJECT

    zero = interface(0, 0, 0)
    second = interface(1, 0, 1) + endpoint(1)
    extended = (interface(0, 255, 2, b"\0") + unknown + endpoint(0x81, 1, b"\0\0")
                + descriptor(0x25, b"\x01") + endpoint(2, 3))
    small = configuration(1, default)
    multiple = configuration(2, unknown + extended + second + default, b"\0\0")
    for data in (configuration(1, zero), small, multiple):
        for cut in range(len(data)):
            yield f"configuration prefix {cut}", request(data[:cut]), REJECT
    yield "empty default", request(configuration(1, zero), start=9, size=9), 0
    yield "exact scratch", request(small, room=4, start=9, size=16, offsets=[9]), 0
    yield "short scratch", request(small, room=3), REJECT
    yield "extended", request(multiple, 0, 255, start=13, size=len(extended), offsets=[12, 24]), 0
    yield "opposite direction", request(multiple, 1, start=13 + len(extended), size=16, offsets=[9]), 0
    yield "return to default", request(multiple, start=len(multiple) - 16, size=16, offsets=[9]), 0
    yield "missing setting", request(multiple, 0, 1), MISSING
    yield "missing interface", request(multiple, 2), MISSING
    mixed = interface(0, 0, 3) + endpoint(0x81, 0) + endpoint(15) + endpoint(0x8f)
    yield "control and both directions", request(
        configuration(1, mixed), start=9, size=len(mixed), offsets=[9, 16, 23]), 0

    for label, data in [
        ("wrong total", small + unknown), ("bad header", bytes([8]) + small[1:]),
        ("wrong type", bytes([9, 7]) + small[2:]), ("zero interfaces", configuration(0, zero)),
        ("unconfigured", small[:5] + b"\0" + small[6:]),
        ("missing interface", configuration(2, default)),
        ("interface number", configuration(1, second)),
        ("no default", configuration(1, extended)),
        ("no descriptors", configuration(1, b"")),
    ]:
        yield label, request(data), REJECT

    for body in [default + tail for tail in (
            b"\x02", b"\x01\xee", b"\x03\xee", descriptor(1), small, descriptor(3),
            descriptor(4, bytes(6)), descriptor(5, bytes(4)), default, extended + extended)]:
        yield "bad tail", request(configuration(1, body)), REJECT
    for body in (endpoint(1) + zero, zero + endpoint(1), interface(0, 0, 1),
                 interface(0, 0, 1) + endpoint(1)[:-1],
                 interface(0, 0, 1) + descriptor(5, bytes([0x81, 2, 64, 0])),
                 interface(0, 0, 1) + endpoint(1, 2, b"\0\0")[:-1],
                 interface(0, 0, 2) + endpoint(1) + endpoint(1),
                 interface(0, 0, 2) + endpoint(0x8f) + endpoint(0x8f),
                 interface(0, 0, 2) + endpoint(1, 0) + endpoint(0x81),
                 interface(0, 0, 2) + endpoint(0x81) + endpoint(1, 0)):
        yield "endpoint list", request(configuration(1, body)), REJECT
    yield "unfinished setting", request(configuration(2, interface(0, 0, 1) + second)), REJECT
    yield "long header", request(bytes([255]) + small[1:]), REJECT
    for address in (0, 0x80, 0x10, 0x9f, 0xff):
        yield "bad address", request(configuration(1, interface(0, 0, 1) + endpoint(address))), REJECT
    for address, attributes in ((1, 2), (0x81, 0)):
        other = interface(0, 1, 1) + endpoint(address, attributes)
        yield "owner in another setting", request(configuration(2, zero + other + second)), REJECT

    many = b"".join(interface(i, 0, 0) for i in range(254))
    last = interface(254, 0, 1) + endpoint(0x8f)
    yield "all interfaces", request(
        configuration(255, many + last), 254, start=255 * 9, size=16, offsets=[9]), 0
    conflict = interface(0, 1, 1) + endpoint(0x8f)
    yield "last owns IN 15", request(configuration(255, many + last + conflict)), REJECT
    many = b"".join(interface(0, i, 0) for i in range(256))
    yield "all settings", request(configuration(1, many), 0, 255, start=256 * 9, size=9), 0
    pad = descriptor(0xff, bytes(253)) * 256 + descriptor(0x24, bytes(228))
    large = configuration(1, pad + default)
    yield "maximum total", request(large, start=65535 - 16, size=16, offsets=[9]), 0


def generated(count):
    rng = Random(1261)
    for i in range(count):
        # Partition addresses by interface. Different settings on the same
        # interface can reuse them, even with a different transfer type.
        n = rng.randrange(1, 9)
        settings = []
        for number in range(n):
            pool = [p | d for p in range(1 + number, 16, n) for d in (0, 128)]
            for alt in [0, *rng.sample(range(1, 256), rng.randrange(4))]:
                addresses = rng.sample(pool, rng.randrange(len(pool) + 1))
                data = interface(number, alt, len(addresses))
                offsets = []
                for addr in addresses:
                    data += descriptor(0x24, rng.randbytes(rng.randrange(16)))
                    offsets.append(len(data))
                    data += endpoint(addr, rng.randrange(1, 4))
                settings.append((number, alt, data, offsets))
        rng.shuffle(settings)
        number, alt, selected, offsets = rng.choice(settings)
        body = b""
        for a, b, data, _ in settings:
            if (a, b) == (number, alt):
                start = 9 + len(body)
            body += data
        valid = configuration(n, body)
        yield f"generated {i}", request(valid, number, alt, room=n * 4, start=start,
                                         size=len(selected), offsets=offsets), 0
        yield f"duplicate {i}", request(configuration(n, body + selected)), REJECT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", nargs="+")
    parser.add_argument("--generated", type=int, default=32)
    args = parser.parse_args()
    if args.generated < 0:
        parser.error("--generated must be nonnegative")
    for program in args.program:
        total = 0
        for cases in (examples(), generated(args.generated)):
            for name, packet, expected in cases:
                status = subprocess.run([program], input=packet, timeout=5).returncode
                if status != expected:
                    raise SystemExit(f"{name}: USB test exited {status}, expected {expected}")
                total += 1
        print(f"{program} passed {total} USB descriptor checks")


if __name__ == "__main__":
    main()
