#!/usr/bin/env python3
"""Check the rules that no compiler checks. AGENTS.md explains them.

- Text files end with one newline and have no trailing blanks.
- Links between Markdown files, and to headings in them, lead somewhere.
- Only src/nucleus/ uses the parts of Nitpick that can break memory safety.
- Only the nucleus imports machine operations. Other code can name DoorMismatch.
- Frame and heap allocation, spin locks, page attributes, edits and guarded areas stay in the nucleus.
- Host tests, formats and data structures have no dependency on the nucleus.
- Nitpick modules import by name, not with a wildcard.
- A local lock or guard cannot be replaced while its address may still be in use.
- src/nucleus/door.npk and the floor agree on the numbers of the machine's operations.
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NUCLEUS = "src/nucleus/"
DOOR = "src/nucleus/door.npk"
FLOOR = "src/floor/x86_64/floor.ll"

# Everything that takes or makes a raw pointer, or goes through the door.
UNSAFE = re.compile(
    r"#(?:wild_ptr|wild_slice|ptr_add)\b"
    r"|(?<![.\w])(?:wildx?|sys|atomic_from_ptr|string_from_bytes|alloc|alloc_managed|aalloc|calloc"
    r"|ralloc|dalloc|mcpy|mmov|memset|clone_exec|wild_release_all|wildx_\w+)\b"
)
STRING_OR_COMMENT = re.compile(r'"(?:\\.|[^"\\])*"|`(?:\\.|[^`\\])*`|//.*')

problems = []


def complain(path, line, text):
    problems.append(f"{path}:{line}: {text}")


def files():
    listed = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard", "-z"],
        cwd=ROOT,
        capture_output=True,
        check=True,
    )
    names = listed.stdout.decode().split("\0")
    return sorted(name for name in names if name and (ROOT / name).is_file())


def check_text(name, text):
    if text and not text.endswith("\n"):
        complain(name, text.count("\n") + 1, "no newline at the end of the file")
    if text.endswith("\n\n"):
        complain(name, text.count("\n"), "blank lines at the end of the file")
    for number, line in enumerate(text.split("\n"), 1):
        if line != line.rstrip():
            complain(name, number, "blanks at the end of the line")


def prose(text):
    """The lines of a Markdown file, with code blocks and code spans emptied."""
    fenced = False
    for number, line in enumerate(text.split("\n"), 1):
        if line.lstrip().startswith("```"):
            fenced = not fenced
            yield number, ""
        else:
            yield number, "" if fenced else line


def anchors(text):
    """The names that GitHub gives to the headings of a Markdown file."""
    names = set()
    for _, line in prose(text):
        heading = re.match(r"#{1,6}\s+(.*)", line)
        if heading:
            title = re.sub(r"\[([^]]*)\]\([^)]*\)", r"\1", heading[1]).strip().lower()
            name = re.sub(r"[^\w\- ]", "", title).replace(" ", "-")
            unique, copies = name, 0
            while unique in names:
                copies += 1
                unique = f"{name}-{copies}"
            names.add(unique)
    return names


def check_links(name, text, texts):
    for number, line in prose(text):
        for target in re.findall(r"\]\(([^)\s]+)\)", re.sub(r"`[^`]*`", "", line)):
            if re.match(r"[a-z]+:", target):
                continue
            path, _, anchor = target.partition("#")
            place = (ROOT / name).parent / path if path else ROOT / name
            if not place.exists():
                complain(name, number, f"the link to {target} leads nowhere")
                continue
            linked = str(place.resolve().relative_to(ROOT))
            if anchor and linked in texts and anchor not in anchors(texts[linked]):
                complain(name, number, f"{linked} has no heading for #{anchor}")


def check_boundary(name, text):
    for number, line in enumerate(text.split("\n"), 1):
        code = STRING_OR_COMMENT.sub(lambda m: "" if m[0].startswith("//") else '""', line)
        for word in UNSAFE.findall(code):
            complain(name, number, f"`{word}` belongs in {NUCLEUS}")


# Recognize the binding itself, not a name in a field, literal or comment.
# Keep the two '>' tokens of Held<List<T>> separate.
OWNER_TOKEN = re.compile(
    r'(?P<skip>//[^\n]*|/\*.*?\*/|r"[^"]*"|""".*?"""|'
    r'"(?:\\.|[^"\\])*"|`(?:\\.|[^`\\])*`|\'(?:\\.|[^\'\\])*\')'
    r'|->|<-|=>|==|!=|<=|>=|\w+|\S', re.S
)


def owner_type(words, colon):
    """Find the type just before :name, including nested type arguments."""
    i = colon - 1
    if i >= 0 and words[i] == "?":
        i -= 1
    if i < 0 or words[i] != ">":
        return None
    depth = 1
    while i > 0:
        i -= 1
        if words[i] == ">":
            depth += 1
        elif words[i] == "<":
            depth -= 1
            if depth == 0:
                if i and words[i - 1] in ("Held", "HeldPair", "Lock"):
                    return words[i - 1]
                break
    return None


def owner_errors(text):
    # N21. A whole store through a pointer is already refused for
    # structures containing atomics. A direct assignment is allowed.
    if not re.search(r"\b(?:Held|HeldPair|Lock)\b", text):
        return
    tokens = [m for m in OWNER_TOKEN.finditer(text) if not m.lastgroup]
    words = [m[0] for m in tokens]
    scopes = [{}]
    parameters = {}
    for i, word in enumerate(words):
        if word == "{":
            scopes.append(parameters)
            parameters = {}
        elif word == "}" and len(scopes) > 1:
            scopes.pop()
        elif word == ";":
            parameters = {}
        elif word == ":" and i + 2 < len(words):
            kind = owner_type(words, i)
            # An initializer after the declaration could run repeatedly
            # in a loop. Require it on the declaration itself.
            if kind and words[i + 2] in ("=", ";"):
                scopes[-1][words[i + 1]] = kind
            elif kind and words[i + 2] in (",", ")"):
                parameters[words[i + 1]] = kind
        elif word == "=":
            j = i - 1
            while j >= 0 and words[j] == ")":
                j -= 1
            if j < 0 or (j and words[j - 1] in (".", ":")):
                continue
            name = words[j]
            for scope in reversed(scopes):
                if name in scope:
                    line = text.count("\n", 0, tokens[i].start()) + 1
                    yield line, f"assign local {scope[name]} {name} only at its declaration"
                    break


def check_owner_examples(texts):
    cases = [n for n in texts if n.startswith("tests/rules/") and n.endswith(".case")]
    if not cases:
        complain("tests/rules", 1, "no repository refusal tests")
    for name in cases:
        lines = texts[name].splitlines()
        marked = [i for i, line in enumerate(lines, 1) if line.endswith("// refused")]
        if len(marked) != 1 or not lines[0].startswith("// "):
            complain(name, 1, "give the diagnostic first and mark one assignment with // refused")
            continue
        expected = [(marked[0], lines[0][3:])]
        found = list(owner_errors(texts[name]))
        if found != expected:
            complain(name, 1, f"expected {expected}, got {found}")


# Consume strings and comments too, so a quoted example is never an import.
IMPORT = re.compile(
    r'\b(?:(pub)\b(?:\s|//[^\n]*)*)?use\b(?:\s|//[^\n]*)*"([^"\n]+)"|'
    + STRING_OR_COMMENT.pattern
)


def check_imports(name, text):
    for match in IMPORT.finditer(text):
        if match[2] is None:
            continue
        line = text.count("\n", 0, match.start()) + 1
        if "\\" in match[2]:
            complain(name, line, "use a literal file path without escapes")
        target = ((ROOT / name).parent / match[2]).resolve()
        after = re.sub(r"//[^\n]*", "", text[match.end():])
        if re.match(r"\s*\.\s*\*", after):
            complain(name, line, "import by name: a wildcard makes the compiler slow (N04)")
        if target == ROOT / NUCLEUS / "lock.npk":
            # N21 also applies to enclosing values. Keep every runtime
            # caller inside the nucleus until the compiler rules it out.
            if match[1] or not name.startswith((NUCLEUS, "tests/refuse/", "tests/accept/")):
                complain(name, line, "only the nucleus and compiler tests may import guards")
        if target == ROOT / DOOR and (match[1] or not name.startswith(NUCLEUS)):
            if not re.match(r"\s*\.\s*(?:DoorMismatch|\{\s*DoorMismatch\s*,?\s*\})\s*;", after):
                complain(name, line, "only DoorMismatch may leave the nucleus through door.npk")
        if target.parent == ROOT / NUCLEUS and target.name in (
            "buddy.npk", "slabs.npk", "heap.npk", "spin.npk", "deferred.npk", "lock_list.npk",
            "edits.npk", "areas.npk", "pat.npk", "preempt.npk",
        ):
            if match[1] or not name.startswith(NUCLEUS):
                complain(name, line, f"{target.name} is private to the nucleus")
        if target == ROOT / NUCLEUS / "areas.npk" and name != "src/nucleus/tokens.npk":
            if re.search(r"\b(Ticket|area_for_hold|release_held)\b", after.partition(";")[0]):
                complain(name, line, "only tokens may bind or return an area ticket")
        if target == ROOT / NUCLEUS / "hold.npk":
            reader = name in ("src/nucleus/hold_probe.npk", "src/nucleus/lock.npk")
            if match[1] or not (name == "src/nucleus/tokens.npk"
                                or reader and re.match(r"\s*\.\s*\{Hold, hold_slot\};", after)
                                or name in ("src/nucleus/lock_probe.npk", "src/nucleus/page.npk")
                                and re.match(r"\s*\.\s*\{Hold\};", after)):
                complain(name, line, "only tokens may create holds")
        if target == ROOT / NUCLEUS / "tokens.npk":
            allowed = {
                "src/nucleus/runtime.npk": "let_go",
                "src/nucleus/heap_probe.npk": "let_go",
                "src/nucleus/hold_probe.npk": "hold_area, held_address, let_go",
                "src/nucleus/lock.npk": "hold_lock",
                "src/nucleus/page.npk": "hold_page",
                "src/nucleus/page_probe.npk": "let_go",
                "src/nucleus/lock_probe.npk": "hold_area, held_address, let_go",
            }
            if match[1] or name not in allowed or not re.match(
                    r"\s*\.\s*\{" + allowed[name] + r"\};", after):
                complain(name, line, "only guards, pages, the runtime and memory probes may use tokens")
        if target == ROOT / NUCLEUS / "page_probe.npk":
            if match[1] or name != "tests/kernel/page_test.npk":
                complain(name, line, "only page_test may import the page probes")
        if target == ROOT / NUCLEUS / "unlock.npk":
            if match[1] or name != "src/nucleus/tokens.npk":
                complain(name, line, "only tokens may return guards")
        if target == ROOT / NUCLEUS / "lock_probe.npk":
            if match[1] or name != "tests/kernel/lock_test.npk":
                complain(name, line, "only lock_test may import the guard probes")
        if target == ROOT / NUCLEUS / "hold_probe.npk":
            if match[1] or name != "tests/kernel/hold_test.npk":
                complain(name, line, "only hold_test may import the hold probes")
        if target == ROOT / NUCLEUS / "area_owner.npk":
            allocator = name == "src/nucleus/areas.npk"
            reader = name in ("src/nucleus/door.npk", "src/nucleus/unwind.npk")
            if not (allocator and (not match[1] or re.match(r"\s*\.\s*\{Area, Purpose, Ticket\};", after))
                    or reader and not match[1] and re.match(r"\s*\.\s*\{Area\};", after)):
                complain(name, line, "only the area allocator may issue owners")
        if target == ROOT / NUCLEUS / "lock_context.npk":
            boot = name == "src/npkos.npk" and re.match(r"\s*\.\s*\{prepare_locks\};", after)
            probes = ("src/nucleus/list_probe.npk", "src/nucleus/hold_probe.npk",
                      "src/nucleus/lock_probe.npk")
            if match[1] or not (boot or name in probes):
                complain(name, line, "only boot code may install lock lists")
        if target == ROOT / NUCLEUS / "list_probe.npk":
            if match[1] or name != "tests/kernel/lock_lists.npk":
                complain(name, line, "only lock_lists may import the lock list probes")
        if target == ROOT / NUCLEUS / "stacks.npk":
            if match[1] or name not in (
                "src/npkos.npk", "tests/support/guarded.npk", "src/nucleus/stack_probe.npk",
            ):
                complain(name, line, "only boot code can abandon the initial stack")
        if target == ROOT / NUCLEUS / "external.npk":
            if match[1] or name not in (
                "src/nucleus/areas.npk", "src/nucleus/edits.npk", "src/nucleus/external_probe.npk",
            ):
                complain(name, line, "external mappings must go through the guarded area registry")
        if target == ROOT / NUCLEUS / "stack_probe.npk":
            if match[1] or name != "tests/kernel/stack_areas.npk":
                complain(name, line, "only stack_areas may import the stack probes")
        if target == ROOT / NUCLEUS / "heap_probe.npk":
            if match[1] or name != "tests/kernel/heap_test.npk":
                complain(name, line, "only heap_test may import the heap probes")
        if target == ROOT / NUCLEUS / "slab_probe.npk":
            if match[1] or name != "tests/kernel/slabs_test.npk":
                complain(name, line, "only slabs_test may import the slab probes")
        if target == ROOT / NUCLEUS / "table_probe.npk":
            if match[1] or name not in (
                "tests/kernel/table_test.npk", "src/nucleus/flush_probe.npk",
                "src/nucleus/area_probe.npk", "src/nucleus/stack_probe.npk",
                "src/nucleus/slab_probe.npk", "src/nucleus/heap_probe.npk",
                "src/nucleus/hold_probe.npk", "src/nucleus/list_probe.npk",
                "src/nucleus/lock_probe.npk", "src/nucleus/page_probe.npk",
            ):
                complain(name, line, "only memory tests may use the shared probes")
        if target == ROOT / NUCLEUS / "pat_probe.npk":
            if match[1] or name != "tests/kernel/pat_test.npk":
                complain(name, line, "only pat_test may import the page attribute probes")
        if target.parent == ROOT / NUCLEUS and target.name in (
            "area_probe.npk", "external_probe.npk",
        ):
            if match[1] or name != "tests/kernel/areas_test.npk":
                complain(name, line, "only areas_test may import the guarded area probes")
        if target == ROOT / NUCLEUS / "flush_probe.npk":
            if match[1] or name != "tests/kernel/flush_test.npk":
                complain(name, line, "only flush_test may import the live mapping probes")
        if target == ROOT / NUCLEUS / "frame_probe.npk":
            if match[1] or name != "tests/kernel/buddy_test.npk":
                complain(name, line, "only buddy_test may import the allocator probes")


def check_host_imports(texts):
    """Follow local imports, including re-exports and paths through other layers."""
    seen = set()

    def visit(name, parents):
        if name in seen:
            return
        seen.add(name)
        text = texts[name]
        for match in IMPORT.finditer(text):
            if match[2] is None:
                continue
            target = ((ROOT / name).parent / match[2]).resolve()
            if not target.is_relative_to(ROOT):
                continue
            relative = str(target.relative_to(ROOT))
            if relative.startswith(NUCLEUS):
                path = " -> ".join((*parents, name, relative))
                line = text.count("\n", 0, match.start()) + 1
                complain(name, line, f"host code imports the nucleus: {path}")
            elif relative in texts:
                visit(relative, (*parents, name))

    folders = ("src/formats/", "src/structures/", "tests/host/")
    for name in texts:
        if name.startswith(folders) and name.endswith(".npk"):
            visit(name, ())


def check_door(door, floor):
    named = {}
    pattern = r"^(?:pub )?fixed int64:OP_(\w+) = (\d+)i64;"
    for match in re.finditer(pattern, door, re.M):
        number = int(match[2])
        if number in named:
            complain(DOOR, door.count("\n", 0, match.start()) + 1, f"duplicate operation {number}")
        named[number] = match[1].lower()
    switch = re.search(r"switch i64 %op, label %unknown \[(.*?)\]", floor, re.S)
    if not switch:
        complain(FLOOR, 1, "npk_sys6 has no switch over %op")
        return
    built = {int(n): name for n, name in re.findall(r"i64 (\d+), label %(\w+)", switch[1])}
    for number in sorted(named.keys() | built.keys()):
        if named.get(number) != built.get(number):
            complain(
                DOOR,
                1,
                f"operation {number} is {named.get(number)} here and {built.get(number)} in {FLOOR}",
            )


def main():
    texts = {}
    for name in files():
        try:
            texts[name] = (ROOT / name).read_text(encoding="utf-8")
        except UnicodeDecodeError:
            complain(name, 1, "not UTF-8 text")
    for name, text in texts.items():
        if name != "LICENSE":
            check_text(name, text)
        if name.endswith(".md"):
            check_links(name, text, texts)
        if name.endswith(".npk"):
            check_imports(name, text)
            for line, error in owner_errors(text):
                complain(name, line, error)
            if name.startswith(("src/", "tests/")) and not name.startswith(NUCLEUS):
                check_boundary(name, text)
    check_owner_examples(texts)
    check_host_imports(texts)
    check_door(texts[DOOR], texts[FLOOR])
    if problems:
        sys.exit("\n".join(problems + [f"{len(problems)} problem{'s'[:len(problems) != 1]}"]))
    print(f"{len(texts)} files keep the rules of the repository")


main()
