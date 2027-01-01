#!/usr/bin/env python3
"""Generate x86-64 Linux ABI records and check them against userspace headers."""

import argparse
import fnmatch
import os
import re
import subprocess
import sys
import textwrap
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "abi"
OUTPUT = ROOT / "src/linux/abi"
MARK = "# Constants from scripts/abi.py add"
TARGET = """#if !defined(__linux__) || !defined(__x86_64__) || !defined(__LP64__)
#error expected x86-64 Linux with the LP64 ABI
#endif
"""
# C spelling, Nitpick representation, natural alignment and width in bytes.
TYPES = {
    "u8": ("unsigned char", "uint8", 1),
    "u16": ("unsigned short", "uint16", 2),
    "u32": ("unsigned int", "uint32", 4),
    "u64": ("unsigned long long", "uint64", 8),
    "long": ("long", "int64", 8),
    "ulong": ("unsigned long", "uint64", 8),
    "handler": ("__sighandler_t", "uint64", 8),
    "restorer": ("__sigrestore_t", "uint64", 8),
}


def include(header):
    if not re.fullmatch(r"(?:[a-z0-9_-]+/)*[a-z0-9_-]+\.h", header):
        sys.exit(f"invalid header {header!r}")
    # The ioctl numbers include sizeof(struct termios2).
    before = "#include <asm/termbits.h>\n" if header == "asm/ioctls.h" else ""
    return before + f"#include <{header}>\n"


def cc(source, *args):
    command = [os.environ.get("CC", "cc"), "-std=gnu11", "-Wall", "-Werror", *args, "-x", "c", "-"]
    run = subprocess.run(command, input=source, stdout=subprocess.PIPE, text=True, check=True)
    return run.stdout


def integer(name):
    # The signal dispositions are function pointer constants in the headers.
    if name in ("SIG_IGN", "SIG_DFL", "SIG_ERR"):
        return f"(__int128)(unsigned long)({name})"
    return f"(__int128)({name})"


def macro_names(header):
    listing = cc(TARGET + include(header), "-dM", "-E")
    return set(re.findall(r"^#define ([A-Z][A-Z0-9_]*) ", listing, re.M))


def add(args):
    header = args.header
    macros = macro_names(header)
    names = set()
    for pattern in args.pattern:
        found = fnmatch.filter(macros, pattern)
        if not found:
            sys.exit(f"{header} has no macros matching {pattern!r}")
        names.update(found)

    area = args.area
    if not area:
        matches = [p.stem for p in SOURCE.glob("*.toml")
                   if header in tomllib.loads(p.read_text()).get("constants", {})]
        if len(matches) != 1:
            sys.exit("choose an ABI file with --area NAME")
        area = matches[0]
    if not re.fullmatch(r"[a-z][a-z0-9_]*", area):
        sys.exit(f"invalid ABI area {area!r}")
    path = SOURCE / f"{area}.toml"
    text = path.read_text() if path.exists() else ""
    data = tomllib.loads(text)
    constants = data.setdefault("constants", {})
    if constants and MARK not in text:
        sys.exit(f"{path} needs {MARK} before its constants")

    # Let C evaluate aliases, shifts and sizeof without including libc headers.
    program = TARGET + include(header) + "int printf(const char *, ...);\nint main(void) {\n"
    for name in sorted(names):
        value = integer(name)
        program += f"""
    _Static_assert({value} >= -9223372036854775807LL - 1 && {value} <= 18446744073709551615ULL,
                   "{name} needs more than 64 bits");
    if ({value} < 0) printf("{name} = %lld\\n", (long long)({name}));
    else printf("{name} = %llu\\n", (unsigned long long)({name}));
"""
    (ROOT / "build").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=ROOT / "build") as tmp:
        exe = Path(tmp) / "values"
        cc(program + "}\n", "-o", exe)
        values = tomllib.loads(subprocess.check_output([exe], text=True))
    constants.setdefault(header, {}).update(values)
    lines = [text.partition(MARK)[0].rstrip(), "", MARK]
    for key, group in sorted(constants.items()):
        lines += ["", f'[constants."{key}"]']
        lines.extend(f"{name} = {number}" for name, number in sorted(group.items()))
    updated = "\n".join(lines).lstrip() + "\n"
    if tomllib.loads(updated) != data:
        sys.exit(f"{path} needs all structure descriptions before {MARK}")
    path.write_text(updated)
    print(f"{path.name} received {len(names)} constants from {header}")


def structure(name, spec, checks, records, area):
    if not re.fullmatch(r"[a-z][a-z0-9_]*", name) or set(spec) != {"header", "fields"}:
        sys.exit(f"invalid structure {name!r}")
    title = "".join(word.capitalize() for word in name.split("_"))
    fields, writes, reads = [], [], []
    at, alignment, gaps = 0, 1, 0

    def align(width):
        nonlocal at, gaps
        need = -at % width
        if need:
            fields.append(f"    uint8[{need}]:gap{gaps};")
            at += need
            gaps += 1

    if not isinstance(spec["fields"], list) or not spec["fields"]:
        sys.exit(f"{name} needs fields")
    for entry in spec["fields"]:
        match = re.fullmatch(r"([a-z_]\w*):(\w+)(?:\[([1-9]\d*)\])?(?::([a-z]\w*))?", entry, re.A)
        if not match or match[2] not in TYPES:
            sys.exit(f"bad field {name}.{entry}")
        member, kind, count, alias = match.groups()
        ctype, npk, width = TYPES[kind]
        suffix = f"[{count}]" if count else ""
        size = width * int(count or 1)
        align(width)
        alignment = max(alignment, width)
        ref = f"((struct {name} *)0)->{member}"
        checks += [
            f"__builtin_offsetof(struct {name}, {member}) == {at}",
            f"sizeof({ref}) == {size}",
            f"__builtin_types_compatible_p(__typeof__({ref}), {ctype}{suffix})",
        ]
        field = alias or member
        if alias == "gap":
            field = f"gap{gaps}"
            gaps += 1
        else:
            member = field + ("[i]" if count else "")
            value = f"v.{member}" + (" =>! uint64" if npk != "uint64" else "")
            offset = f"{at}i64"
            if count:
                offset += " + i" if width == 1 else f" + i * {width}i64"
            load = f"raw get_le(src, {offset}, {width}i64)"
            if npk != "uint64":
                load += f" =>! {npk}"
            for lines, statement in (
                (writes, f"drop put_le(dst, {offset}, {width}i64, {value});"),
                (reads, f"out[0].{member} = {load};"),
            ):
                if count:
                    lines += [f"    for (int64:i in 0i64...{count}i64) {{",
                              "        " + statement, "    }"]
                else:
                    lines.append("    " + statement)
        fields.append(f"    {npk}{suffix}:{field};")
        at += size
    align(alignment)
    checks += [f"sizeof(struct {name}) == {at}", f"_Alignof(struct {name}) == {alignment}"]
    records.append((area, name, title, at))
    return [
        "", "#[derive(Copy)]", f"pub struct:{title} = {{", *fields, "};", "",
        f"pub func:{name}_bytes = uint8[{at}]({title}:v) never fails {{",
        f"    uint8[{at}]:out = [];", f"    uint8[]:dst = out[0i64...{at}i64];",
        *writes, "    pass out;", "};", "",
        f"pub func:{name}_value = {title}(uint8[{at}]:bytes) never fails {{",
        f"    {title}[1]:out = [];", f"    fixed uint8[]:src = bytes[0i64...{at}i64];",
        *reads, "    pass out[0];", "};",
    ]


def record_module(records):
    # Only these constructors can pair the type with its width and callbacks.
    lines = ["mod:records;", "", "// Generated by scripts/abi.py.",
             'use "../kernel/errors.npk".{EFAULT};',
             'use "../nucleus/program_memory.npk".{Outside, outside, copy_in_now, copy_out_now};']
    for area, name, title, size in records:
        lines.append(f'use "./abi/{area}.npk".{{{title}, {name}_bytes, {name}_value}};')
    lines.append(textwrap.dedent("""
        pub struct:Layout<T> = {
            hidden uint64:size;
            hidden func T(Outside):read;
            hidden func NIL(Outside, T):write;
        };

        pub func:copy_in_as<T: Copy> = T(uint64:address, Layout<T>:form) {
            Outside:o = relay outside(address, form.size);
            pass relay form.read(o);
        };

        pub func:copy_out_as<T: Copy> = NIL(uint64:address, Layout<T>:form, T:value) {
            Outside:o = relay outside(address, form.size);
            relay form.write(o, value);
            pass NIL;
        };"""))
    for area, name, title, size in records:
        lines.append(textwrap.dedent(f"""
            func:read_{name} = {title}(Outside:o) {{
                uint8[{size}]:bytes = [];
                if (raw copy_in_now(@o, bytes[0i64...{size}i64]) != 0i64) {{ fail EFAULT; }}
                pass raw {name}_value(bytes);
            }};

            func:write_{name} = NIL(Outside:o, {title}:v) {{
                uint8[{size}]:bytes = raw {name}_bytes(v);
                if (raw copy_out_now(@o, bytes[0i64...{size}i64]) != 0i64) {{ fail EFAULT; }}
                pass NIL;
            }};

            pub func:{name}_layout = Layout<{title}>() never fails {{
                pass Layout{{ size: {size}u64, read: read_{name}, write: write_{name} }};
            }};"""))
    return "\n".join(lines) + "\n"


def render(path, data, check, records):
    if not data or data.keys() - {"struct", "constants"}:
        sys.exit(f"{path} needs struct or constants tables")
    lines = [f"mod:{path.stem};", "", f"// Generated by scripts/abi.py from abi/{path.name}."]
    if data.get("struct"):
        lines += ['use "../encode.npk".{get_le, put_le};']
    sources = {}
    for name, spec in data.get("struct", {}).items():
        checks = []
        lines += structure(name, spec, checks, records, path.stem)
        code = sources.setdefault(spec["header"], [])
        code.extend(f'_Static_assert({expr}, "{expr}");' for expr in checks)

    seen = set()
    for header, constants in data.get("constants", {}).items():
        code = sources.setdefault(header, [])
        lines += ["", f"// {header}"]
        for name, value in sorted(constants.items()):
            if not re.fullmatch("[A-Z][A-Z0-9_]*", name) or name in seen:
                sys.exit(f"{path} has an invalid or repeated constant {name!r}")
            if type(value) is not int or not -(2**63) <= value < 2**64:
                sys.exit(f"{name} must fit int64 or uint64")
            seen.add(name)
            if value < 0:
                literal = str(value) if value > -(2**63) else f"~{2**63 - 1}"
                lines.append(f"pub fixed int64:LINUX_{name} = {literal}i64;")
                expected = f"-(__int128){-value}ULL"
            else:
                literal = str(value) if value < 2**63 else f"~{2**64 - 1 - value}"
                lines.append(f"pub fixed uint64:LINUX_{name} = {literal}u64;")
                expected = f"{value}ULL"
            code += [f"#ifdef {name}",
                     f'_Static_assert({integer(name)} == {expected}, "{name}");',
                     "#else", f'#pragma message("missing {header} {name}")', "#endif"]
    for header, code in sources.items():
        c = TARGET + include(header) + "\n".join(code) + "\n"
        if check:
            cc(c, "-fsyntax-only")
    return "\n".join(lines) + "\n"


def error_modules(data, check):
    if set(data) != {"constants"} or set(data["constants"]) != {"errno.h"}:
        sys.exit("errnos.toml needs exactly the errno.h constants")
    numbers = data["constants"]["errno.h"]
    if set(numbers.values()) != set(range(1, 134)) - {41, 58}:
        sys.exit("errnos.toml must cover exactly 1 through 133 except 41 and 58")
    if check:
        missing = {n for n in macro_names("errno.h") if n.startswith("E")} - numbers.keys()
        if missing:
            sys.exit(f"errno.h has additional names {sorted(missing)}, "
                     "run scripts/abi.py add errno.h 'E*'")

    names = sorted(numbers)
    notice = "// Generated by scripts/abi.py from abi/errnos.toml."
    declarations = [
        "mod:errors;", "", notice,
        "// Restart stays inside the kernel. ERESTART is a numbered Linux error.",
        "pub error:Restart;", "",
        *(f"pub error:{name};" for name in names),
    ]

    def imports(module, symbols):
        body = textwrap.fill(", ".join(symbols), width=96, initial_indent="    ",
                             subsequent_indent="    ")
        return f'use "{module}".{{\n{body}\n}};'

    # NoMemory is recoverable. Allocator invariant failures must still stop the kernel.
    arms = []
    for name in names:
        pattern = "ENOMEM, NoMemory" if name == "ENOMEM" else name
        arms.append(f"        ({pattern}) {{ pass LINUX_{name} =>! int64; }},")
    mapper = [
        "mod:errno;", "", notice,
        'use "../nucleus/frame_errors.npk".{NoMemory};',
        imports("../kernel/errors.npk", names),
        imports("./abi/errnos.npk", ("LINUX_" + n for n in names)), "",
        "pub func:errno_of = int64(Error:e) never fails {",
        "    pick (e) {", *arms,
        "        (*) { !!! e; } // at: unmapped",
        "    }", "};",
    ]
    return {
        ROOT / "src/kernel/errors.npk": "\n".join(declarations) + "\n",
        ROOT / "src/linux/errno.npk": "\n".join(mapper) + "\n",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    command = parser.add_subparsers().add_parser("add", help="read integer constants from C")
    command.add_argument("header")
    command.add_argument("pattern", nargs="+")
    command.add_argument("--area", help="TOML file stem, needed for a new header")
    args = parser.parse_args()
    if hasattr(args, "header"):
        if args.check:
            parser.error("use --check separately from add")
        return add(args)
    generated, records = {}, []
    for path in sorted(SOURCE.glob("*.toml")):
        data = tomllib.loads(path.read_text())
        generated[OUTPUT / path.with_suffix(".npk").name] = render(path, data, args.check, records)
        if path.name == "errnos.toml":
            generated.update(error_modules(data, args.check))
    generated[ROOT / "src/linux/records.npk"] = record_module(records)
    if ROOT / "src/linux/errno.npk" not in generated:
        sys.exit("missing abi/errnos.toml")
    for path in OUTPUT.glob("*.npk"):
        if path not in generated:
            sys.exit(f"{path} has no ABI description")
    for path, text in generated.items():
        if args.check:
            if not path.is_file() or path.read_text() != text:
                sys.exit(f"{path} is stale, run scripts/abi.py")
        else:
            OUTPUT.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
    print(f"ABI {'checked' if args.check else 'generated'} for {len(generated)} files")


if __name__ == "__main__":
    try:
        main()
    except (OSError, tomllib.TOMLDecodeError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
