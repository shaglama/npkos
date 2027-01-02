"""Bind EFI staging to the checked ELF and inspect the guest's retained pages."""

from pathlib import Path
from runpy import run_path
from struct import pack, unpack_from

from symbols import Image

PAGE = 4096
FIRST = 1 << 20
LINK = 0xffffffff80100000
LIMIT = 1 << 30
TABLES = 14
NX = 1 << 63


def plan(snapshot, kernel):
    # kernel_plan has checked this exact file, including the four loads.
    image = Image(snapshot)
    span = (image.end - FIRST + PAGE - 1) & -PAGE
    bottom = image.names["boot_stack"]
    top = image.names["boot_stack_top"]
    data = unpack_from("<II6Q", kernel, 288)
    if (span > 5 * FIRST or bottom % PAGE or top - bottom != 65536
            or bottom < data[3] + data[5] or top > data[3] + data[6]):
        raise SystemExit("EFI kernel or boot stack outside the temporary mapping")
    entry = image.names["efi_start"]
    sites = image.names["smap_sites"]
    end = image.names["smap_end"]
    if (not LINK < entry < LINK + image.segments[0][1] - FIRST
            or not image.names["constants_start"] <= sites < end <= image.names["data_start"]
            or (end - sites) % 16):
        raise SystemExit("EFI entry or patch list outside its load")
    return (pack("<II", span, top - LINK) + kernel[:344]
            + pack("<III", entry - LINK, sites - LINK, end - LINK))


def check_tables(data, base, root, entry, loads, active=False):
    # Reconstruct pages from the linked virtual ranges, including every
    # unused slot. Never use a guest entry as a pointer into the dump.
    words = [0] * (TABLES * 512)

    def link(parent, slot, child):
        words[parent * 512 + slot] = (root + child * PAGE) | 3

    link(0, 511, 1)
    link(1, 510, 2)
    for i in range(3):
        link(2, i, 3 + i)
    for _, flags, _, address, _, _, length, _ in loads:
        access = {5: 1, 4: NX | 1, 6: NX | 3}[flags]
        for offset in range(address - LINK, address - LINK + length, PAGE):
            slot = 3 * 512 + (FIRST + offset) // PAGE
            words[slot] = (base + offset) | access
    link(0, 0, 6)
    link(6, 0, 7)
    large = 2 * FIRST
    splits = {address // large for address in range(base, root, PAGE)}
    splits.update((entry // large, (entry + 2 * PAGE - 1) // large))
    for i in range(512):
        words[7 * 512 + i] = i * large | NX | 0x83
    for child, i in enumerate(sorted(splits), 8):
        link(7, i, child)
        for j in range(512):
            address = i * large + j * PAGE
            if not base <= address < root:
                access = 1 if entry <= address < entry + 2 * PAGE else NX | 3
                words[child * 512 + j] = address | access
    for i, (word, want) in enumerate(zip(unpack_from(f"<{len(words)}Q", data), words)):
        if active and want:
            # After use, allow hardware A/D changes only on the
            # corresponding present entries and writable leaves.
            table = i // 512
            leaf = 3 <= table <= 5 or table >= 8 or (table == 7 and want & 128)
            word &= ~(0x60 if leaf and want & 2 else 0x20)
        if word != want:
            if i == 3 * 512 + (FIRST + root - base) // PAGE - 1:
                raise SystemExit("wrong final EFI kernel mapping")
            raise SystemExit(f"EFI table word {i} is {word:#x}, expected {want:#x}")


def running(snapshot, ram, record, work, module, pages, length, extra):
    base, count, root, stack, end, entry, _ = record
    image = Image(snapshot)
    kernel = snapshot.read_bytes()
    loads = [unpack_from("<II6Q", kernel, 120 + i * 56) for i in range(4)]
    span, top = unpack_from("<II", plan(snapshot, kernel))
    if (base + span != root or stack != base + top or count != span // PAGE + TABLES
            or not FIRST <= base < root <= len(ram) - TABLES * PAGE):
        raise SystemExit("wrong kernel location after EFI entry")
    check_tables(ram[root:root + TABLES * PAGE], base, root, entry, loads, active=True)
    # Check both the exact module span and the entire live reservation
    # prefix retained in KernelState, independent of frame rounding.
    state = base + image.names["kernel_state"] - LINK
    stage = state + 5 * 8 + 1024 * 256
    mods = stage + 8 + 248 + 1024 * 24
    taken = mods + 32 * 40 + 67584 + 8 + 80
    app = entry - PAGE
    live = [(app, end - app), (work, 49 * PAGE), (base, count * PAGE)]
    if module:
        live.append((module, pages * PAGE))
    elif pages or length:
        raise SystemExit("missing EFI module address")
    if extra:
        live.append((extra, PAGE))
    if (unpack_from("<Q", ram, stage) != (2,)
            or unpack_from("<QQ", ram, stage + 8 + 24) != (int(bool(module)), len(live))
            or unpack_from("<QQ", ram, mods) != (module, length)
            or [unpack_from("<QQ", ram, taken + 16 * i) for i in range(len(live))] != live):
        raise SystemExit("wrong kernel module or reservation after EFI entry")


def verify(host, level, snapshot, sections, ram, record, code):
    base, pages, root, stack, end, entry, source = record
    kernel = snapshot.read_bytes()
    loads = [unpack_from("<II6Q", kernel, 120 + i * 56) for i in range(4)]
    span, top = unpack_from("<II", plan(snapshot, kernel))
    if (base < FIRST or base % PAGE or root != base + span or stack != base + top
            or pages != span // PAGE + TABLES or base + pages * PAGE > min(len(ram), LIMIT)):
        raise SystemExit(f"invalid EFI kernel extent, tables or stack: {record}")
    app = entry - PAGE
    if (app <= 0 or end > len(ram) or end != app + sections[b".reloc"][3] + PAGE
            or source != app + sections[b".npkos"][3] + 8
            or any(p not in code for p in range(app, end, PAGE))
            or ram[source:source + len(kernel)] != kernel):
        raise SystemExit("lost the EFI application or embedded kernel")
    # The claim is the only RAM offered to place. Include the live source,
    # the rest of the application and the reserved table pages.
    model = run_path(str(Path(__file__).with_name("check-placement.py")))
    rows = [(base, pages * PAGE, 1)] + [(0, 0, 0)] * 5
    live = [(app, end - app), (root, TABLES * PAGE)]
    packet = model["packet"](loads, (source, len(kernel)), LIMIT, rows, live, base)
    model["check"](host / ("placement_test." + level), packet, "EFI allocation")
    expected = bytearray(span)
    for _, _, offset, address, _, length, _, _ in loads:
        start = address - LINK
        expected[start:start + length] = kernel[offset:offset + length]
    if ram[base:root] != expected:
        raise SystemExit("wrong EFI kernel copy, stack, zero fill or padding")
    check_tables(ram[root:root + TABLES * PAGE], base, root, entry, loads)
    return base, pages
