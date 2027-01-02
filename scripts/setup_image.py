"""Build the fixed-load x86 setup image from the four checked ELF loads."""

from pathlib import Path
from struct import pack, unpack_from
import subprocess
from zlib import crc32

from symbols import Image

ROOT = Path(__file__).resolve().parents[1]
BASE = 1 << 20
LINK = 0xffffffff80100000
PAGE = 4096
PREFIX = 2048


def binary(folder, source, *args):
    blobs = []
    for assembler in (ROOT / ".tools/bin/npkasm", "nasm"):
        out = folder / (Path(assembler).name + ".bin")
        subprocess.run([assembler, "-fbin", *args, ROOT / source, "-o", out], check=True)
        blobs.append(out.read_bytes())
    if blobs[0] != blobs[1]:
        raise SystemExit(f"npkasm and NASM disagree on {source}")
    return blobs[0]


def check(data, image):
    # Read the fields as a boot loader would. Compare both ends of the
    # protected file and its larger initial mapping with independent symbols.
    start = ((data[0x1f1] or 4) + 1) * 512
    size = unpack_from("<I", data, 0x1f4)[0] * 16
    memory = unpack_from("<I", data, 0x260)[0]
    if (start != PREFIX or start + size != len(data) or size > memory
            or size != image.names["bss_start"] - LINK + 16
            or memory != (image.end - BASE + PAGE - 1) & -PAGE
            or data[0x1fe:0x208] != b"\x55\xaa\xeb\x66HdrS\x0c\x02"
            or data[0x211] != 1 or unpack_from("<I", data, 0x214)[0] != BASE
            or unpack_from("<IIBBHI", data, 0x22c) != (0x37ffffff, PAGE, 0, 0, 1, 2048)
            or any(data[0x23c:0x258]) or unpack_from("<Q", data, 0x258)[0] != BASE
            or any(data[0x264:0x268]) or data[0x268:0x26a] != b"\xfa\xfc"
            or crc32(data) != 0xffffffff):
        raise ValueError("invalid setup header, image size or checksum")
    if (data[start] != 0xe9 or start + 5 + unpack_from("<i", data, start + 1)[0]
            != start + image.names["setup32"] - LINK):
        raise ValueError("wrong protected entry")
    if image.names["setup64"] - LINK != 0x200 or data[start + 512:start + 514] != b"\xfa\xfc":
        raise ValueError("wrong long mode entry")


def build(folder, level, boots, kvm):
    out = ROOT / "build" / level / "bzImage"
    out.unlink(missing_ok=True)
    snapshot = folder / "kernel.elf"
    snapshot.write_bytes(out.with_name("npkos.elf").read_bytes())
    subprocess.run([ROOT / "scripts/check-kernel-image.py",
                    ROOT / "build/host" / ("kernel_image_test." + level),
                    "--images", snapshot], check=True)
    image, memory, data = package(folder, snapshot)
    if boots:
        from setup_boot import verify
        from setup_grub import verify_grub
        from setup_real import verify_real
        module = verify(folder, image, memory, kvm)
        verify_real(folder, image, memory, module, kvm)
        verify_grub(folder, image, memory, module, kvm)
    (folder / "bzImage").replace(out)
    print(f"Built {out.relative_to(ROOT)} with {len(data) - PREFIX} protected bytes, init_size {memory}")


def package(folder, snapshot):
    # Both the standalone builder and the comparison use a checked ELF copy.
    kernel = snapshot.read_bytes()
    image = Image(snapshot)
    memory = (image.end - BASE + PAGE - 1) & -PAGE
    bss = image.names["bss_start"] - LINK
    first = image.segments[0][1] - BASE
    if (not 20 <= image.names["setup32"] - LINK < first or not 514 <= first <= PAGE
            or image.names["pml4"] % PAGE or image.names["setup_page"] < LINK + bss
            or image.names["setup_page"] + 18 * PAGE > image.names["image_end"]
            or bss % 16 or not first <= bss <= memory - 16 or memory > 5 * BASE):
        raise SystemExit("unsupported setup image layout")
    payload = bytearray(bss + 12)
    for i in range(4):
        _, _, offset, _, physical, length, _, _ = unpack_from("<II6Q", kernel, 120 + 56 * i)
        at = physical - BASE
        if at + length > bss:
            raise SystemExit("setup load crosses zero fill")
        payload[at:at + length] = kernel[offset:offset + length]
    # The flat copy needs no Xen note. Leave the original ELF untouched.
    payload[:5] = pack("<Bi", 0xe9, image.names["setup32"] - LINK - 5)
    data = binary(folder, "src/floor/x86_64/setup/header.asm",
                  f"-I{ROOT}/src/floor/x86_64/setup/",
                  f"-DPARAGRAPHS={(len(payload) + 4) // 16}", f"-DINIT_BYTES={memory}") + payload
    data += pack("<I", crc32(data) ^ 0xffffffff)
    check(data, image)
    for offset in (0x1f1, 0x1f4, 0x201, 0x211, 0x214, 0x22c, 0x230, 0x234, 0x236,
                   0x238, 0x258, 0x260, 0x264, 0x268, PREFIX + 1, PREFIX + 512, -1):
        bad = bytearray(data)
        bad[offset] ^= 1
        if offset != -1:
            bad[-4:] = pack("<I", crc32(bad[:-4]) ^ 0xffffffff)
        try:
            check(bad, image)
        except ValueError:
            continue
        raise SystemExit(f"accepted setup mutation at {offset:#x}")
    (folder / "bzImage").write_bytes(data)
    return image, memory, data
