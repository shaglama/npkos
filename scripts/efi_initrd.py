"""Independent page and payload bounds for the EFI initramfs."""

from struct import Struct
import subprocess
import sys

RECORD = Struct("<4Q")
LIMIT = 64 << 20
TOP = 1 << 30
MAX = 2**64 - 1


def check(program, records):
    run = subprocess.run([program], input=b"".join(records), timeout=30)
    if run.returncode:
        raise SystemExit(f"EFI initramfs test exited {run.returncode}")


def fixtures():
    # Status byte after each record means refusal, absence or one module.
    yield bytes(32) + b"\1"
    for i in range(4):
        fields = [0] * 4
        fields[i] = 1
        yield RECORD.pack(*fields) + b"\0"
    for n in (1, 2, 4095, 4096, 4097, 8191, 8192, LIMIT-1, LIMIT):
        pages = -(-n // 4096)
        last = TOP - pages * 4096
        for address in (4096, last):
            yield RECORD.pack(address, pages, n, n) + b"\2"
        for address in (0, 1, 4095, 4097, last+4096, MAX-4095):
            yield RECORD.pack(address, pages, n, n) + b"\0"
        for count in (0, pages-1, pages+1, MAX):
            yield RECORD.pack(last, count, n, n) + b"\0"
        for changed in (0, n-1, n+1, pages*4096+1, MAX):
            yield RECORD.pack(last, pages, n, changed) + b"\0"
    for n in (0, LIMIT+1, MAX-4095, MAX):
        yield RECORD.pack(4096, -(-n // 4096), n, n) + b"\0"


def archive():
    # A small newc file spanning two pages, with binary content and a trailer.
    data = bytearray()
    for name, contents in ((b"sample", bytes(range(256))*17), (b"TRAILER!!!", b"")):
        fields = (1, 0o100644, 0, 0, 1, 0, len(contents), 0, 0, 0, 0, len(name)+1, 0)
        data.extend(b"070701" + b"".join(b"%08x" % f for f in fields) + name + b"\0")
        data.extend(bytes(-len(data) % 4))
        data.extend(contents)
        data.extend(bytes(-len(data) % 4))
    return bytes(data)


def live(program, data, success):
    if len(data) < RECORD.size:
        raise SystemExit("missing EFI initramfs record")
    address, pages, requested, length = RECORD.unpack_from(data)
    original = archive()
    if (not address or address % 4096 or address + pages * 4096 > 128 << 20
            or pages != -(-len(original) // 4096) or requested != len(original)):
        raise SystemExit("wrong EFI initramfs allocation")
    if length > pages * 4096:
        raise SystemExit("EFI initramfs exceeded its allocation")
    if length != (requested if success else 0):
        raise SystemExit("wrong EFI initramfs length after the second reply")
    end = RECORD.size + length
    if data[RECORD.size:end] != original[:length]:
        raise SystemExit("EFI initramfs changed when the provider reused its buffer")
    check(program, [data[:RECORD.size] + (b"\2" if success else b"\0")])
    return data[end:]


if __name__ == "__main__":
    cases = list(fixtures())
    check(sys.argv[1], cases)
    print(f"Checked {len(cases)} EFI initramfs records")
