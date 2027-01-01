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
