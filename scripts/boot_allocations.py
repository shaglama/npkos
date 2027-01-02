"""Predict the first physical grants from the source map of a small Q35 guest."""

from struct import unpack_from

from frames import ADDRESS, AREAS, CHUNK, LARGE, NX, PAGE, RECORD, RECORDS

# KernelState after the 73 reservations, 2,194 boundaries and regions.
RUN_OFFSET = 73 * 16 + 2194 * (16 + 24)
GRANT_OFFSET = RUN_OFFSET + 512 * 16 + 16
TABLE_OFFSET = GRANT_OFFSET + 2048 * 24


def allocate(gaps, size):
    # Prefer the longest eligible gap, then its lowest aligned address.
    choices = []
    for lo, hi in gaps:
        page = (lo + size - 1) & -size
        if page + size <= hi:
            choices.append((lo - hi, page, lo, hi))
    if not choices:
        raise SystemExit("no free extent for an early allocation")
    _, page, lo, hi = min(choices)
    gaps.remove((lo, hi))
    if lo < page:
        gaps.append((lo, page))
    if page + size < hi:
        gaps.append((page + size, hi))
    return page


def verify(ram, taken, runs):
    # At most one populated 256 MiB chunk in these guests. All free RAM
    # is visible both before and after the switch to the permanent root.
    gaps = [(p, p + n) for p, n in runs]
    if not gaps or any(not PAGE <= p < end <= min(len(ram), CHUNK) for p, end in gaps):
        raise SystemExit("unexpected extent for the Q35 allocation comparison")
    if (unpack_from("<Q", ram, taken - 88)[0] != 2
            or unpack_from("<Q", ram, taken - 64)[0] != len(runs)
            or [unpack_from("<QQ", ram, taken + RUN_OFFSET + i * 16)
                for i in range(len(runs))] != runs):
        raise SystemExit("published free runs differ from the source map")

    stage, root, _, _, ready = unpack_from("<5Q", ram, taken + TABLE_OFFSET)
    if stage != 3 or ready != 4:
        raise SystemExit("kernel did not finish permanent page and frame tables")
    if root != allocate(gaps, PAGE):
        raise SystemExit("first kernel root missed the start of the largest free run")
    top = unpack_from("<512Q", ram, root)
    if any(top[:256]):
        raise SystemExit("permanent root retained low aliases")
    tables = {root}
    for word in top[256:]:
        child = allocate(gaps, PAGE)
        if word & ~0x20 != child | 3:
            raise SystemExit("wrong permanent upper directory allocation")
        tables.add(child)

    # Window and image tables precede the frame table. Count their live
    # directories independently of the grant list. Guarded stacks came later.
    def visit(table, level):
        for word in unpack_from("<512Q", ram, table):
            if not word & 1 or word & 128:
                continue
            page = word & ADDRESS
            if (word & ~0x20 != page | 3 or page in tables
                    or not any(p <= page < p + n for p, n in runs)):
                raise SystemExit("invalid bootstrap directory")
            tables.add(page)
            if level > 2:
                visit(page, level - 1)

    permanent = tables.copy()
    for index in range(256, 512):
        address = 0xffff000000000000 | (index << 39)
        if address < AREAS or address >= RECORDS + (1 << 39):
            visit(top[index] & ADDRESS, 3)
    extra = {allocate(gaps, PAGE) for _ in range(len(tables) - len(permanent))}
    if tables != permanent | extra:
        raise SystemExit("wrong window or kernel page table grants")

    # The first 2 MiB allocation comes before the directory mapping it.
    backing = allocate(gaps, LARGE)
    directory = allocate(gaps, PAGE)
    parent = top[(RECORDS >> 39) & 511] & ADDRESS
    pdpt = unpack_from("<512Q", ram, parent)
    leaves = unpack_from("<512Q", ram, directory)
    if (pdpt[0] & ~0x20 != directory | 3 or any(pdpt[1:])
            or leaves[0] & ~0x60 != backing | NX | 0x183 or any(leaves[1:])):
        raise SystemExit("wrong frame table backing or directory")
    tables.add(directory)

    grants = []
    frames = [(p, p + PAGE, 0) for p in tables] + [(backing, backing + LARGE, 1)]
    for start, stop, purpose in sorted(frames):
        if grants and grants[-1][1:] == (start, purpose):
            start = grants.pop()[0]
        grants.append((start, stop, purpose))
    offset = taken + GRANT_OFFSET
    if (unpack_from("<QQ", ram, offset - 16) != (0, len(grants))
            or [unpack_from("<QQI", ram, offset + 24 * i)
                for i in range(len(grants))] != grants):
        raise SystemExit("frozen grants differ from the live page tables")
    for start, stop, purpose in grants:
        for page in range(start, stop, PAGE):
            record = RECORD.unpack_from(ram, backing + page // PAGE * RECORD.size)
            if record[:2] != (1, 3 + purpose):
                raise SystemExit("wrong owner for an early frame")
    return root, backing, len(tables)
