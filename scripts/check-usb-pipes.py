#!/usr/bin/env python3
"""Check USB service limits against tables and complete descriptor chains."""

import argparse
from pathlib import Path
from runpy import run_path
from struct import pack
import subprocess

builders = run_path(str(Path(__file__).with_name("check-usb.py")))
descriptor = builders["descriptor"]
interface = builders["interface"]
configuration = builders["configuration"]
LOW, FULL, HIGH, SUPER, PLUS10, PLUS20 = range(6)
EP0 = (8, 64, 64, 9, 9, 9)
EMPTY = interface(0, 0, 0)


def endpoint(kind, packet, interval=1, address=0x81, extra=b""):
    return descriptor(5, pack("<BBHB", address, kind, packet, interval) + extra)


def companion(burst=0, flags=0, size=0, extra=b""):
    return descriptor(48, pack("<BBH", burst, flags, size) + extra)


def plus(size, reserved=0):
    return descriptor(49, pack("<HI", reserved, size))


def pipe(kind, packet, period=0, size=0, burst=1, transactions=1, streams=0, address=0x81):
    return pack("<BBHBBIII", address, kind, packet, burst, transactions, period, size, streams)


def case(speed, body, want, *, code=None, number=0, alt=0, index=0, count=1):
    # Keep bcdUSB fixed. Only the negotiated speed identifies the bus rules.
    dev = bytearray(builders["DEVICE"])
    dev[7] = EP0[speed] if code is None else code
    control = 512 if speed >= SUPER else dev[7]
    config = configuration(count, body)
    status = 0 if want is False else 1 if want is None else 2
    return (pack("<BBBBBHH", speed, number, alt, index, status, len(config), control)
            + dev + (want or bytes(18)) + config)


def single(speed, data, want, alt=0):
    body = (EMPTY if alt else b"") + interface(0, alt, 1) + data
    return case(speed, body, want, alt=alt)


def control():
    for speed, accepted in enumerate(({8}, {8, 16, 32, 64}, {64}, {9}, {9}, {9})):
        for code in range(256):
            yield case(speed, EMPTY, None if code in accepted else False, code=code)
        for n in (0, 8, 9, 16, 24, 32, 64, 65, 512, 1024):
            data = endpoint(0, n, 0)
            if speed >= SUPER:
                data += companion()
            good = n == 512 if speed >= SUPER else n in accepted
            yield single(speed, data, pipe(0, n) if good else False)


def legacy():
    for speed, accepted in ((LOW, ()), (FULL, (8, 16, 32, 64)), (HIGH, (512,))):
        for n in (0, 8, 16, 32, 63, 64, 128, 511, 512, 1024, 2048 + 64):
            yield single(speed, endpoint(2, n, 255), pipe(2, n) if n in accepted else False)
    for speed, n, interval, period in [
        (LOW, 8, 10, 10000), (LOW, 8, 255, 255000), (LOW, 9, 10, 0), (LOW, 1, 9, 0),
        (FULL, 64, 1, 1000), (FULL, 1, 255, 255000), (FULL, 65, 1, 0), (FULL, 8, 0, 0),
        (HIGH, 64, 16, 4096000), (HIGH, 65, 1, 0), (HIGH, 8, 17, 0), (HIGH, 1, 0, 0),
    ]:
        yield single(speed, endpoint(3, n, interval), pipe(3, n, period, n) if period else False)
    yield single(LOW, endpoint(1, 1), False, 1)
    yield single(FULL, endpoint(0x11, 3), pipe(0x11, 3, 1000, 3), 1)
    yield single(FULL, endpoint(0x15, 3), False, 1)
    yield single(FULL, endpoint(0x31, 3), False, 1)
    yield single(FULL, endpoint(1, 1023, 16), pipe(1, 1023, 32768000, 1023), 1)
    yield single(FULL, endpoint(1, 1024), False, 1)
    yield single(FULL, endpoint(1, 1, 17), False, 1)
    yield single(FULL, endpoint(1, 1, 0), False, 1)
    for speed, period in ((FULL, 1000), (HIGH, 125)):
        yield single(speed, endpoint(1, 0), pipe(1, 0, period))
        yield single(speed, endpoint(1, 1), False)
        yield single(speed, endpoint(1, 0x801), False, 1)
    for kind in (1, 3):
        yield single(HIGH, endpoint(kind, 0xc00, 2), False, 1)
        yield single(HIGH, endpoint(kind, 0x1400, 1), pipe(kind, 1024, 125, 3072, 1, 3), 1)
    # Sum the largest simultaneous pipe count per interface.
    a = endpoint(3, 8, 10)
    b = endpoint(0, 8, address=2)
    two = interface(0, 0, 1) + a + interface(0, 1, 2) + b + a
    yield case(LOW, two, pipe(0, 8, address=2), alt=1)
    yield case(LOW, two + interface(1, 0, 1) + endpoint(3, 4, 12, 3), False, count=2)
    yield case(LOW, interface(0, 0, 3) + a + b + endpoint(3, 4, 12, 3), False)


def packet_words():
    # USB 2.0 table 9-14, built from the three disjoint legal ranges.
    accepted = {}
    for count, minimum in ((1, 1), (2, 513), (3, 683)):
        for n in range(minimum, 1025):
            accepted[n + 2048 * (count - 1)] = pipe(3, n, 125, n * count, 1, count)
    for word in range(65536):
        yield single(HIGH, endpoint(3, word), accepted.get(word, False), 1)


def superspeed():
    bulk = endpoint(2, 1024)
    for data in (bulk, bulk + descriptor(0xee) + companion(), companion() + bulk + companion(),
                 bulk + descriptor(48, bytes(3)), bulk + companion() * 2,
                 bulk + companion() + plus(50000), bulk + companion(16),
                 bulk + companion(flags=17), bulk + companion(size=1),
                 bulk + companion(flags=32), endpoint(2, 512) + companion(),
                 endpoint(0, 512) + companion(1), endpoint(0, 512) + companion(flags=1),
                 endpoint(3, 1) + companion(1, 0, 2), endpoint(3, 8) + companion(size=9),
                 endpoint(3, 0) + companion(), endpoint(3, 1024) + companion(3, 0, 4096),
                 endpoint(0x13, 8, 7) + companion(size=8), endpoint(3, 8, 17) + companion(size=8),
                 endpoint(1, 1024) + companion(1, 3, 1024), endpoint(1, 8) + companion(0, 1, 8),
                 endpoint(1, 1024) + companion(15, 2, 49153)):
        yield single(SUPER, data, False, 1)
    yield single(HIGH, endpoint(2, 512) + companion(), False)
    yield single(SUPER, endpoint(1, 0) + companion(flags=128, size=1) + plus(8), False, 1)
    yield single(PLUS10, endpoint(1, 0) + companion(flags=128, size=1) + plus(8), False, 1)
    yield single(SUPER, endpoint(1, 1024) + companion(1, 4, 1024), False, 1)
    yield single(SUPER, endpoint(0x23, 8, 8) + companion(size=8), False)
    yield single(SUPER, endpoint(3, 1025) + companion(size=1), False)
    yield single(SUPER, endpoint(3, 1024) + companion(2, 0, 3072), pipe(3, 1024, 125, 3072, 3))
    yield single(SUPER, endpoint(0x13, 2, 8) + companion(size=2), pipe(0x13, 2, 16000, 2))
    yield single(SUPER, endpoint(1, 0) + companion(), pipe(1, 0, 125))
    yield single(SUPER, endpoint(1, 1024) + companion(15, 2, 49152),
                 pipe(1, 1024, 125, 49152, 16, 3), 1)
    for power in range(17):
        streams = 2**power if power else 0
        yield single(SUPER, bulk + companion(15, power), pipe(2, 1024, burst=16, streams=streams))

    iso = endpoint(1, 1024) + companion(15, 0x80, 1)
    for data in (iso, iso + descriptor(49, bytes(5)), iso + descriptor(0xee) + plus(50000),
                 iso + plus(50000, 1), iso + plus(50000) * 2, iso + plus(0), iso + plus(0xffffffff),
                 endpoint(1, 1024) + companion(15, 128, 0) + plus(50000),
                 endpoint(1, 1024) + companion(6, 128, 1) + plus(50000)):
        yield single(PLUS20, data, False, 1)
    yield single(SUPER, iso + plus(50000), False, 1)
    yield single(PLUS10, iso + plus(98303), pipe(1, 1024, 125, 98303, 16, 6), 1)
    yield single(PLUS10, iso + plus(98304), False, 1)
    yield single(PLUS20, iso + plus(98304), pipe(1, 1024, 125, 98304, 16, 6), 1)
    yield single(PLUS20, iso + plus(98305), False, 1)
    # With the extra descriptor the ordinary Mult bits must be ignored.
    yield single(PLUS10, endpoint(1, 1024) + companion(15, 0x83, 1) + plus(50000),
                 pipe(1, 1024, 125, 50000, 16, 4), 1)


def settings():
    first = interface(0, 0, 1) + endpoint(2, 1024) + companion()
    other = (interface(1, 7, 2) + endpoint(2, 1024, 0, 2, b"\0") + companion(extra=b"\0")
             + descriptor(0x25) + endpoint(3, 12, 4, 0x82) + companion(size=10))
    body = first + other + interface(1, 0, 0)
    yield case(SUPER, body, pipe(3, 12, 1000, 10, address=0x82), number=1, alt=7, index=1, count=2)
    yield case(SUPER, body, None, number=1, count=2)
    yield case(SUPER, body, None, index=1, count=2)
    yield case(SUPER, body, None, number=2, count=2)
    yield case(SUPER, body + interface(0, 1, 1) + endpoint(2, 1024), False, count=2)
    yield case(SUPER, body + companion(), False, count=2)
    yield case(HIGH, EMPTY + interface(0, 1, 1) + endpoint(2, 64), False)


def check(program, label, rows):
    batch = list(rows)
    run = subprocess.run([program], input=b"".join(batch), timeout=30)
    if run.returncode:
        raise SystemExit(f"{label}: USB pipe test exited {run.returncode}")
    return len(batch)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", nargs="+")
    for program in parser.parse_args().program:
        total = check(program, "four transactions", [single(HIGH, endpoint(3, 0x1c00), False, 1)])
        for group in (control, legacy, superspeed, settings, packet_words):
            total += check(program, group.__name__, group())
        print(f"{program} passed {total} USB pipe checks")
