# Interpreter names and files on Linux 7.0

On 2027-01-01 I used Linux 7.0.0-56-generic on a 16-vCPU x86-64 KVM
guest on an Intel Xeon Gold 6146 at 3.20 GHz. These checks refine the
original examples for [the script reader](../roadmap/steps/05-first-programs.md#m522-scripts-and-interpreter-lookup).

## The end of the first line

The [execve manual](https://man7.org/linux/man-pages/man2/execve.2.html)
describes the optional argument as a single string on Linux. With the
same bytes before the terminator I observed the following results.

| Prefix | Newline | Zero byte or end of file |
| :--- | :--- | :--- |
| `#!` and one space | `ENOEXEC` | `EACCES` |
| `#!/bin/echo arg` then a tab and space | `arg` | `arg` then the tab and space |
| `#!` and a name ending at byte 255, counting from one | accepted | accepted |
| `#!` and a name ending at byte 256 | `ENOEXEC` | `ENOEXEC` |

The last two paths add leading slashes to the same name. The command
removes the script filename and newline from the output of echo. The
last space after an argument is the separator printed by echo.

```sh
python3 - <<'PY'
from pathlib import Path
import errno
import os
import subprocess
import tempfile

with tempfile.TemporaryDirectory(dir="build") as folder:
    p = (Path(folder) / "script").resolve()
    for prefix in (b"#! ", b"#!/bin/echo arg\t ", b"#!" + b"/" * 244 + b"/bin/echo",
                   b"#!" + b"/" * 245 + b"/bin/echo"):
        for ending in (b"", b"\0", b"\n"):
            p.write_bytes(prefix + ending)
            p.chmod(0o700)
            try:
                out = subprocess.check_output([p], cwd=folder, timeout=2)
                value = repr(out.removesuffix(os.fsencode(p) + b"\n"))
            except OSError as e:
                value = errno.errorcode[e.errno]
            print(len(prefix), repr(ending), value)
PY
```

## The file named by an ELF interpreter field

A missing file gave `ENOENT`. Both the three-byte file and the 12-byte
script gave `EIO`. Padding the same script to 64 bytes changed the error
to `ELIBBAD`, also returned by a complete header for another machine.
The caller must distinguish a short read from a complete invalid header.

```sh
python3 - <<'PY'
import errno
import os
from pathlib import Path
import runpy
import subprocess
import tempfile

elf = runpy.run_path("scripts/make-elf.py")
with tempfile.TemporaryDirectory(dir="build") as folder:
    main = (Path(folder) / "sample").resolve()
    interp = main.with_name("interpreter")
    path = os.fsencode(interp) + b"\0"
    main.write_bytes(elf["image"](elf["segment"](3, 120, length=len(path))) + path)
    main.chmod(0o700)
    for data in (None, b"abc", b"#!/bin/echo\n", b"#!/bin/echo\n".ljust(64), elf["header"](1, machine=3)):
        if data:
            interp.write_bytes(data)
            interp.chmod(0o700)
        try:
            subprocess.run([main], cwd=folder, timeout=2)
        except OSError as exc:
            print(len(data or b""), errno.errorcode[exc.errno])
        else:
            raise AssertionError("expected execve to fail")
PY
```

## Filling the window

The short lines above leave room for a terminator. At 255 bytes the
argument loses trailing spaces and tabs even at EOF. The argument also
stops before byte 256. I checked the [test oracle](../scripts/make-scripts.py)
against the argument printed by `/bin/echo` in 448 cases on the same
machine. The leading X keeps the argument clear of echo's options.

```sh
python3 - <<'PY'
from pathlib import Path
from random import Random
import os, runpy, subprocess, tempfile

oracle = runpy.run_path("scripts/make-scripts.py")["oracle"]
rng = Random(522)
with tempfile.TemporaryDirectory(dir="build") as folder:
    p = (Path(folder) / "script").resolve()
    for n in range(240, 268):
        for ending in (b"", b"\n", b"\0", b"\0\n"):
            for suffix in (b"  ", b"\tX", b"X\t", b"\t "):
                line = b"#!/bin/echo X"
                line += bytes(rng.choices(b"x \t", k=n - len(line) - 2))
                line += suffix + ending
                p.write_bytes(line)
                p.chmod(0o700)
                out = subprocess.check_output([p], cwd=folder, timeout=2)
                assert out == oracle(line)[2] + b" " + os.fsencode(p) + b"\n", line
PY
```

A line consisting of `#!` and spaces gave `EACCES` at 254 bytes and
`ENOEXEC` at 255 through 257. Five scripts could lead to one ELF
program. The sixth redirect gave `ELOOP`.

```sh
python3 - <<'PY'
import errno, os, subprocess, tempfile
from pathlib import Path

with tempfile.TemporaryDirectory(dir="build") as folder:
    name = b"/bin/echo"
    for n in range(1, 7):
        p = (Path(folder) / str(n)).resolve()
        p.write_bytes(b"#!" + name + b"\n")
        p.chmod(0o700)
        try:
            subprocess.check_output([p], cwd=folder, timeout=2)
        except OSError as e:
            assert n == 6 and e.errno == errno.ELOOP
        else:
            assert n <= 5
        name = os.fsencode(p)
    for n in range(254, 258):
        p.write_bytes(b"#!".ljust(n))
        try:
            subprocess.check_output([p], cwd=folder, timeout=2)
        except OSError as e:
            assert e.errno == (errno.EACCES if n == 254 else errno.ENOEXEC)
        else:
            raise AssertionError(n)
PY
```

## Checking the readers

```sh
scripts/host-test.sh
scripts/make-elf.py --system build/host/elf_test.O{0,2}
scripts/make-scripts.py --system build/host/script_test.O{0,2}
```

At both optimization levels, 1,670 ELF paths agreed with GNU readelf
and 610 scripts agreed with the byte pattern above. The tests count
aliases and try every prefix through byte 1,000 or EOF. The [file
provider](../tests/host/script_test.npk) checks each requested name.
It supplies prefixes, file types, permissions and lookup errors without
running the files. In a separate build I returned the first 256 bytes
of a line as a complete request when the name continued. Both tests
exited with status 31 on a 256-byte prefix, expecting `ENOEXEC`.

## One hour of generated programs

On 2027-01-01 I ran the [seeded driver](../tests/fuzz/programs.py) on
the same Xeon guest. I kept a separate copy of the four executables
in `build/interpreters` while the full suite rebuilt the host tests.
The copies matched the rebuilt files byte for byte.

```sh
mkdir -p build/interpreters
cp build/host/{elf,script}_test.O{0,2} build/interpreters/
tests/fuzz/programs.py --seed 522 --seconds 3600 --directory build/interpreters
```

In 3,600.19 seconds each optimization level checked 386,432 ELF
inputs and 386,432 scripts, plus their prefixes. Every batch passed.
The ELF cases vary table offsets, row order, flags, property indices,
path sizes, terminators and short reads. The scripts vary leading blanks,
arbitrary bytes, argument length, line endings and lookup results. A
failed batch would leave the exact standard input for replay in `build/`.

## Generated error lists

On 2027-01-01 I repeated the run on the same Xeon guest after
[M1.16](../roadmap/steps/01-machine.md#m116-the-remaining-error-lists)
changed both readers' panic handlers. The optimized executables matched
the earlier ones byte for byte. The unoptimized ones changed. All four
files used for this run matched the rebuilt host tests.

```sh
mkdir -p build/m116
cp build/host/{elf,script}_test.O{0,2} build/m116/
tests/fuzz/programs.py --seed 116 --seconds 3600 --directory build/m116
```

In 3,600.02 seconds each optimization level passed 401,312 ELF inputs
and 401,312 scripts, plus their prefixes.
