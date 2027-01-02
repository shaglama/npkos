#!/usr/bin/env python3
"""Check HID 1.11 report descriptor parsing, bounds, padding and usage lookup."""

import argparse
from random import Random
from struct import pack
import subprocess

INPUT, OUTPUT, FEATURE = 0, 1, 2
# Main item tags (bType = 0)
MAIN_INPUT, MAIN_OUTPUT, MAIN_COLLECTION, MAIN_FEATURE, MAIN_END = 8, 9, 10, 11, 12
# Global item tags (bType = 1)
(G_PAGE, G_LOG_MIN, G_LOG_MAX, G_PHYS_MIN, G_PHYS_MAX,
 G_UNIT_EXP, G_UNIT, G_SIZE, G_ID, G_COUNT, G_PUSH, G_POP) = range(12)
# Local item tags (bType = 2)
(L_USAGE, L_UMIN, L_UMAX, L_DIDX, L_DMIN, L_DMAX,
 _, L_SIDX, L_SMIN, L_SMAX, L_DELIM) = range(11)


def short_u(item_type, tag, value=None, size=None):
    if value is None:
        return bytes([(tag << 4) | (item_type << 2)])
    if size is None:
        if value <= 0xff:
            size = 1
        elif value <= 0xffff:
            size = 2
        else:
            size = 4
    code = {0: 0, 1: 1, 2: 2, 4: 3}[size]
    prefix = bytes([(tag << 4) | (item_type << 2) | code])
    if size == 0:
        return prefix
    return prefix + value.to_bytes(size, "little")


def short_s(item_type, tag, value, size=None):
    if size is None:
        if -128 <= value <= 127:
            size = 1
        elif -32768 <= value <= 32767:
            size = 2
        else:
            size = 4
    code = {0: 0, 1: 1, 2: 2, 4: 3}[size]
    prefix = bytes([(tag << 4) | (item_type << 2) | code])
    if size == 0:
        return prefix
    return prefix + value.to_bytes(size, "little", signed=True)


def main_item(tag, value=None, size=None):
    return short_u(0, tag, value, size)


def glob_u(tag, value=None, size=None):
    return short_u(1, tag, value, size)


def glob_s(tag, value, size=None):
    return short_s(1, tag, value, size)


def loc_u(tag, value=None, size=None):
    return short_u(2, tag, value, size)


def long_item(long_tag, payload=b""):
    return bytes([0xfe, len(payload), long_tag]) + payload


def reject(desc, *, max_reports=64, max_fields=128, max_usages=256):
    return pack("<BBBBHH", 0, max_reports, max_fields, 0, max_usages, len(desc)) + desc


def accept(desc, *, numbered=False, reports=(), fields=(), usage_queries=(),
           max_reports=64, max_fields=128, max_usages=256):
    r_bytes = b"".join(pack("<BBII", d, rid, bits, nbytes) for d, rid, bits, nbytes in reports)
    f_bytes = b"".join(
        pack("<BBIIIIiiiibII", d, rid, off, sz, cnt, flg, lmin, lmax, pmin, pmax, uexp, ucode, app)
        for d, rid, off, sz, cnt, flg, lmin, lmax, pmin, pmax, uexp, ucode, app in fields
    )
    u_bytes = b"".join(
        pack("<BBII", fi, 0 if want is None else 1, ui, 0 if want is None else want)
        for fi, ui, want in usage_queries
    )
    return (pack("<BBBBHHBBH", 1, max_reports, max_fields, 1 if numbered else 0,
                 max_usages, len(desc), len(reports), len(fields), len(usage_queries))
            + r_bytes + f_bytes + u_bytes + desc)


# Exact 74-byte descriptor from the development guest's QEMU USB Tablet.
QEMU_TABLET = bytes.fromhex(
    "05010902a1010901a100050919012905"
    "15002501950575018102950175038101"
    "050109300931150026ff7f350046ff7f"
    "751095028102050109381581257f3500"
    "4500750895018106c0c0"
)


def overflow_multiply():
    # Multiplying report_count * report_size in 32-bit wraps to 0 or 8 bits!
    # Must be checked BEFORE multiplying (M12.40 and M12.8 Must catch).
    for size, count, flags in (
        (16, 0x10000000, 1),          # 16 * 2^28 = 2^32 == 0 mod 2^32
        (8, 0x20000001, 1),           # 8 * (2^29 + 1) = 8 mod 2^32
        (0x80000000, 2, 1),           # 2^31-bit field * 2 = 0 mod 2^32
        (0x80000000, 1, 2),           # 2^31-bit data field
        (32, 0x08000001, 2),          # 32 * (2^27 + 1) = 32 mod 2^32
        (1, 65537, 1),                # 1 bit over HID_MAX_REPORT_BITS
        (33, 1, 2),                   # 1 bit over HID_MAX_FIELD_BITS for Data
        (0, 1, 1),                    # zero width with nonzero count
        (0, 1, 2),                    # zero width Data field
        (0xffffffff, 0xffffffff, 1),  # huge * huge
    ):
        d = (glob_u(G_PAGE, 1) + loc_u(L_USAGE, 1) + glob_s(G_LOG_MIN, 0) + glob_s(G_LOG_MAX, 1)
             + glob_u(G_SIZE, size) + glob_u(G_COUNT, count) + main_item(MAIN_INPUT, flags))
        yield reject(d)
    # Exact 65,536-bit constant report passes; adding 1 more bit fails.
    exact = glob_u(G_SIZE, 64) + glob_u(G_COUNT, 1024) + main_item(MAIN_INPUT, 1)
    yield accept(exact, reports=[(INPUT, 0, 65536, 8192)])
    yield reject(exact + glob_u(G_SIZE, 1) + glob_u(G_COUNT, 1) + main_item(MAIN_INPUT, 1))
    # Zero count contributes zero bits and emits no field.
    zero_cnt = glob_u(G_SIZE, 0) + glob_u(G_COUNT, 0) + main_item(MAIN_INPUT, 1)
    yield accept(zero_cnt)


def standard_devices():
    # 1. Guest QEMU USB Tablet (74 bytes): buttons, padding, abs X/Y, rel Wheel with phys reset.
    yield accept(
        QEMU_TABLET,
        reports=[(INPUT, 0, 48, 6)],
        fields=[
            (INPUT, 0, 0, 1, 5, 2, 0, 1, 0, 1, 0, 0, 0x00010002),
            (INPUT, 0, 8, 16, 2, 2, 0, 32767, 0, 32767, 0, 0, 0x00010002),
            (INPUT, 0, 40, 8, 1, 6, -127, 127, -127, 127, 0, 0, 0x00010002),
        ],
        usage_queries=[
            (0, 0, 0x00090001), (0, 4, 0x00090005), (0, 5, None),
            (1, 0, 0x00010030), (1, 1, 0x00010031), (1, 2, None),
            (2, 0, 0x00010038), (2, 1, None),
        ],
    )

    # 2. USB Boot Keyboard: Input modifiers, Constant byte, Output LEDs + pad, Input key array.
    kbd = (
        glob_u(G_PAGE, 1) + loc_u(L_USAGE, 6) + main_item(MAIN_COLLECTION, 1)
        + glob_u(G_PAGE, 7) + loc_u(L_UMIN, 224) + loc_u(L_UMAX, 231)
        + glob_s(G_LOG_MIN, 0) + glob_s(G_LOG_MAX, 1)
        + glob_u(G_SIZE, 1) + glob_u(G_COUNT, 8) + main_item(MAIN_INPUT, 2)
        + glob_u(G_COUNT, 1) + glob_u(G_SIZE, 8) + main_item(MAIN_INPUT, 1)
        + glob_u(G_COUNT, 5) + glob_u(G_SIZE, 1) + glob_u(G_PAGE, 8)
        + loc_u(L_UMIN, 1) + loc_u(L_UMAX, 5) + main_item(MAIN_OUTPUT, 2)
        + glob_u(G_COUNT, 1) + glob_u(G_SIZE, 3) + main_item(MAIN_OUTPUT, 1)
        + glob_u(G_COUNT, 6) + glob_u(G_SIZE, 8)
        + glob_s(G_LOG_MIN, 0) + glob_s(G_LOG_MAX, 101)
        + glob_u(G_PAGE, 7) + loc_u(L_UMIN, 0) + loc_u(L_UMAX, 101)
        + main_item(MAIN_INPUT, 0)
        + main_item(MAIN_END)
    )
    yield accept(
        kbd,
        reports=[(INPUT, 0, 64, 8), (OUTPUT, 0, 8, 1)],
        fields=[
            (INPUT, 0, 0, 1, 8, 2, 0, 1, 0, 1, 0, 0, 0x00010006),
            (OUTPUT, 0, 0, 1, 5, 2, 0, 1, 0, 1, 0, 0, 0x00010006),
            (INPUT, 0, 16, 8, 6, 0, 0, 101, 0, 101, 0, 0, 0x00010006),
        ],
        usage_queries=[
            (0, 0, 0x000700e0), (0, 7, 0x000700e7), (0, 8, None),
            (1, 0, 0x00080001), (1, 4, 0x00080005), (1, 5, None),
            (2, 0, 0x00070000), (2, 4, 0x00070004), (2, 101, 0x00070065), (2, 102, None),
        ],
    )

    # 3. Multi-Report-ID composite device with Push/Pop, Consumer Control range, Feature & Output.
    combo = (
        glob_u(G_PAGE, 1) + loc_u(L_USAGE, 2) + main_item(MAIN_COLLECTION, 1)
        + glob_u(G_ID, 1)
        + glob_u(G_PAGE, 9) + loc_u(L_UMIN, 1) + loc_u(L_UMAX, 3)
        + glob_s(G_LOG_MIN, 0) + glob_s(G_LOG_MAX, 1)
        + glob_u(G_SIZE, 1) + glob_u(G_COUNT, 3) + main_item(MAIN_INPUT, 2)
        + glob_u(G_SIZE, 5) + glob_u(G_COUNT, 1) + main_item(MAIN_INPUT, 1)
        + glob_u(G_PUSH)
        + glob_u(G_PAGE, 0xff00) + loc_u(L_USAGE, 1)
        + glob_s(G_LOG_MIN, 0) + glob_s(G_LOG_MAX, 255)
        + glob_u(G_SIZE, 8) + glob_u(G_COUNT, 2) + main_item(MAIN_FEATURE, 2)
        + glob_u(G_POP)
        + glob_u(G_PAGE, 1) + loc_u(L_USAGE, 0x30) + loc_u(L_USAGE, 0x31)
        + glob_s(G_LOG_MIN, -127) + glob_s(G_LOG_MAX, 127)
        + glob_u(G_SIZE, 8) + glob_u(G_COUNT, 2) + main_item(MAIN_INPUT, 6)
        + main_item(MAIN_END)
        + glob_u(G_PAGE, 0x0c) + loc_u(L_USAGE, 1) + main_item(MAIN_COLLECTION, 1)
        + glob_u(G_ID, 2)
        + loc_u(L_UMIN, 1) + loc_u(L_UMAX, 0x029c)
        + glob_s(G_LOG_MIN, 1) + glob_s(G_LOG_MAX, 0x029c)
        + glob_u(G_SIZE, 16) + glob_u(G_COUNT, 1) + main_item(MAIN_INPUT, 0)
        + glob_u(G_ID, 3)
        + loc_u(L_USAGE, 0x00080001, size=4)
        + glob_s(G_LOG_MIN, 0) + glob_s(G_LOG_MAX, 1)
        + glob_u(G_SIZE, 1) + glob_u(G_COUNT, 3) + main_item(MAIN_OUTPUT, 2)
        + main_item(MAIN_END)
    )
    yield accept(
        combo,
        numbered=True,
        reports=[(INPUT, 1, 24, 4), (FEATURE, 1, 16, 3), (INPUT, 2, 16, 3), (OUTPUT, 3, 3, 2)],
        fields=[
            (INPUT, 1, 0, 1, 3, 2, 0, 1, 0, 1, 0, 0, 0x00010002),
            (FEATURE, 1, 0, 8, 2, 2, 0, 255, 0, 255, 0, 0, 0x00010002),
            (INPUT, 1, 8, 8, 2, 6, -127, 127, -127, 127, 0, 0, 0x00010002),
            (INPUT, 2, 0, 16, 1, 0, 1, 0x029c, 1, 0x029c, 0, 0, 0x000c0001),
            (OUTPUT, 3, 0, 1, 3, 2, 0, 1, 0, 1, 0, 0, 0x000c0001),
        ],
        usage_queries=[
            # Variable field with 1 usage and count=3 repeats the last usage for indices 0..2.
            (4, 0, 0x00080001), (4, 1, 0x00080001), (4, 2, 0x00080001), (4, 3, None),
            (3, 0, 0x000c0001), (3, 0x029b, 0x000c029c), (3, 0x029c, None),
        ],
    )

    # 4. Physical limits, Unit, Unit Exponent (-2 via 0x0e and -8 via 0x08), 32-bit signed min/max.
    sensor = (
        glob_u(G_PAGE, 1) + loc_u(L_USAGE, 4) + main_item(MAIN_COLLECTION, 1)
        + loc_u(L_USAGE, 0x30)
        + glob_s(G_LOG_MIN, -2147483648, size=4) + glob_s(G_LOG_MAX, 2147483647, size=4)
        + glob_s(G_PHYS_MIN, -1000) + glob_s(G_PHYS_MAX, 1000)
        + glob_u(G_UNIT_EXP, 0x0e) + glob_u(G_UNIT, 0x11)
        + glob_u(G_SIZE, 32) + glob_u(G_COUNT, 1) + main_item(MAIN_INPUT, 0x42)
        + main_item(MAIN_END)
    )
    yield accept(
        sensor,
        reports=[(INPUT, 0, 32, 4)],
        fields=[(INPUT, 0, 0, 32, 1, 0x42, -2147483648, 2147483647, -1000, 1000, -2, 0x11, 0x00010004)],
        usage_queries=[(0, 0, 0x00010030)],
    )

    # Every proper truncation of each single-collection descriptor must be rejected.
    for desc in (QEMU_TABLET, kbd, sensor):
        for cut in range(len(desc)):
            yield reject(desc[:cut])
    # For the two-collection combo descriptor, check every truncation inside either collection.
    split = combo.index(glob_u(G_PAGE, 0x0c))
    for cut in range(len(combo)):
        if cut not in (split, split + 2):
            yield reject(combo[:cut])


def items_and_state():
    # Empty descriptor.
    yield reject(b"")

    # Long items (0xFE): 0-byte, 3-byte, 255-byte payloads skipped cleanly.
    for payload in (b"", b"\x01\x02\x03", bytes(255)):
        d = (glob_u(G_PAGE, 1) + loc_u(L_USAGE, 0x30) + long_item(0xf0, payload)
             + glob_s(G_LOG_MIN, 0) + glob_s(G_LOG_MAX, 1)
             + glob_u(G_SIZE, 1) + glob_u(G_COUNT, 1) + main_item(MAIN_INPUT, 2))
        yield accept(d, reports=[(INPUT, 0, 1, 1)],
                     fields=[(INPUT, 0, 0, 1, 1, 2, 0, 1, 0, 1, 0, 0, 0)],
                     usage_queries=[(0, 0, 0x00010030)])
    # Truncated long items.
    yield reject(b"\xfe")
    yield reject(b"\xfe\x00")
    yield reject(b"\xfe\x04\xf0\x01\x02\x03")

    # Reserved short item type 3 (except 0xFE long item).
    for byte in range(256):
        if (byte & 0x0c) == 0x0c and byte != 0xfe:
            yield reject(bytes([byte]) + bytes(4))

    # Reserved Main / Global / Local tags.
    for tag in (0, 1, 2, 3, 4, 5, 6, 7, 13, 14, 15):
        yield reject(main_item(tag, 0))
    for tag in (12, 13, 14, 15):
        yield reject(glob_u(tag, 0))
    for tag in (6, 11, 12, 13, 14, 15):
        yield reject(loc_u(tag, 0))

    # Nonzero payload on Push, Pop, End Collection.
    yield reject(glob_u(G_PUSH, 0, size=1) + glob_u(G_POP))
    yield reject(glob_u(G_PUSH) + glob_u(G_POP, 0, size=1))
    yield reject(main_item(MAIN_COLLECTION, 1) + main_item(MAIN_END, 0, size=1))

    # Global Push/Pop stack depth: 16 passes, 17 fails; underflow & unpopped fail.
    empty_col = main_item(MAIN_COLLECTION, 0) + main_item(MAIN_END)
    yield accept(glob_u(G_PUSH) * 16 + empty_col + glob_u(G_POP) * 16)
    yield reject(glob_u(G_PUSH) * 17 + empty_col + glob_u(G_POP) * 17)
    yield reject(glob_u(G_POP))
    yield reject(glob_u(G_PUSH) + empty_col)
    # Descriptor with only global/local items and no Main item is rejected.
    yield reject(glob_u(G_PAGE, 1))
    yield reject(glob_u(G_PAGE, 1) + loc_u(L_USAGE, 2))
    yield reject(empty_col + loc_u(L_USAGE, 2))

    # Collection nesting depth: 16 passes, 17 fails; underflow, unclosed, reserved type fail.
    yield accept(main_item(MAIN_COLLECTION, 0) * 16 + main_item(MAIN_END) * 16)
    yield reject(main_item(MAIN_COLLECTION, 0) * 17 + main_item(MAIN_END) * 17)
    yield reject(main_item(MAIN_END))
    yield reject(main_item(MAIN_COLLECTION, 1))
    for ctype in (7, 0x7f, 256):
        yield reject(main_item(MAIN_COLLECTION, ctype) + main_item(MAIN_END))
    for ctype in (0, 1, 2, 3, 4, 5, 6, 0x80, 0xff):
        yield accept(main_item(MAIN_COLLECTION, ctype) + main_item(MAIN_END))

    # Report ID rules: 0 invalid, >255 invalid, mixing unnumbered with numbered invalid.
    yield reject(glob_u(G_ID, 0))
    yield reject(glob_u(G_ID, 256))
    yield reject(glob_u(G_SIZE, 8) + glob_u(G_COUNT, 1) + main_item(MAIN_INPUT, 1)
                 + glob_u(G_ID, 1) + main_item(MAIN_INPUT, 1))
    # Usage Page > 0xffff rejected.
    yield reject(glob_u(G_PAGE, 0x10000))

    # Logical Min > Logical Max (including classic 1-byte 0xFF = -1 bug) & Physical Min > Max.
    yield reject(glob_s(G_LOG_MIN, 0) + b"\x25\xff" + glob_u(G_SIZE, 8) + glob_u(G_COUNT, 1)
                 + main_item(MAIN_INPUT, 2))
    yield reject(glob_s(G_LOG_MIN, 10) + glob_s(G_LOG_MAX, 5) + glob_u(G_SIZE, 8)
                 + glob_u(G_COUNT, 1) + main_item(MAIN_INPUT, 2))
    yield reject(glob_s(G_LOG_MIN, 0) + glob_s(G_LOG_MAX, 10)
                 + glob_s(G_PHYS_MIN, 5) + glob_s(G_PHYS_MAX, 2)
                 + glob_u(G_SIZE, 8) + glob_u(G_COUNT, 1) + main_item(MAIN_INPUT, 2))

    # Usage range rules & bounds: span 4096 passes, 4097 and 65536 fail; mismatched pages fail.
    base_item = glob_s(G_LOG_MIN, 0) + glob_s(G_LOG_MAX, 1) + glob_u(G_SIZE, 1) + glob_u(G_COUNT, 1)
    yield accept(glob_u(G_PAGE, 9) + loc_u(L_UMIN, 1) + loc_u(L_UMAX, 4096) + base_item
                 + main_item(MAIN_INPUT, 0),
                 reports=[(INPUT, 0, 1, 1)],
                 fields=[(INPUT, 0, 0, 1, 1, 0, 0, 1, 0, 1, 0, 0, 0)],
                 usage_queries=[(0, 0, 0x00090001), (0, 4095, 0x00091000), (0, 4096, None)])
    yield reject(glob_u(G_PAGE, 9) + loc_u(L_UMIN, 1) + loc_u(L_UMAX, 4097) + base_item
                 + main_item(MAIN_INPUT, 0))
    yield reject(glob_u(G_PAGE, 9) + loc_u(L_UMIN, 0) + loc_u(L_UMAX, 0xffff) + base_item
                 + main_item(MAIN_INPUT, 0))
    yield reject(glob_u(G_PAGE, 9) + loc_u(L_UMIN, 5) + loc_u(L_UMAX, 4) + base_item
                 + main_item(MAIN_INPUT, 2))
    yield reject(loc_u(L_UMIN, 0x00010001, size=4) + loc_u(L_UMAX, 0x00020005, size=4)
                 + base_item + main_item(MAIN_INPUT, 2))
    yield reject(glob_u(G_PAGE, 9) + loc_u(L_UMIN, 1) + base_item + main_item(MAIN_INPUT, 2))
    yield reject(glob_u(G_PAGE, 9) + loc_u(L_UMAX, 5) + base_item + main_item(MAIN_INPUT, 2))
    yield reject(glob_u(G_PAGE, 9) + loc_u(L_UMIN, 1) + loc_u(L_UMIN, 2) + loc_u(L_UMAX, 5)
                 + base_item + main_item(MAIN_INPUT, 2))
    yield reject(glob_u(G_PAGE, 9) + loc_u(L_UMIN, 1))  # dangling at EOF

    # Delimiter rules: preferred first usage wins; aliases ignored; malformed delimiters fail.
    delim_ok = (glob_u(G_PAGE, 1) + loc_u(L_DELIM, 1) + loc_u(L_USAGE, 0x30)
                + loc_u(L_USAGE, 0x31) + loc_u(L_DELIM, 0) + base_item + main_item(MAIN_INPUT, 2))
    yield accept(delim_ok, reports=[(INPUT, 0, 1, 1)],
                 fields=[(INPUT, 0, 0, 1, 1, 2, 0, 1, 0, 1, 0, 0, 0)],
                 usage_queries=[(0, 0, 0x00010030), (0, 1, None)])
    yield reject(glob_u(G_PAGE, 1) + loc_u(L_DELIM, 1) + loc_u(L_DELIM, 0))
    yield reject(glob_u(G_PAGE, 1) + loc_u(L_DELIM, 1) + loc_u(L_USAGE, 1) + loc_u(L_DELIM, 1))
    yield reject(glob_u(G_PAGE, 1) + loc_u(L_DELIM, 0))
    yield reject(glob_u(G_PAGE, 1) + loc_u(L_DELIM, 2))
    yield reject(glob_u(G_PAGE, 1) + loc_u(L_DELIM, 1) + loc_u(L_USAGE, 1)
                 + base_item + main_item(MAIN_INPUT, 2))

    # Caller buffer capacity bounds (exact fits; exact - 1 returns NIL cleanly).
    yield accept(QEMU_TABLET, reports=[(INPUT, 0, 48, 6)],
                 fields=[
                     (INPUT, 0, 0, 1, 5, 2, 0, 1, 0, 1, 0, 0, 0x00010002),
                     (INPUT, 0, 8, 16, 2, 2, 0, 32767, 0, 32767, 0, 0, 0x00010002),
                     (INPUT, 0, 40, 8, 1, 6, -127, 127, -127, 127, 0, 0, 0x00010002),
                 ], max_reports=1, max_fields=3, max_usages=4)
    yield reject(QEMU_TABLET, max_reports=0, max_fields=3, max_usages=4)
    yield reject(QEMU_TABLET, max_reports=1, max_fields=2, max_usages=4)
    yield reject(QEMU_TABLET, max_reports=1, max_fields=3, max_usages=3)


def generated(count):
    rng = Random(1265)
    for _ in range(count):
        numbered = rng.randrange(2) == 0
        n_apps = rng.randrange(1, 3)
        desc = bytearray()
        report_order = []
        report_bits = {}
        fields = []
        usage_queries = []
        rid_pool = rng.sample(range(1, 256), rng.randrange(1, 5)) if numbered else [0]
        cur_rid = 0

        for _ in range(n_apps):
            page = rng.choice((1, 7, 9, 0x0c, 0x0d))
            app_id = rng.randrange(1, 16)
            app = (page << 16) | app_id
            desc += glob_u(G_PAGE, page) + loc_u(L_USAGE, app_id) + main_item(MAIN_COLLECTION, 1)
            n_items = rng.randrange(1, 6)
            for _ in range(n_items):
                rid = rng.choice(rid_pool)
                if numbered and rid != cur_rid:
                    desc += glob_u(G_ID, rid)
                    cur_rid = rid
                direction = rng.choice((INPUT, OUTPUT, FEATURE))
                tag = (MAIN_INPUT, MAIN_OUTPUT, MAIN_FEATURE)[direction]
                is_const = rng.randrange(4) == 0
                key = (direction, rid)
                if key not in report_bits:
                    report_order.append(key)
                    report_bits[key] = 0
                if is_const:
                    sz = rng.choice((1, 3, 5, 8, 16))
                    cnt = rng.randrange(1, 4)
                    desc += glob_u(G_SIZE, sz) + glob_u(G_COUNT, cnt) + main_item(tag, 1)
                    report_bits[key] += sz * cnt
                else:
                    sz = rng.choice((1, 4, 8, 12, 16, 32))
                    cnt = rng.randrange(1, 5)
                    is_var = rng.randrange(2) == 0
                    flags = 2 if is_var else 0
                    if sz == 1:
                        lmin, lmax = 0, 1
                    elif rng.randrange(2) == 0:
                        lmin, lmax = -127, 127
                    else:
                        lmin, lmax = 0, (1 << min(sz, 15)) - 1
                    f_page = rng.choice((1, 7, 9, 0x0c))
                    desc += glob_u(G_PAGE, f_page)
                    u_start = rng.randrange(1, 50)
                    u_span = rng.randrange(1, 6)
                    if u_span == 1:
                        desc += loc_u(L_USAGE, u_start)
                    else:
                        desc += loc_u(L_UMIN, u_start) + loc_u(L_UMAX, u_start + u_span - 1)
                    desc += (glob_s(G_LOG_MIN, lmin) + glob_s(G_LOG_MAX, lmax)
                             + glob_u(G_SIZE, sz) + glob_u(G_COUNT, cnt)
                             + main_item(tag, flags))
                    fi = len(fields)
                    fields.append((direction, rid, report_bits[key], sz, cnt, flags,
                                   lmin, lmax, lmin, lmax, 0, 0, app))
                    usage_queries.append((fi, 0, (f_page << 16) | u_start))
                    last_u = (f_page << 16) | (u_start + u_span - 1)
                    if is_var:
                        end_i = min(cnt, u_span) - 1
                        usage_queries.append((fi, end_i, (f_page << 16) | (u_start + end_i)))
                        if cnt > u_span:
                            usage_queries.append((fi, cnt - 1, last_u))
                        usage_queries.append((fi, cnt, None))
                    else:
                        usage_queries.append((fi, u_span - 1, last_u))
                        usage_queries.append((fi, u_span, None))
                    report_bits[key] += sz * cnt
            desc += main_item(MAIN_END)

        reports = [
            (d, rid, report_bits[(d, rid)], (report_bits[(d, rid)] + 7) // 8 + (1 if numbered else 0))
            for d, rid in report_order
        ]
        raw = bytes(desc)
        yield accept(raw, numbered=numbered, reports=reports, fields=fields,
                     usage_queries=usage_queries)
        # Mutate by dropping the final End Collection -> must be rejected.
        yield reject(raw[:-1])


def check(program, label, rows):
    batch = list(rows)
    run = subprocess.run([program], input=b"".join(batch), timeout=30)
    if run.returncode:
        raise SystemExit(f"{label}: HID test exited {run.returncode}")
    return len(batch)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", nargs="+")
    parser.add_argument("--generated", type=int, default=128)
    args = parser.parse_args()
    if args.generated < 0:
        parser.error("--generated must be nonnegative")
    for program in args.program:
        total = 0
        for group in (overflow_multiply, standard_devices, items_and_state):
            total += check(program, group.__name__, group())
        total += check(program, "generated", generated(args.generated))
        print(f"{program} passed {total} HID layout checks")
