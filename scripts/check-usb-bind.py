#!/usr/bin/env python3
"""Check USB power budgets, interface associations, feedback pairs and string references."""

import argparse
from pathlib import Path
from random import Random
from runpy import run_path
from struct import pack
import subprocess

pipes = run_path(str(Path(__file__).with_name("check-usb-pipes.py")))
descriptor = pipes["descriptor"]
endpoint = pipes["endpoint"]
companion = pipes["companion"]
LOW, FULL, HIGH, SUPER, PLUS10, PLUS20 = range(6)
EP0 = pipes["EP0"]


def device(*, speed=HIGH, manufacturer=1, product=2, serial=3):
    raw = bytearray(pipes["builders"]["DEVICE"])
    raw[7] = EP0[speed]
    raw[14] = manufacturer
    raw[15] = product
    raw[16] = serial
    return bytes(raw)


def iface_desc(number, alt, count, *, iclass=3, subclass=1, protocol=2, name=0, extra=b""):
    return descriptor(4, bytes([number, alt, count, iclass, subclass, protocol, name]) + extra)


def iad(first, count, fclass=0x0e, subclass=3, protocol=0, name=0, extra=b""):
    return descriptor(11, bytes([first, count, fclass, subclass, protocol, name]) + extra)


def config_desc(count, body, *, value=1, name=0, attributes=0x80, power=50, extra=b""):
    total = 9 + len(extra) + len(body)
    return descriptor(2, pack("<HBBBBB", total, count, value, name, attributes, power) + extra) + body


def bind_reject(speed, cfg, *, budget=500, dev=None):
    if dev is None:
        dev = device(speed=speed)
    return pack("<BBIBH", 0, speed, budget, 0, len(cfg)) + dev + cfg


def bind_ok(speed, cfg, *, budget=500, dev=None, power_ma=None, self_powered=False,
            remote_wakeup=False, iads=0, iad_queries=(), fb_queries=(), strings=()):
    if dev is None:
        dev = device(speed=speed)
    control = 512 if speed >= SUPER else dev[7]
    if power_ma is None:
        power_ma = cfg[8] * (8 if speed >= SUPER else 2)
    flags = (1 if self_powered else 0) | (2 if remote_wakeup else 0)
    iq = b"".join(
        pack("<BBBBBBBB", num, 0, 0, 0, 0, 0, 0, 0) if want is None
        else pack("<BBBBBBBB", num, 1, *want)
        for num, want in iad_queries
    )
    fq = b"".join(
        pack("<BBBBBBH", num, alt, idx, 0, 0, 0, 0) if want is None
        else pack("<BBBBBBH", num, alt, idx, want[0], want[1], want[2], want[3])
        for num, alt, idx, want in fb_queries
    )
    return (pack("<BBIBH", 0, speed, budget, 1, len(cfg))
            + dev
            + pack("<HIBBBBB", control, power_ma, flags, iads,
                   len(iad_queries), len(fb_queries), len(strings))
            + iq + fq + bytes(strings) + cfg)


def lang_case(data, preferred, want):
    if want is None:
        return pack("<BHBHH", 1, preferred, 0, 0, len(data)) + data
    return pack("<BHBHH", 1, preferred, 1, want, len(data)) + data


def superspeed_power():
    empty = iface_desc(0, 0, 0)
    for speed in (SUPER, PLUS10, PLUS20):
        # 50 * 8 = 400 mA > 150 mA; with a 2 mA bug it looks like 100 mA.
        yield bind_reject(speed, config_desc(1, empty, power=50), budget=150)
        # 113 * 8 = 904 mA > 900 mA; 112 * 8 = 896 mA fits.
        yield bind_reject(speed, config_desc(1, empty, power=113), budget=900)
        yield bind_ok(speed, config_desc(1, empty, power=112), budget=900,
                      power_ma=896, strings=(1, 2, 3))


def attributes_and_power():
    empty = iface_desc(0, 0, 0)
    # Every bmAttributes byte value at USB 2.0 and Enhanced SuperSpeed.
    valid_attrs = {0x80, 0xa0, 0xc0, 0xe0}
    for speed, budget in ((LOW, 100), (FULL, 500), (HIGH, 500), (SUPER, 900), (PLUS20, 900)):
        for attr in range(256):
            cfg = config_desc(1, empty, attributes=attr, power=0)
            if attr in valid_attrs:
                yield bind_ok(speed, cfg, budget=budget, power_ma=0,
                              self_powered=bool(attr & 0x40),
                              remote_wakeup=bool(attr & 0x20), strings=(1, 2, 3))
            else:
                yield bind_reject(speed, cfg, budget=budget)

    # Every bMaxPower value (0..255) at 2 mA and 8 mA scales, checking exact boundaries.
    for speed, unit in ((LOW, 2), (FULL, 2), (HIGH, 2), (SUPER, 8), (PLUS10, 8), (PLUS20, 8)):
        for raw_power in range(256):
            ma = raw_power * unit
            cfg = config_desc(1, empty, attributes=0xc0 if raw_power == 0 else 0x80, power=raw_power)
            yield bind_ok(speed, cfg, budget=ma, power_ma=ma,
                          self_powered=(raw_power == 0), strings=(1, 2, 3))
            if ma > 0:
                yield bind_reject(speed, cfg, budget=ma - 1)
    # Standard port limits: 100 mA and 500 mA for USB 2.0; 150 mA and 900 mA for USB 3.2.
    yield bind_ok(HIGH, config_desc(1, empty, power=50), budget=100, power_ma=100, strings=(1, 2, 3))
    yield bind_reject(HIGH, config_desc(1, empty, power=51), budget=100)
    yield bind_ok(HIGH, config_desc(1, empty, power=250), budget=500, power_ma=500, strings=(1, 2, 3))
    yield bind_reject(HIGH, config_desc(1, empty, power=251), budget=500)
    yield bind_ok(SUPER, config_desc(1, empty, power=18), budget=150, power_ma=144, strings=(1, 2, 3))
    yield bind_reject(SUPER, config_desc(1, empty, power=19), budget=150)
    # Self-powered configuration still obeys budget_ma for bus current draw.
    yield bind_ok(HIGH, config_desc(1, empty, attributes=0xc0, power=0), budget=0,
                  power_ma=0, self_powered=True, strings=(1, 2, 3))
    yield bind_reject(HIGH, config_desc(1, empty, attributes=0xc0, power=1), budget=0)


def associations():
    # Composite: standalone IF 0, IAD(1, 2) with alternates, extended IAD(3, 1), standalone IF 4.
    body = (
        iface_desc(0, 0, 0, name=10)
        + iad(1, 2, 0x0e, 3, 0, 11)
        + iface_desc(1, 0, 0, name=12)
        + iface_desc(2, 0, 0, name=13)
        + iface_desc(2, 1, 1, name=14) + endpoint(2, 512, 0, 0x81)
        + iad(3, 1, 0x02, 2, 1, 15, extra=b"\x00\x00")
        + iface_desc(3, 0, 0, name=16)
        + iface_desc(4, 0, 0, name=17)
    )
    cfg = config_desc(5, body, name=9)
    yield bind_ok(
        HIGH, cfg, iads=2,
        iad_queries=[
            (0, None),
            (1, (1, 2, 0x0e, 3, 0, 11)),
            (2, (1, 2, 0x0e, 3, 0, 11)),
            (3, (3, 1, 0x02, 2, 1, 15)),
            (4, None),
            (5, None),
        ],
        strings=(1, 2, 3, 9, 11, 15, 10, 12, 13, 14, 16, 17),
    )

    # Multiple sequential IADs with interleaved alternates inside one IAD group.
    body2 = (
        iad(0, 2, 0x01, 0, 0x20, 4)
        + iface_desc(0, 0, 0) + iface_desc(1, 0, 0) + iface_desc(0, 1, 0) + iface_desc(1, 1, 0)
        + iad(2, 2, 0x0e, 3, 0, 5)
        + iface_desc(2, 0, 0) + iface_desc(3, 0, 0)
    )
    yield bind_ok(
        HIGH, config_desc(4, body2), iads=2,
        iad_queries=[(0, (0, 2, 0x01, 0, 0x20, 4)), (1, (0, 2, 0x01, 0, 0x20, 4)),
                     (2, (2, 2, 0x0e, 3, 0, 5)), (3, (2, 2, 0x0e, 3, 0, 5))],
        strings=(1, 2, 3, 4, 5),
    )

    # Maximum interface number (254) covered by an IAD.
    many = b"".join(iface_desc(i, 0, 0) for i in range(253))
    tail = iad(253, 2, 0xff, 1, 2, 200) + iface_desc(253, 0, 0) + iface_desc(254, 0, 0)
    yield bind_ok(HIGH, config_desc(255, many + tail), iads=1,
                  iad_queries=[(252, None), (253, (253, 2, 0xff, 1, 2, 200)),
                               (254, (253, 2, 0xff, 1, 2, 200))],
                  strings=(1, 2, 3, 200))

    # Maximum 255 IADs (one per interface) succeeds; a 256th overlapping IAD must return NIL, not trap.
    all_iads = b"".join(iad(i, 1, 0xff, 0, 0, 0) + iface_desc(i, 0, 0) for i in range(255))
    yield bind_ok(HIGH, config_desc(255, all_iads), iads=255,
                  iad_queries=[(0, (0, 1, 0xff, 0, 0, 0)), (254, (254, 1, 0xff, 0, 0, 0))],
                  strings=(1, 2, 3))
    yield bind_reject(HIGH, config_desc(255, all_iads + iad(0, 1, 0xff)))

    # Reject short IADs (lengths 2..7).
    for length in range(2, 8):
        short_iad = bytes([length, 11]) + bytes(length - 2)
        yield bind_reject(HIGH, config_desc(1, short_iad + iface_desc(0, 0, 0)))

    # Reject invalid IAD fields, bounds, wraparound, overlaps and placement.
    bad_bodies = [
        (1, iad(0, 0, 0x0e) + iface_desc(0, 0, 0)),                                  # zero count
        (1, iad(0, 1, 0x00) + iface_desc(0, 0, 0)),                                  # zero class
        (2, iad(1, 2, 0x0e) + iface_desc(0, 0, 0) + iface_desc(1, 0, 0)),            # exceeds count
        (2, iad(250, 10, 0x0e) + iface_desc(0, 0, 0) + iface_desc(1, 0, 0)),         # uint8 wrap
        (3, iad(0, 2, 0x0e) + iface_desc(0, 0, 0) + iface_desc(1, 0, 0)              # overlapping
            + iad(1, 2, 0x0e) + iface_desc(2, 0, 0)),
        (2, iface_desc(0, 0, 0) + iad(0, 2, 0x0e) + iface_desc(1, 0, 0)),            # after IF 0
        (2, iface_desc(0, 0, 1) + iad(1, 1, 0x0e) + endpoint(2, 512, 0, 0x81)        # mid-endpoints
            + iface_desc(1, 0, 0)),
        (2, iad(0, 1, 0x0e) + iad(1, 1, 0x0e) + iface_desc(0, 0, 0)                  # consecutive IADs
            + iface_desc(1, 0, 0)),
        (2, iface_desc(0, 0, 0) + iface_desc(1, 0, 0) + iad(0, 1, 0x0e)),            # trailing IAD
        (3, iad(0, 2, 0x0e) + iface_desc(0, 0, 0) + iface_desc(2, 0, 0)              # interrupted IAD
            + iface_desc(1, 0, 0)),
        (2, iad(0, 1, 0x0e) + iface_desc(0, 0, 0) + iface_desc(1, 0, 0)              # split alt
            + iface_desc(0, 1, 0)),
        (2, iad(1, 1, 0x0e) + iface_desc(0, 0, 0) + iface_desc(1, 0, 0)),            # wrong next IF
    ]
    for count, bad in bad_bodies:
        yield bind_reject(HIGH, config_desc(count, bad))


def endpoint_attributes():
    # Every bmAttributes byte for non-isochronous endpoints at High and SuperSpeed.
    for speed in (HIGH, SUPER):
        comp = companion() if speed >= SUPER else b""
        for attr in range(256):
            kind = attr & 3
            if kind == 1:
                continue
            if kind == 0:
                pkt = 512 if speed >= SUPER else 64
                ep = endpoint(attr, pkt, 0, 1) + comp
                ok = (attr == 0)
            elif kind == 2:
                pkt = 1024 if speed >= SUPER else 512
                ep = endpoint(attr, pkt, 0, 0x81) + comp
                ok = (attr == 2)
            else:
                pkt = 8
                ep = endpoint(attr, pkt, 8, 0x81) + (companion(size=8) if speed >= SUPER else b"")
                ok = (attr == 3) or (speed >= SUPER and attr == 0x13)
            cfg = config_desc(1, iface_desc(0, 0, 1) + ep)
            if ok:
                yield bind_ok(speed, cfg, fb_queries=[(0, 0, 0, None)], strings=(1, 2, 3))
            else:
                yield bind_reject(speed, cfg)
    # High bits (7..6) on isochronous endpoints must be rejected too.
    for attr in (0x41, 0x81, 0xc1, 0x45, 0x85, 0x51, 0x91, 0x65, 0xa5):
        body = iface_desc(0, 0, 0) + iface_desc(0, 1, 1) + endpoint(attr, 64, 1, 1)
        yield bind_reject(HIGH, config_desc(1, body))


def feedback():
    def iso(attr, pkt, addr, speed=HIGH, interval=1):
        base = endpoint(attr, pkt, interval, addr)
        if speed >= SUPER:
            return base + companion(size=pkt)
        return base

    # 1. Explicit IN feedback for Async OUT data (FS, HS, Super, Plus10, Plus20).
    for speed, fb_pkt in ((FULL, 3), (FULL, 4), (HIGH, 4), (SUPER, 4), (PLUS10, 4), (PLUS20, 4)):
        body = (iface_desc(0, 0, 0)
                + iface_desc(0, 1, 2)
                + iso(0x05, 64, 0x01, speed)
                + iso(0x11, fb_pkt, 0x81, speed))
        yield bind_ok(
            speed, config_desc(1, body),
            fb_queries=[(0, 1, 0, (1, 0, 0x81, 1)), (0, 1, 1, None)],
            strings=(1, 2, 3),
        )

    # 2. Explicit OUT feedback for Adaptive IN data.
    for speed, fb_pkt in ((FULL, 3), (HIGH, 4), (SUPER, 4)):
        body = (iface_desc(0, 0, 0)
                + iface_desc(0, 1, 2)
                + iso(0x09, 64, 0x82, speed)
                + iso(0x11, fb_pkt, 0x02, speed))
        yield bind_ok(
            speed, config_desc(1, body),
            fb_queries=[(0, 1, 0, (1, 0, 0x02, 1)), (0, 1, 1, None)],
            strings=(1, 2, 3),
        )

    # 3. Ascending endpoint numbers sharing explicit feedback (USB 2.0 §9.6.6).
    body = (iface_desc(0, 0, 0)
            + iface_desc(0, 1, 7)
            + iso(0x05, 64, 0x01)   # idx 0 -> fb 0x81 (idx 3)
            + iso(0x05, 64, 0x02)   # idx 1 -> fb 0x81 (idx 3)
            + iso(0x0d, 64, 0x03)   # idx 2 (Synchronous OUT) -> NIL
            + iso(0x11, 4, 0x81)    # idx 3 (Explicit fb) -> NIL
            + iso(0x05, 64, 0x04)   # idx 4 -> fb 0x84 (idx 6)
            + iso(0x05, 64, 0x05)   # idx 5 -> fb 0x84 (idx 6)
            + iso(0x11, 4, 0x84))   # idx 6 (Explicit fb) -> NIL
    yield bind_ok(
        HIGH, config_desc(1, body),
        fb_queries=[
            (0, 1, 0, (1, 0, 0x81, 3)),
            (0, 1, 1, (1, 0, 0x81, 3)),
            (0, 1, 2, None),
            (0, 1, 3, None),
            (0, 1, 4, (1, 0, 0x84, 6)),
            (0, 1, 5, (1, 0, 0x84, 6)),
            (0, 1, 6, None),
        ],
        strings=(1, 2, 3),
    )

    # 4. Zero-bandwidth alt 0 with paired zero-packet explicit feedback is valid.
    alt0_zero = iface_desc(0, 0, 2) + iso(0x05, 0, 0x01) + iso(0x11, 0, 0x81)
    yield bind_ok(HIGH, config_desc(1, alt0_zero),
                  fb_queries=[(0, 0, 0, (1, 0, 0x81, 1))], strings=(1, 2, 3))

    # 5. Active data with zero-byte or undersized explicit feedback must be rejected.
    for speed, bad_pkt in ((FULL, 0), (FULL, 1), (FULL, 2), (HIGH, 0), (HIGH, 1),
                           (HIGH, 2), (HIGH, 3), (SUPER, 0), (SUPER, 3)):
        body = (iface_desc(0, 0, 0)
                + iface_desc(0, 1, 2)
                + iso(0x05, 64, 0x01, speed)
                + iso(0x11, bad_pkt, 0x81, speed))
        yield bind_reject(speed, config_desc(1, body))

    # 6. Explicit feedback rejections: orphan, wrong ep num, wrong sync, non-iso, wrong alt/iface.
    for bad in (
        # Orphan explicit feedback
        iface_desc(0, 0, 0) + iface_desc(0, 1, 1) + iso(0x11, 4, 0x81),
        # Wrong endpoint number (data at 2, fb at 1)
        iface_desc(0, 0, 0) + iface_desc(0, 1, 2) + iso(0x05, 64, 0x02) + iso(0x11, 4, 0x81),
        # Incompatible sync types for OUT data + IN explicit feedback
        iface_desc(0, 0, 0) + iface_desc(0, 1, 2) + iso(0x01, 64, 0x01) + iso(0x11, 4, 0x81),
        iface_desc(0, 0, 0) + iface_desc(0, 1, 2) + iso(0x09, 64, 0x01) + iso(0x11, 4, 0x81),
        iface_desc(0, 0, 0) + iface_desc(0, 1, 2) + iso(0x0d, 64, 0x01) + iso(0x11, 4, 0x81),
        # Incompatible sync types for IN data + OUT explicit feedback
        iface_desc(0, 0, 0) + iface_desc(0, 1, 2) + iso(0x01, 64, 0x81) + iso(0x11, 4, 0x01),
        iface_desc(0, 0, 0) + iface_desc(0, 1, 2) + iso(0x05, 64, 0x81) + iso(0x11, 4, 0x01),
        iface_desc(0, 0, 0) + iface_desc(0, 1, 2) + iso(0x0d, 64, 0x81) + iso(0x11, 4, 0x01),
        # Opposite endpoint is Bulk, not Isochronous Data
        iface_desc(0, 0, 0) + iface_desc(0, 1, 2) + endpoint(2, 512, 0, 0x01) + iso(0x11, 4, 0x81),
        # Opposite endpoint is Implicit Feedback Data (not Data usage 0)
        iface_desc(0, 0, 0) + iface_desc(0, 1, 2) + iso(0x25, 64, 0x01) + iso(0x11, 4, 0x81),
        # Explicit feedback in a different alternate setting of the same interface
        iface_desc(0, 0, 0) + iface_desc(0, 1, 1) + iso(0x05, 64, 0x01)
        + iface_desc(0, 2, 1) + iso(0x11, 4, 0x81),
    ):
        yield bind_reject(HIGH, config_desc(1, bad))
    # Explicit feedback in a different interface must be rejected.
    cross_exp = (iface_desc(0, 0, 0) + iface_desc(0, 1, 1) + iso(0x05, 64, 0x01)
                 + iface_desc(1, 0, 0) + iface_desc(1, 1, 1) + iso(0x11, 4, 0x81))
    yield bind_reject(HIGH, config_desc(2, cross_exp))

    # 7. Implicit feedback in the same setting (ImplicitLocal), including shared ascending number.
    local_imp = (iface_desc(0, 0, 0)
                 + iface_desc(0, 1, 3)
                 + iso(0x05, 64, 0x01)
                 + iso(0x05, 64, 0x02)
                 + iso(0x25, 64, 0x81))
    yield bind_ok(
        HIGH, config_desc(1, local_imp),
        fb_queries=[(0, 1, 0, (2, 0, 0x81, 2)), (0, 1, 1, (2, 0, 0x81, 2)), (0, 1, 2, None)],
        strings=(1, 2, 3),
    )

    # 8. Cross-interface implicit feedback inside an IAD (typical UAC2 full-duplex audio).
    uac2 = (
        iad(0, 3, 0x01, 0, 0x20, 8)
        + iface_desc(0, 0, 0, iclass=1, subclass=1)
        + iface_desc(1, 0, 0, iclass=1, subclass=2)
        + iface_desc(1, 1, 1, iclass=1, subclass=2) + iso(0x05, 192, 0x01)
        + iface_desc(1, 2, 2, iclass=1, subclass=2) + iso(0x05, 256, 0x01) + iso(0x05, 256, 0x02)
        + iface_desc(2, 0, 0, iclass=1, subclass=2)
        + iface_desc(2, 1, 1, iclass=1, subclass=2) + iso(0x25, 192, 0x81)
        + iface_desc(2, 2, 1, iclass=1, subclass=2) + iso(0x25, 256, 0x81)
    )
    yield bind_ok(
        HIGH, config_desc(3, uac2), iads=1,
        iad_queries=[(0, (0, 3, 0x01, 0, 0x20, 8)), (1, (0, 3, 0x01, 0, 0x20, 8)),
                     (2, (0, 3, 0x01, 0, 0x20, 8))],
        fb_queries=[
            (1, 1, 0, (3, 2, 0x81, 0)),
            (1, 2, 0, (3, 2, 0x81, 0)),
            (1, 2, 1, (3, 2, 0x81, 0)),
            (2, 1, 0, None),
        ],
        strings=(1, 2, 3, 8),
    )

    # 9. Cross-interface implicit feedback between two ungrouped interfaces is allowed;
    #    a separate alt without EP 1 OUT must NOT falsely bind EP 2 OUT to peer EP 1 IN.
    ungrouped = (
        iface_desc(0, 0, 0)
        + iface_desc(0, 1, 1) + iso(0x05, 64, 0x01)
        + iface_desc(0, 2, 1) + iso(0x05, 64, 0x02)
        + iface_desc(1, 0, 0)
        + iface_desc(1, 1, 1) + iso(0x25, 64, 0x81)
    )
    yield bind_ok(
        HIGH, config_desc(2, ungrouped),
        fb_queries=[(0, 1, 0, (3, 1, 0x81, 0)), (0, 2, 0, None), (1, 1, 0, None)],
        strings=(1, 2, 3),
    )

    # 10. Data endpoint with Async OUT and NO feedback endpoint is valid (returns NIL).
    no_fb = iface_desc(0, 0, 0) + iface_desc(0, 1, 1) + iso(0x05, 64, 0x01)
    yield bind_ok(HIGH, config_desc(1, no_fb), fb_queries=[(0, 1, 0, None)], strings=(1, 2, 3))

    # 11. Implicit feedback rejections: orphan, same-interface wrong-alt, cross-IAD, mixed IAD/ungrouped.
    yield bind_reject(HIGH, config_desc(1, iface_desc(0, 0, 0) + iface_desc(0, 1, 1) + iso(0x25, 64, 0x81)))
    same_if_split = (iface_desc(0, 0, 0) + iface_desc(0, 1, 1) + iso(0x05, 64, 0x01)
                     + iface_desc(0, 2, 1) + iso(0x25, 64, 0x81))
    yield bind_reject(HIGH, config_desc(1, same_if_split))
    cross_iad = (iad(0, 1, 0x01) + iface_desc(0, 0, 0) + iface_desc(0, 1, 1) + iso(0x05, 64, 0x01)
                 + iad(1, 1, 0x01) + iface_desc(1, 0, 0) + iface_desc(1, 1, 1) + iso(0x25, 64, 0x81))
    yield bind_reject(HIGH, config_desc(2, cross_iad))
    mixed_iad = (iad(0, 1, 0x01) + iface_desc(0, 0, 0) + iface_desc(0, 1, 1) + iso(0x05, 64, 0x01)
                 + iface_desc(1, 0, 0) + iface_desc(1, 1, 1) + iso(0x25, 64, 0x81))
    yield bind_reject(HIGH, config_desc(2, mixed_iad))


def strings_and_languages():
    # Zero string references everywhere.
    dev0 = device(manufacturer=0, product=0, serial=0)
    yield bind_ok(HIGH, config_desc(1, iface_desc(0, 0, 0, name=0), name=0), dev=dev0, strings=())

    # Deduplication across device, configuration, IADs, and multiple alternate settings.
    dev_dup = device(manufacturer=5, product=5, serial=2)
    body = (iad(0, 2, 0x0e, 3, 0, 2)
            + iface_desc(0, 0, 0, name=7) + iface_desc(0, 1, 0, name=5)
            + iface_desc(1, 0, 0, name=9) + iface_desc(1, 1, 0, name=7))
    yield bind_ok(HIGH, config_desc(2, body, name=5), dev=dev_dup, iads=1,
                  strings=(5, 2, 7, 9))

    # All 255 nonzero string indices in one configuration.
    dev_all = device(manufacturer=1, product=2, serial=3)
    ifaces = b"".join(iface_desc(i, 0, 0, name=i + 5) for i in range(251))
    yield bind_ok(HIGH, config_desc(251, ifaces, name=4), dev=dev_all,
                  strings=tuple(range(1, 256)))

    # Language selection from descriptor zero.
    def lang_desc(*ids):
        return descriptor(3, pack("<" + "H" * len(ids), *ids))

    yield lang_case(lang_desc(), 0x0409, None)
    yield lang_case(b"", 0x0409, None)
    yield lang_case(b"\x03\x03\x09", 0x0409, None)
    yield lang_case(b"\x04\x01\x09\x04", 0x0409, None)
    yield lang_case(b"\x04\x03\x09", 0x0409, None)
    yield lang_case(lang_desc(0x0409), 0x0409, 0x0409)
    yield lang_case(lang_desc(0x0409), 0x0411, 0x0409)
    yield lang_case(lang_desc(0x0411, 0x0409, 0x0407), 0x0409, 0x0409)
    yield lang_case(lang_desc(0x0411, 0x0409, 0x0407), 0x0407, 0x0407)
    yield lang_case(lang_desc(0x0411, 0x0409, 0x0407), 0x0411, 0x0411)
    yield lang_case(lang_desc(0x0411, 0x0409, 0x0407), 0x040c, 0x0411)
    yield lang_case(lang_desc(0x0411, 0x0409, 0x0407), 0x0000, 0x0411)
    # Longest legal descriptor 0 (126 language IDs).
    all_langs = tuple(range(1, 127))
    yield lang_case(lang_desc(*all_langs), 126, 126)
    yield lang_case(lang_desc(*all_langs), 200, 1)


def generated(count):
    rng = Random(1264)
    for _ in range(count):
        speed = rng.choice((FULL, HIGH, SUPER, PLUS10, PLUS20))
        unit = 8 if speed >= SUPER else 2
        raw_power = rng.randrange(0, 113 if speed >= SUPER else 251)
        power_ma = raw_power * unit
        attr = rng.choice((0x80, 0xa0, 0xc0, 0xe0))
        dev = device(speed=speed, manufacturer=rng.randrange(20),
                     product=rng.randrange(20), serial=rng.randrange(20))
        cfg_name = rng.randrange(20)
        n_if = rng.randrange(1, 7)

        # Partition 0..n_if into optional contiguous IADs and standalone interfaces.
        iads_meta = []
        body = bytearray()
        iad_map = {}
        iface_names = []
        fb_queries = []
        pos = 0
        ep_next = 1
        while pos < n_if:
            use_iad = rng.randrange(2) == 0
            span = rng.randrange(1, min(3, n_if - pos) + 1) if use_iad else 1
            if use_iad:
                fc = rng.randrange(1, 256)
                fsc = rng.randrange(256)
                fp = rng.randrange(256)
                fn = rng.randrange(20)
                body += iad(pos, span, fc, fsc, fp, fn)
                entry = (pos, span, fc, fsc, fp, fn)
                iads_meta.append(entry)
                for k in range(pos, pos + span):
                    iad_map[k] = entry
            for k in range(pos, pos + span):
                n0 = rng.randrange(20)
                iface_names.append(n0)
                body += iface_desc(k, 0, 0, name=n0)
                if ep_next <= 14 and rng.randrange(2) == 0:
                    n1 = rng.randrange(20)
                    iface_names.append(n1)
                    ep_num = ep_next
                    ep_next += 1
                    comp = companion(size=64) if speed >= SUPER else b""
                    fb_pkt = 4 if speed >= HIGH else 3
                    fb_comp = companion(size=fb_pkt) if speed >= SUPER else b""
                    mode = rng.randrange(3)
                    if mode == 0:
                        # Explicit IN feedback for Async OUT data.
                        body += (iface_desc(k, 1, 2, name=n1)
                                 + endpoint(0x05, 64, 1, ep_num) + comp
                                 + endpoint(0x11, fb_pkt, 1, 0x80 | ep_num) + fb_comp)
                        fb_queries.append((k, 1, 0, (1, k, 0x80 | ep_num, 1)))
                        fb_queries.append((k, 1, 1, None))
                    elif mode == 1:
                        # Implicit local IN feedback for Async OUT data.
                        body += (iface_desc(k, 1, 2, name=n1)
                                 + endpoint(0x05, 64, 1, ep_num) + comp
                                 + endpoint(0x25, 64, 1, 0x80 | ep_num) + comp)
                        fb_queries.append((k, 1, 0, (2, k, 0x80 | ep_num, 1)))
                    else:
                        # Plain bulk endpoint.
                        pkt = 1024 if speed >= SUPER else (512 if speed == HIGH else 64)
                        bcomp = companion() if speed >= SUPER else b""
                        body += (iface_desc(k, 1, 1, name=n1)
                                 + endpoint(2, pkt, 0, 0x80 | ep_num) + bcomp)
                        fb_queries.append((k, 1, 0, None))
            pos += span

        expected_strings = []
        for idx in [dev[14], dev[15], dev[16], cfg_name, *(e[5] for e in iads_meta), *iface_names]:
            if idx and idx not in expected_strings:
                expected_strings.append(idx)
        cfg = config_desc(n_if, bytes(body), name=cfg_name, attributes=attr, power=raw_power)
        iad_queries = [(k, iad_map.get(k)) for k in range(n_if)]
        yield bind_ok(
            speed, cfg, budget=power_ma, dev=dev, power_ma=power_ma,
            self_powered=bool(attr & 0x40), remote_wakeup=bool(attr & 0x20),
            iads=len(iads_meta), iad_queries=iad_queries, fb_queries=fb_queries,
            strings=expected_strings,
        )
        if power_ma > 0:
            yield bind_reject(speed, cfg, budget=power_ma - 1, dev=dev)


def check(program, label, rows):
    batch = list(rows)
    run = subprocess.run([program], input=b"".join(batch), timeout=30)
    if run.returncode:
        raise SystemExit(f"{label}: USB bind test exited {run.returncode}")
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
        for group in (superspeed_power, attributes_and_power, associations,
                      endpoint_attributes, feedback, strings_and_languages):
            total += check(program, group.__name__, group())
        total += check(program, "generated", generated(args.generated))
        print(f"{program} passed {total} USB bind checks")
