#!/usr/bin/env python3
"""Feed exact clock and division cases to a built host test at each selected level."""

import random
import struct
import subprocess
import sys
from fractions import Fraction

MAX = (1 << 64) - 1
NS = 1_000_000_000
SEED = 0x35C10C
ROW = struct.Struct("<27Q")
RATES = [(1, 1), (1_193_182, 1), (NS, 1), (3 * NS, 1), (25_000_000 * 197, 2),
         (MAX, 1), (MAX, MAX), (NS, MAX), (MAX - 58, 18_446_744_073)]
INVALID = (0, 0, 0)


def valid(p, q):
    return p > 0 and q > 0 and NS * q // p <= MAX


def sample(p, q, origin, tick, base=0, phase=0):
    if tick < origin:
        return 1, base, phase
    elapsed, rest = divmod((tick - origin) * NS * q + phase, p)
    if base + elapsed > MAX:
        return 2, MAX, 0
    return 3, base + elapsed, rest


def pvclock(multiplier, byte):
    shift = int.from_bytes(bytes([byte]), "little", signed=True)
    if not multiplier or abs(shift) > 63:
        return 0, 0
    ns_per_tick = Fraction(multiplier, 1 << 32) * Fraction(2) ** shift
    hz = NS / ns_per_tick
    if max(hz.numerator, hz.denominator, NS // hz) > MAX:
        return 0, 0
    return hz.numerator, hz.denominator


def expected(p, q, start, at, a, b, origin, tick, target, delay):
    # Also use the input bits to exercise quotients and both halves of
    # the remainder independently of which rates the clock can represent.
    n = (at << 64) | start
    d = (q << 64) | p if delay & 1 else p
    division = (0, 0, 0, 0)
    if d and n // d <= MAX:
        quotient, remainder = divmod(n, d)
        division = (1, quotient, remainder >> 64, remainder & MAX)

    first = sample(p, q, start, at) if valid(p, q) else INVALID
    second = INVALID
    carry = 0
    deadline = (0, 0)
    if first[0] == 3 and valid(a, b):
        _, base, phase = first
        carry = phase * a // p
        second = sample(a, b, origin, tick, base, carry)
        # Ceil directly in rational units, without a fixed-point multiplier.
        distance = max(0, (target - base) * a - carry)
        due = origin + (distance + NS * b - 1) // (NS * b)
        if due <= MAX:
            deadline = (1, due)

    addition = (1, target + delay) if target + delay <= MAX else (0, 0)
    frequency = pvclock(start & 0xffffffff, at & 0xff)
    return (*division, *first, *second, carry, *deadline, *addition, *frequency)


def cases():
    # Counter wrap, maximum finite time, a sub-nanosecond carry, and
    # thirty years of cycles at three GHz before changing the rate.
    yield 0, 1, 0, MAX, 1, 1, 0, MAX, MAX, 0
    yield 1, 0, 0, 1, 1, 1, 0, 0, 1, 0
    yield 1, MAX, 0, 1, 1, 1, 0, 0, 0, 1
    yield NS, 1, MAX, 0, NS, 1, 0, 0, 0, 0
    yield NS, 1, 0, MAX, NS, 1, 1, 2, MAX, 1
    yield NS, 1, 0, 0, NS, 1, 0, MAX, MAX, 0
    yield NS, 1, 0, 0, 2 * NS, 1, 0, MAX, 1 << 63, 0
    yield 3 * NS, 1, 9, 11, 3 * NS, 1, 100, 101, 1, 0
    yield 3 * NS, 1, 7, 7 + 30 * 365 * 86400 * 3 * NS, 1_193_182, 1, 0, MAX, MAX, 0
    yield MAX, MAX, MAX, MAX, MAX, 1, 0, MAX, 1, 1
    yield 1, 1, 0, 0, NS, MAX, 0, 1, MAX, 1

    # With five sixths of a nanosecond carried in, both corrections are needed.
    yield 6 * NS, 1, 0, 5, 6 * NS, 1, 0, MAX, (MAX + 5) // 6, 1
    # Floor fits exactly in MAX, ceil would wrap. A different origin can
    # also overflow a representable distance.
    yield NS, 1, 0, 0, 10**19 + 1, 10**10, 0, MAX, MAX - 1, 0
    yield NS, 1, 0, 0, NS, 1, 1, MAX, MAX, 0

    rng = random.Random(SEED)
    for i in range(150_000):
        p, q = rng.choice(RATES) if i % 4 == 0 else (rng.randrange(1, MAX + 1), rng.randint(1, NS))
        a, b = rng.choice(RATES) if i % 3 == 0 else (rng.randrange(1, MAX + 1), rng.randint(1, NS))
        start = rng.getrandbits(64)
        at = rng.randint(start, MAX)
        origin = rng.getrandbits(64)
        tick = rng.randint(origin, MAX)
        target = rng.getrandbits(64)
        delay = rng.getrandbits(64)
        if i % 5 == 0:
            a, b = p, q
        if i % 7 == 0:
            start, at = 0, rng.getrandbits(64)
            origin, tick = 0, rng.getrandbits(64)
        if i % 11 == 0:
            q = rng.getrandbits(64)
        if i % 13 == 0:
            tick = rng.getrandbits(64)
        if i % 17 == 0:
            at = rng.getrandbits(64)
        if i % 19 == 0:
            b = rng.getrandbits(64)
        if i % 23 == 0:
            target, delay = MAX, rng.randrange(2)
        if i % 29 == 0:
            a, b = rng.choice([(0, 1), (1, 0), (1, MAX)])
        if i % 31 == 0:
            p, q = rng.choice([(0, 1), (1, 0), (1, MAX)])
        if i % 2 and valid(p, q) and valid(a, b) and at >= start:
            # Exercise exact boundaries on both sides of a sampled instant.
            base, phase = divmod((at - start) * NS * q, p)
            point = base + (max(0, tick - origin) * NS * b + phase * a // p) // a
            target = min(MAX, max(0, point + rng.choice([-1, 0, 1])))
        yield p, q, start, at, a, b, origin, tick, target, delay


    # Keep over 100,000 nontrivial, reachable deadlines even after the
    # refusals above. Sample a fractional base and a later reachable time.
    for _ in range(30_000):
        hz = rng.randint(NS, 6 * NS)
        at = rng.getrandbits(32)
        tick = rng.randint(NS, 1 << 63)
        target = (at + tick) * NS // hz
        yield hz, 1, 0, at, hz, 1, 0, tick, target, rng.getrandbits(64)


def check(program, rows, offset):
    payload = struct.pack("<Q", len(rows)) + b"".join(rows)
    run = subprocess.run([program], input=payload, timeout=30)
    if run.returncode == 0:
        return
    if len(rows) == 1:
        fields = ROW.unpack(rows[0])
        sys.exit(f"{program} status {run.returncode} at case {offset}, seed {SEED:#x}\n"
                 f"inputs {fields[:10]}\nexpected {fields[10:]}")
    middle = len(rows) // 2
    check(program, rows[:middle], offset)
    check(program, rows[middle:], offset + middle)
    sys.exit(f"{program} failed only with the complete batch at {offset}")


if __name__ == "__main__":
    if not sys.argv[1:]:
        sys.exit("usage: clock-oracle.py HOST_PROGRAM ...")
    rows = []
    reachable = 0
    for args in cases():
        answers = expected(*args)
        if answers[11] and answers[12] > args[6]:
            reachable += 1
        rows.append(ROW.pack(*args, *answers))
    if reachable < 100_000:
        sys.exit(f"only {reachable} reachable deadlines after the origin")
    for program in sys.argv[1:]:
        for offset in range(0, len(rows), 4096):
            check(program, rows[offset:offset + 4096], offset)
        print(f"{program}: {len(rows)} cases agree with Python integers, "
              f"{reachable} future deadlines, seed {SEED:#x}")
