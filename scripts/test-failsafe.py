#!/usr/bin/env python3
"""Exercise the generator with the pinned compiler and disposable Nitpick roots."""

from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
GENERATOR = ROOT / "scripts/failsafe.py"
SOURCE = """mod:sample;

use "./both.npk".{both};

func:main = int32(cstring[]:_~argv) {
    drop both();
    exit 0i32;
};

func:failsafe = int32(Error:e) {
    pick (e) {
        (StackExhausted) { exit 91i32; },
        // failsafe.py exit 2
        // until here
        (*) { exit 70i32; }
    }
    exit 70i32;
};
"""


def run(*args, error=None):
    result = subprocess.run([GENERATOR, *args], cwd=ROOT, capture_output=True, text=True, timeout=30)
    if error is None:
        if result.returncode != 0:
            raise SystemExit(result.stderr or result.stdout or "generator failed")
    elif result.returncode != 1 or error not in result.stderr:
        raise SystemExit(f"expected {error}, got {result}")


def test(directory):
    sample = directory / "sample.npk"
    sample.write_text(SOURCE)
    for module, name in [("first", "one"), ("second", "two")]:
        (directory / f"{module}.npk").write_text(f"""mod:{module};
pub error:Bad;
pub func:{name} = int32() {{ fail Bad; }};
""")
    both = directory / "both.npk"
    both.write_text("""mod:both;
use "./first.npk".{one};
use "./second.npk".{two};

pub func:both = NIL() never fails {
    Result<int32>:a = one();
    Result<int32>:b = two();
    pass NIL;
};
""")
    run(sample)
    wanted = sample.read_text()
    if not all(s in wanted for s in ("first.Bad", "second.Bad", "exit 2i32;", "exit 91i32;")):
        raise SystemExit("lost the module of an error or a special exit")
    if wanted.count("StackExhausted") != 1:
        raise SystemExit("duplicated an explicitly handled error")

    # Exercise the same compile and check as the kernel and host builds.
    output = directory / "sample.ll"
    run("--build", output, sample)
    if not output.stat().st_size:
        raise SystemExit("no verified IR")
    output.unlink()
    unmarked = wanted.replace("        // failsafe.py exit 2\n", "").replace("        // until here\n", "")
    for change, message in [(unmarked, "marks"),
                            (wanted.replace("first.Bad", "first.Bad, DivByZero"), "out of date")]:
        sample.write_text(change)
        run("--build", output, sample, error=message)
        if output.exists() or sample.read_text() != change:
            raise SystemExit("bad build published IR or edited the source")

    for change in (wanted.replace("first.Bad,", ""), wanted.replace("first.Bad", "extra.Bad, first.Bad"),
                   wanted.replace("first.Bad", "first.Bad, DivByZero")):
        if change == wanted:
            raise SystemExit("fault did not change the arm")
        sample.write_text(change)
        run("--check", sample, error="out of date")
        if sample.read_text() != change:
            raise SystemExit("--check wrote the root")
        run(sample)
        if sample.read_text() != wanted:
            raise SystemExit("did not restore the exact arm")

    module = directory / "first.npk"
    module.write_text(module.read_text() + "pub error:Later;\npub func:later = NIL() { fail Later; };\n")
    run("--check", sample, error="out of date")
    run(sample)
    current = sample.read_text()
    if "first.Later" not in current:
        raise SystemExit("missed a new error in an indirect import")
    run(sample)
    run("--check", sample)
    if sample.read_text() != current:
        raise SystemExit("regeneration changed the result")

    for bad in (current.replace("// until here", ""),
                current.replace("// until here", "// until here\n        // until here")):
        sample.write_text(bad)
        run(sample, error="marks")
        if sample.read_text() != bad:
            raise SystemExit("wrote a root with ambiguous marks")

    # Failure in a later input must leave an earlier, repairable root intact.
    other = directory / "invalid.npk"
    other.write_text("mod:invalid;\n")
    sample.write_text(SOURCE)
    run(sample, other, error="marks")
    if sample.read_text() != SOURCE:
        raise SystemExit("partially updated a batch after a bad input")


if __name__ == "__main__":
    (ROOT / "build").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as temp:
        test(Path(temp))
    print("ok  failsafe identities, explicit exits, repairs and idempotence")
