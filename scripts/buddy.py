"""Check the guest allocator against one bit per frame and no free lists."""

import struct
from functools import lru_cache

HIGH = 1 << 20  # frame number
GROUP = 1024
ALL = (1 << GROUP) - 1
# Set one bit at every aligned start of a block of this order.
STARTS = [ALL // ((1 << (1 << order)) - 1) for order in range(11)]


@lru_cache(maxsize=4096)
def largest(bits):
    """Intersect adjacent runs, doubling the length tested on each pass."""
    for order, starts in enumerate(STARTS):
        if not bits & starts:
            return order - 1
        bits &= bits >> (1 << order)
    return 10


class BlockModel:
    def __init__(self):
        self.free = {}
        self.links = {}
        self.capacity = [[0] * 11 for _ in range(2)]

    def set_free(self, base, bits):
        counts = self.capacity[base >= HIGH]
        before = largest(self.free.get(base, 0))
        after = largest(bits)
        if before >= 0:
            counts[before] -= 1
        if after >= 0:
            counts[after] += 1
        self.free[base] = bits

    def chunk(self, first, expected, actual, record):
        """Lay out the largest aligned blocks from the boot map after the drain."""
        kinds = expected[4::record.size]
        for offset in range(0, len(kinds), GROUP):
            group = kinds[offset:offset + GROUP]
            if 2 not in group:
                continue
            bits = ALL if group.count(2) == GROUP else sum(
                1 << i for i, kind in enumerate(group) if kind == 2)
            self.set_free(first + offset, bits)
            while bits:
                at = (bits & -bits).bit_length() - 1
                order = 10
                while order:
                    width = 1 << order
                    mask = ((1 << width) - 1) << at
                    if at % width == 0 and bits & mask == mask:
                        break
                    order -= 1
                width = 1 << order
                bits ^= ((1 << width) - 1) << at
                index = offset + at
                pos = index * record.size
                previous, following = struct.unpack_from("<II", actual, pos + 24)
                self.links[first + index] = order, previous, following
                head = record.pack(0, 2, order, 0, 0, 0, previous, following)
                tail = record.pack(0, 6, 0, 0, 0, 0, 0, 0)
                expected[pos:pos + width * record.size] = head + tail * (width - 1)

    def check(self, image, read, trace):
        def data(name, size):
            return read(image.names[name] - image.names["KBASE"], size)

        for slot, head in enumerate(struct.unpack("<22I", data("free_heads", 88))):
            previous = 0
            while head:
                entry = self.links.pop(head, None)
                if (entry is None or entry[:2] != (slot % 11, previous)
                        or (head >= HIGH) != (slot >= 11)):
                    raise ValueError(f"broken free list {slot} at frame {head:#x}")
                previous, head = head, entry[2]
        if self.links:
            raise ValueError(f"{len(self.links)} free heads missing from the lists")

        if not trace:
            return  # The table editor leaves no private allocations.
        count, = struct.unpack("<Q", data("event_count", 8))
        if not 100000 <= count <= 100512:
            raise ValueError(f"wrong operation count {count}")
        events = struct.iter_unpack("<II", data("events", count * 8))
        self.replay(events)

    def replay(self, events):
        initial = self.free.copy()
        held = {}
        state = 74965
        high = exhausted = fallback = False
        for step, (frame, tag) in enumerate(events):
            if step < 100000:
                state = (6364136223846793005 * state + 1) & ((1 << 64) - 1)
                index = state >> 55
            else:
                index = tag >> 6
                if index not in held:
                    raise ValueError(f"unexpected operation during drain at {step}")
            giving = index in held
            if giving:
                wanted, order = held.pop(index)
                if frame != wanted or tag != index * 64 + 32 + order:
                    raise ValueError(f"wrong return at step {step}")
            else:
                order = (state >> 24) % 11
                low = bool(state & (1 << 20))
                if tag != index * 64 + 16 * low + order:
                    raise ValueError(f"wrong request at step {step}")
                use_high = not low and any(self.capacity[1][order:])
                if not use_high and not any(self.capacity[0][order:]):
                    if frame:
                        raise ValueError(f"over-allocation at step {step}")
                    exhausted = True
                    continue
                if not frame or (frame >= HIGH) != use_high:
                    raise ValueError(f"wrong zone or missed allocation at step {step}, order {order}")
                high |= use_high
                fallback |= not low and not use_high
                held[index] = frame, order
            base = frame & -GROUP
            width = 1 << order
            mask = ((1 << width) - 1) << (frame - base)
            bits = self.free.get(base, 0)
            if frame % width or bits & mask != (0 if giving else mask):
                raise ValueError(f"invalid block at step {step}, frame {frame:#x}, order {order}")
            self.set_free(base, bits ^ mask)
        if held or self.free != initial:
            raise ValueError("drain did not restore the initial free frames")
        if max(initial) >= HIGH:
            if not high or not fallback:
                raise ValueError("missing high allocation or fallback")
        elif not exhausted:
            raise ValueError("no failed allocation on the small machine")
