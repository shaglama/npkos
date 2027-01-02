#!/usr/bin/env python3
"""Check HID 1.11 report value extraction, sign extension, Array lookup and encoding."""

import argparse
from pathlib import Path
from random import Random
from runpy import run_path
from struct import pack
import subprocess

hid = run_path(str(Path(__file__).with_name("check-hid.py")))
INPUT, OUTPUT, FEATURE = hid["INPUT"], hid["OUTPUT"], hid["FEATURE"]
MAIN_INPUT, MAIN_OUTPUT, MAIN_COLLECTION, MAIN_FEATURE, MAIN_END = (
    hid["MAIN_INPUT"], hid["MAIN_OUTPUT"], hid["MAIN_COLLECTION"],
    hid["MAIN_FEATURE"], hid["MAIN_END"]
)
G_PAGE, G_LOG_MIN, G_LOG_MAX, G_SIZE, G_ID, G_COUNT = (
    hid["G_PAGE"], hid["G_LOG_MIN"], hid["G_LOG_MAX"],
    hid["G_SIZE"], hid["G_ID"], hid["G_COUNT"]
)
L_USAGE, L_UMIN, L_UMAX = hid["L_USAGE"], hid["L_UMIN"], hid["L_UMAX"]
main_item, glob_u, glob_s, loc_u = hid["main_item"], hid["glob_u"], hid["glob_s"], hid["loc_u"]
QEMU_TABLET = hid["QEMU_TABLET"]


def read_case(desc, pkt, *, direction=INPUT, match_id=0, values=(), arrays=()):
    match_ok = 0 if match_id is None else 1
    want_rid = 0 if match_id is None else match_id
    vq = b"".join(
        pack("<BBBBIq", fi, 0, 0, 0, ei, 0) if want is None
        else pack("<BBBBIq", fi, 1, (1 if want[1] else 0) | (2 if want[2] else 0), 0, ei, want[0])
        for fi, ei, want in values
    )
    aq = b"".join(
        pack("<BBII", fi, 0 if want is None else 1, ei, 0 if want is None else want)
        for fi, ei, want in arrays
    )
    return (pack("<BBBBBBHH", 0, direction, match_ok, want_rid, len(values), len(arrays),
                 len(desc), len(pkt))
            + vq + aq + desc + pkt)


def write_case(desc, want_pkt, *, direction=OUTPUT, rid=0, room=None, expect_init=True, writes=()):
    if room is None:
        room = len(want_pkt)
    wq = b"".join(
        pack("<BBHIq", fi, 1 if ok else 0, 0, ei, val)
        for fi, ei, val, ok in writes
    )
    return (pack("<BBBBBBHH", 1, direction, rid, room, len(writes), 1 if expect_init else 0,
                 len(desc), len(want_pkt))
            + wq + desc + want_pkt)


def pack_bits(bit_offset, bit_size, value, buf):
    raw = value & ((1 << bit_size) - 1)
    for i in range(bit_size):
        pos = bit_offset + i
        if (raw >> i) & 1:
            buf[pos // 8] |= 1 << (pos % 8)
        else:
            buf[pos // 8] &= ~(1 << (pos % 8))


def signed_fields():
    # 1. Guest QEMU USB Tablet with negative Wheel (-1 = 0xff, -127 = 0x81).
    #    Bytes: [buttons(5b)|pad(3b), X_lo, X_hi, Y_lo, Y_hi, Wheel(s8)]
    pkt_neg1 = bytes([0x15, 0x00, 0x40, 0xff, 0x7f, 0xff])
    yield read_case(
        QEMU_TABLET, pkt_neg1, match_id=0,
        values=[
            (0, 0, (1, True, False)), (0, 1, (0, True, False)), (0, 2, (1, True, False)),
            (0, 3, (0, True, False)), (0, 4, (1, True, False)), (0, 5, None),
            (1, 0, (16384, True, False)), (1, 1, (32767, True, False)),
            (2, 0, (-1, True, False)),
        ],
    )
    pkt_min = bytes([0x00, 0x00, 0x00, 0x00, 0x00, 0x81])
    yield read_case(QEMU_TABLET, pkt_min, match_id=0, values=[(2, 0, (-127, True, False))])
    # Out-of-range -128 (0x80) on wheel without Null State -> in_range=False, null_state=False.
    pkt_oor = bytes([0x00, 0x00, 0x00, 0x00, 0x00, 0x80])
    yield read_case(QEMU_TABLET, pkt_oor, match_id=0, values=[(2, 0, (-128, False, False))])

    # 2. Unaligned 12-bit signed gamepad axes: -2048, -1, 0, +2047 packed in 6 bytes.
    axes = (glob_u(G_PAGE, 1) + loc_u(L_USAGE, 4) + main_item(MAIN_COLLECTION, 1)
            + loc_u(L_UMIN, 0x30) + loc_u(L_UMAX, 0x33)
            + glob_s(G_LOG_MIN, -2048) + glob_s(G_LOG_MAX, 2047)
            + glob_u(G_SIZE, 12) + glob_u(G_COUNT, 4) + main_item(MAIN_INPUT, 2)
            + main_item(MAIN_END))
    raw_axes = bytearray(6)
    for idx, val in enumerate((-2048, -1, 0, 2047)):
        pack_bits(idx * 12, 12, val, raw_axes)
    yield read_case(
        axes, bytes(raw_axes), match_id=0,
        values=[(0, 0, (-2048, True, False)), (0, 1, (-1, True, False)),
                (0, 2, (0, True, False)), (0, 3, (2047, True, False))],
    )

    # 3. 1-bit signed (-1..0), 32-bit signed extremes, and 32-bit unsigned extremes.
    extremes = (glob_u(G_PAGE, 1) + loc_u(L_USAGE, 1) + main_item(MAIN_COLLECTION, 1)
                + glob_s(G_LOG_MIN, -1) + glob_s(G_LOG_MAX, 0)
                + glob_u(G_SIZE, 1) + glob_u(G_COUNT, 2) + main_item(MAIN_INPUT, 2)
                + glob_s(G_LOG_MIN, -2147483648, size=4) + glob_s(G_LOG_MAX, 2147483647, size=4)
                + glob_u(G_SIZE, 32) + glob_u(G_COUNT, 2) + main_item(MAIN_INPUT, 2)
                + glob_s(G_LOG_MIN, 0) + glob_s(G_LOG_MAX, 2147483647, size=4)
                + glob_u(G_SIZE, 32) + glob_u(G_COUNT, 2) + main_item(MAIN_INPUT, 2)
                + main_item(MAIN_END))
    buf = bytearray(17)
    pack_bits(0, 1, -1, buf)
    pack_bits(1, 1, 0, buf)
    pack_bits(2, 32, -2147483648, buf)
    pack_bits(34, 32, 2147483647, buf)
    pack_bits(66, 32, 0x80000000, buf)  # unsigned > logical_max (2^31 - 1) -> in_range=False!
    pack_bits(98, 32, 0xffffffff, buf)
    yield read_case(
        extremes, bytes(buf), match_id=0,
        values=[
            (0, 0, (-1, True, False)), (0, 1, (0, True, False)),
            (1, 0, (-2147483648, True, False)), (1, 1, (2147483647, True, False)),
            (2, 0, (0x80000000, False, False)), (2, 1, (0xffffffff, False, False)),
        ],
    )


def recorded_devices():
    # 1. USB Boot Keyboard: Input report decoding + Output LED report encoding.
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
    # Left Shift (bit 1) + Right Shift (bit 5) = 0x22; keys: 'a'(4), 's'(22), Enter(40), out-of-range(120)
    kbd_in = bytes([0x22, 0xaa, 0x04, 0x16, 0x28, 120, 0x00, 0x00])
    yield read_case(
        kbd, kbd_in, direction=INPUT, match_id=0,
        values=[
            (0, 0, (0, True, False)), (0, 1, (1, True, False)), (0, 5, (1, True, False)),
            (2, 0, (4, True, False)), (2, 3, (120, False, False)),
            (1, 0, None),  # Output field cannot be read with Direction.Input!
        ],
        arrays=[
            (0, 0, None),  # Variable field -> hid_read_array_usage returns NIL!
            (2, 0, 0x00070004), (2, 1, 0x00070016), (2, 2, 0x00070028),
            (2, 3, None),       # Out-of-range keycode 120 > 101 -> NIL!
            (2, 4, 0x00070000),
            (2, 6, None),       # elem_idx >= count -> NIL!
        ],
    )
    # Extra trailing transport padding bytes are accepted; truncated packet is rejected.
    yield read_case(kbd, kbd_in + b"\xff\xff", direction=INPUT, match_id=0,
                    arrays=[(2, 0, 0x00070004)])
    yield read_case(kbd, kbd_in[:-1], direction=INPUT, match_id=None,
                    values=[(0, 0, None), (2, 0, None)], arrays=[(2, 0, None)])
    yield read_case(kbd, kbd_in, direction=FEATURE, match_id=None)

    # Encode Keyboard Output LED report: Num Lock (0) + Caps Lock (1) + Compose (3) = 0x0b.
    yield write_case(
        kbd, bytes([0x0b]), direction=OUTPUT, rid=0,
        writes=[
            (1, 0, 1, True), (1, 1, 1, True), (1, 3, 1, True),
            (1, 0, 2, False),   # out of [0, 1] and no Null State -> rejected, untouched
            (1, 5, 1, False),   # elem_idx >= 5 -> rejected
            (0, 0, 1, False),   # Input field on 1-byte Output packet -> rejected!
        ],
    )
    # Short init buffer (0 bytes) returns NIL without touching buffer; missing Feature returns NIL.
    yield write_case(kbd, b"", direction=OUTPUT, rid=0, room=0, expect_init=False)
    yield write_case(kbd, b"", direction=FEATURE, rid=0, room=8, expect_init=False)

    # 2. Multi-Report-ID Composite Device with Null State Array & Feature read/write.
    combo = (
        glob_u(G_PAGE, 0x0c) + loc_u(L_USAGE, 1) + main_item(MAIN_COLLECTION, 1)
        + glob_u(G_ID, 2)
        + loc_u(L_UMIN, 1) + loc_u(L_UMAX, 0x029c)
        + glob_s(G_LOG_MIN, 1) + glob_s(G_LOG_MAX, 0x029c)
        + glob_u(G_SIZE, 16) + glob_u(G_COUNT, 1) + main_item(MAIN_INPUT, 0x40)  # Array + Null State
        + glob_u(G_ID, 5)
        + loc_u(L_USAGE, 0x20)
        + glob_s(G_LOG_MIN, -10) + glob_s(G_LOG_MAX, 10)
        + glob_u(G_SIZE, 5) + glob_u(G_COUNT, 2) + main_item(MAIN_FEATURE, 0x42)  # Var + Null State
        + main_item(MAIN_END)
    )
    # Consumer Control ID 2 with value 0 (Null State!) and value 0x00e9 (Volume Up).
    yield read_case(combo, bytes([2, 0x00, 0x00]), direction=INPUT, match_id=2,
                    values=[(0, 0, (0, False, True))], arrays=[(0, 0, None)])
    yield read_case(combo, bytes([2, 0xe9, 0x00]), direction=INPUT, match_id=2,
                    values=[(0, 0, (0x00e9, True, False))], arrays=[(0, 0, 0x000c00e9)])
    # Wrong ID (5 on Input, 0 on Input, empty packet) must not match.
    yield read_case(combo, bytes([5, 0x00, 0x00]), direction=INPUT, match_id=None,
                    values=[(0, 0, None)])
    yield read_case(combo, bytes([0, 0x00, 0x00]), direction=INPUT, match_id=None)
    yield read_case(combo, b"", direction=INPUT, match_id=None)
    # Feature ID 5: 2 × 5-bit signed values (-10 and null-state -16 = 0x10) -> 10 bits + 1B ID = 3B.
    payload = bytearray(2)
    pack_bits(0, 5, -10, payload)
    pack_bits(5, 5, -16, payload)  # Null State allows -16 (fits signed 5-bit [-16, 15])!
    feat_want = bytes([5]) + bytes(payload)
    yield write_case(
        combo, feat_want, direction=FEATURE, rid=5,
        writes=[
            (1, 0, -10, True),
            (1, 1, -16, True),   # outside [-10, 10] but Null State bit 6 is set and fits 5-bit signed!
            (1, 1, -17, False),  # overflows 5-bit signed [-16, 15] -> rejected, buffer untouched!
            (1, 1, 16, False),   # overflows 5-bit signed [-16, 15] -> rejected, buffer untouched!
            (0, 0, 1, False),    # Report ID 2 field on Report ID 5 buffer -> rejected!
        ],
    )


def all_widths_and_alignments():
    # Every bit width 1..32 at every bit offset 0..7, flanked by non-zero canary fields.
    for offset in range(8):
        for width in range(1, 33):
            for signed in (False, True):
                if signed:
                    lmin = -(1 << (width - 1))
                    lmax = (1 << (width - 1)) - 1
                    test_val = lmin if width == 1 else (lmin + 1 if width < 32 else -0x12345678)
                else:
                    lmin = 0
                    lmax = (1 << min(width, 31)) - 1
                    test_val = 1 if width == 1 else (lmax & 0x5a5a5a5a)
                desc = (glob_u(G_PAGE, 1) + loc_u(L_USAGE, 1) + main_item(MAIN_COLLECTION, 1)
                        + glob_s(G_LOG_MIN, 0) + glob_s(G_LOG_MAX, (1 << max(offset, 1)) - 1))
                if offset > 0:
                    desc += glob_u(G_SIZE, offset) + glob_u(G_COUNT, 1) + main_item(MAIN_FEATURE, 2)
                desc += (glob_s(G_LOG_MIN, lmin, size=4) + glob_s(G_LOG_MAX, lmax, size=4)
                         + glob_u(G_SIZE, width) + glob_u(G_COUNT, 1) + main_item(MAIN_FEATURE, 2)
                         + glob_s(G_LOG_MIN, 0) + glob_s(G_LOG_MAX, 7)
                         + glob_u(G_SIZE, 3) + glob_u(G_COUNT, 1) + main_item(MAIN_FEATURE, 2)
                         + main_item(MAIN_END))
                total_bytes = (offset + width + 3 + 7) // 8
                want = bytearray(total_bytes)
                writes = []
                fi = 0
                if offset > 0:
                    canary_pre = (1 << offset) - 1
                    pack_bits(0, offset, canary_pre, want)
                    writes.append((fi, 0, canary_pre, True))
                    fi += 1
                pack_bits(offset, width, test_val, want)
                writes.append((fi, 0, test_val, True))
                fi += 1
                pack_bits(offset + width, 3, 5, want)
                writes.append((fi, 0, 5, True))
                # Write tests also verify round-trip read and exact neighbor preservation!
                yield write_case(desc, bytes(want), direction=FEATURE, rid=0, writes=writes)


def generated(count):
    rng = Random(1266)
    for _ in range(count):
        numbered = rng.randrange(2) == 0
        rid = rng.randrange(1, 256) if numbered else 0
        direction = rng.choice((INPUT, OUTPUT, FEATURE))
        tag = (MAIN_INPUT, MAIN_OUTPUT, MAIN_FEATURE)[direction]
        desc = bytearray(glob_u(G_PAGE, 1) + loc_u(L_USAGE, 1) + main_item(MAIN_COLLECTION, 1))
        if numbered:
            desc += glob_u(G_ID, rid)
        bit_pos = 0
        field_specs = []
        n_items = rng.randrange(1, 8)
        for _ in range(n_items):
            if rng.randrange(4) == 0:
                pad_bits = rng.randrange(1, 13)
                desc += glob_u(G_SIZE, pad_bits) + glob_u(G_COUNT, 1) + main_item(tag, 1)
                bit_pos += pad_bits
                continue
            w = rng.choice((1, 2, 3, 5, 7, 8, 10, 12, 16, 20, 24, 32))
            cnt = rng.randrange(1, 4)
            signed = rng.randrange(2) == 0 and w > 1
            if signed:
                lo = -(1 << (w - 1))
                hi = (1 << (w - 1)) - 1
            else:
                lo = 0
                hi = (1 << min(w, 31)) - 1
            desc += (glob_s(G_LOG_MIN, lo, size=4) + glob_s(G_LOG_MAX, hi, size=4)
                     + glob_u(G_SIZE, w) + glob_u(G_COUNT, cnt) + main_item(tag, 2))
            fi = len(field_specs)
            vals = [rng.randint(lo, hi) for _ in range(cnt)]
            field_specs.append((fi, bit_pos, w, vals))
            bit_pos += w * cnt
        desc += main_item(MAIN_END)
        if not field_specs:
            continue
        payload = bytearray((bit_pos + 7) // 8)
        writes = []
        val_queries = []
        for fi, base_bit, w, vals in field_specs:
            for ei, v in enumerate(vals):
                pack_bits(base_bit + ei * w, w, v, payload)
                writes.append((fi, ei, v, True))
                val_queries.append((fi, ei, (v, True, False)))
        pkt = (bytes([rid]) if numbered else b"") + bytes(payload)
        raw_desc = bytes(desc)
        yield write_case(raw_desc, pkt, direction=direction, rid=rid, writes=writes)
        yield read_case(raw_desc, pkt, direction=direction, match_id=rid, values=val_queries)


def check(program, label, rows):
    batch = list(rows)
    run = subprocess.run([program], input=b"".join(batch), timeout=30)
    if run.returncode:
        raise SystemExit(f"{label}: HID report test exited {run.returncode}")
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
        for group in (signed_fields, recorded_devices, all_widths_and_alignments):
            total += check(program, group.__name__, group())
        total += check(program, "generated", generated(args.generated))
        print(f"{program} passed {total} HID report checks")
