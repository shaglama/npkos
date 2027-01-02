#!/usr/bin/env python3
"""Check the rules that no compiler checks. AGENTS.md explains them.

- Text files end with one newline and have no trailing blanks.
- Links between Markdown files, and to headings in them, lead somewhere.
- Only src/nucleus/ uses the parts of Nitpick that can break memory safety.
- Only the nucleus imports machine operations. Other code can name DoorMismatch.
- Frame and heap allocation, spin locks, page attributes, edits and guarded areas stay in the nucleus.
- Host tests, formats and data structures have no dependency on the nucleus.
- Nitpick modules import by name, not with a wildcard.
- A local lock, guard or reference can be assigned only at its declaration.
- Shared objects have protected fields and a typed accessor in the nucleus.
- src/nucleus/door.npk and the floor agree on the numbers of the machine's operations.
"""

import re
import subprocess
import sys
from pathlib import Path

from sharing import Module, shared_errors

ROOT = Path(__file__).resolve().parent.parent
NUCLEUS = "src/nucleus/"
DOOR = "src/nucleus/door.npk"
FLOOR = "src/floor/x86_64/floor.ll"

# Everything that takes or makes a raw pointer, or goes through the door.
UNSAFE = re.compile(
    r"#(?:wild_ptr|wild_slice|ptr_add)\b"
    r"|(?:wildx?|sys|atomic_from_ptr|string_from_bytes|alloc|alloc_managed|aalloc|calloc"
    r"|ralloc|dalloc|mcpy|mmov|memset|clone_exec|wild_release_all|wildx_\w+)\b"
)


# Only these callers can request a refill from the reserved frames.
RESERVE_IMPORTS = {
    "buddy.npk": (r"\bslab_frame\b", ("src/nucleus/slabs.npk",)),
    "slabs.npk": (r"\bsmall_block\b", ("src/nucleus/heap.npk", "src/nucleus/cells.npk")),
    "heap.npk": (r"\bcompiler_(take|resize)\b", ("src/nucleus/runtime.npk",)),
}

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


def boundary_errors(module):
    prior = None
    for number, word in zip(module.lines, module.tokens):
        # The compiler allows spaces and comments between # and wild_ptr.
        if prior == "#" and UNSAFE.fullmatch("#" + word):
            yield number, f"`#{word}` belongs in {NUCLEUS}"
        elif prior != "." and UNSAFE.fullmatch(word):
            yield number, f"`{word}` belongs in {NUCLEUS}"
        prior = word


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
                if i and words[i - 1] in (
                        "Held", "HeldPair", "Lock", "Ref", "SleepHeld", "SleepLock", "Once"):
                    return words[i - 1]
                break
    return None


def owner_errors(module):
    # N21. A whole store through a pointer is already refused for
    # structures containing atomics. A direct assignment is allowed.
    words = module.tokens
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
        elif word == "@":
            # N25. A field address through an unnamed dereference can
            # lose the borrow of the owner behind the call.
            j = i + 1
            while j < len(words) and words[j] == "(":
                j += 1
            if j < len(words) and words[j] == "<-":
                j += 1
                while j < len(words) and words[j] == "(":
                    j += 1
                if j < len(words) and words[j] in ("raw", "relay"):
                    yield module.lines[i], "name the returned pointer before taking the address of its contents"
        elif word == "=":
            j = i - 1
            while j >= 0 and words[j] == ")":
                j -= 1
            if j < 0 or (j and words[j - 1] in (".", ":")):
                continue
            name = words[j]
            for scope in reversed(scopes):
                if name in scope:
                    yield module.lines[i], f"assign local {scope[name]} {name} only at its declaration"
                    break


def parse(sources):
    return {path: Module(path, text) for path, text in sources.items()}


def ownership_errors(modules):
    for path, module in modules.items():
        for line, error in owner_errors(module):
            yield path, line, error
        if path.startswith(("src/", "tests/")) and not path.startswith(NUCLEUS):
            for line, error in boundary_errors(module):
                yield path, line, error
    yield from shared_errors(modules, NUCLEUS)


def example_sources(name, text):
    """A case can describe several modules. Preserve the original line numbers."""
    files = list(re.finditer(r"^// file (\S+\.npk)$", text, re.M))
    if not files:
        return {name: text}
    sources = {}
    for i, part in enumerate(files):
        stop = files[i + 1].start() if i + 1 < len(files) else len(text)
        padding = "\n" * text.count("\n", 0, part.start())
        sources[part[1]] = padding + text[part.start():stop]
    return sources


def check_owner_examples(texts):
    cases = [n for n in texts if n.startswith("tests/rules/") and n.endswith(".case")]
    if not cases:
        complain("tests/rules", 1, "no repository refusal tests")
    for name in cases:
        lines = texts[name].splitlines()
        marked = [i for i, line in enumerate(lines, 1) if line.endswith("// refused")]
        if len(marked) != 1 or not lines[0].startswith("// "):
            complain(name, 1, "give the diagnostic first and mark one line with // refused")
            continue
        expected = [(marked[0], lines[0][3:])]
        sources = example_sources(name, texts[name])
        modules = parse(sources)
        found = [(line, error) for _, line, error in ownership_errors(modules)]
        # Ownership fixtures can use private imports to isolate a single
        # diagnostic. Import fixtures also exercise the real path checks.
        if "// check imports" in lines:
            for path, module in modules.items():
                check_imports(path, module, lambda _, line, error: found.append((line, error)))
        if found != expected:
            complain(name, 1, f"expected {expected}, got {found}")


def check_imports(name, module, complain=complain):
    for line, public, file, after in module.uses:
        if "\\" in file:
            complain(name, line, "use a literal file path without escapes")
        target = ((ROOT / name).parent / file).resolve()
        if re.match(r"\s*\.\s*\*", after):
            complain(name, line, "import by name: a wildcard makes the compiler slow (N04)")
        if target == ROOT / NUCLEUS / "shared/samples.npk":
            if public or name not in ("tests/accept/references.npk", "tests/refuse/drop_reference.npk"):
                complain(name, line, "only the compiler examples may import the shared samples")
        if target == ROOT / NUCLEUS / "shared/ref_probe.npk":
            if public or name != "tests/kernel/ref_test.npk":
                complain(name, line, "only ref_test may import the reference probes")
        if target == ROOT / NUCLEUS / "cells.npk":
            allowed = {
                "src/nucleus/ref.npk": ("{Shared}", "{cell_new, cell_place, cell_count, share_cell}"),
                "src/nucleus/tokens.npk": ("{return_cell}",),
                "src/nucleus/shared/ref_probe.npk": ("{add_owner}",),
            }
            names = after.strip().removeprefix(".").removesuffix(";")
            if names not in allowed.get(name, ()) or public and names != "{Shared}":
                complain(name, line, "only references and token cleanup may manage cells")
        if target.parent == ROOT / NUCLEUS and target.name in ("lock.npk", "sleep_lock.npk", "ref.npk"):
            if target.name == "lock.npk" and name != "src/nucleus/switching.npk" and re.search(
                    r"\bseed_gate\b", after.partition(";")[0]):
                complain(name, line, "only the switcher may initialize scheduler guards")
            # N21 also applies to enclosing values. Keep every runtime
            # caller inside the nucleus until the compiler rules it out.
            if public or not name.startswith((NUCLEUS, "tests/refuse/", "tests/accept/")):
                complain(name, line, "only the nucleus and compiler tests may import guards or references")
        if target == ROOT / DOOR and (public or not name.startswith(NUCLEUS)):
            if not re.match(r"\s*\.\s*(?:DoorMismatch|\{\s*DoorMismatch\s*,?\s*\})\s*;", after):
                complain(name, line, "only DoorMismatch may leave the nucleus through door.npk")
        if target.parent == ROOT / NUCLEUS and target.name in (
            "buddy.npk", "slabs.npk", "heap.npk", "spin.npk", "deferred.npk", "lock_list.npk",
            "edits.npk", "areas.npk", "pat.npk", "preempt.npk", "reserve.npk",
        ):
            if public or not name.startswith(NUCLEUS):
                complain(name, line, f"{target.name} is private to the nucleus")
        if target.parent == ROOT / NUCLEUS and target.name in RESERVE_IMPORTS:
            pattern, clients = RESERVE_IMPORTS[target.name]
            if name not in clients and re.search(pattern, after.partition(";")[0]):
                complain(name, line, "only small compiler blocks and cells may use the reserve")
        if target == ROOT / NUCLEUS / "container_probe.npk":
            if public or name != "src/nucleus/reserve_probe.npk":
                complain(name, line, "only reserve_probe may import the container probes")
        if target == ROOT / NUCLEUS / "reserve_probe.npk":
            if public or name != "tests/kernel/reserve_test.npk":
                complain(name, line, "only reserve_test may import the reserve probes")
        if target == ROOT / NUCLEUS / "areas.npk" and name != "src/nucleus/tokens.npk":
            if re.search(r"\b(Ticket|area_for_hold|release_held)\b", after.partition(";")[0]):
                complain(name, line, "only tokens may bind or return an area ticket")
        if target == ROOT / NUCLEUS / "hold.npk":
            reader = name in ("src/nucleus/hold_probe.npk", "src/nucleus/lock.npk",
                              "src/nucleus/sleep_lock.npk", "src/nucleus/ref.npk", "src/nucleus/reserve.npk",
                              "src/nucleus/storage.npk")
            if public or not (name == "src/nucleus/tokens.npk"
                                or reader and re.match(r"\s*\.\s*\{Hold, hold_slot\};", after)
                                or name in ("src/nucleus/lock_probe.npk", "src/nucleus/page.npk",
                                            "src/nucleus/preempt_probe.npk", "src/nucleus/wait.npk")
                                and re.match(r"\s*\.\s*\{Hold\};", after)):
                complain(name, line, "only tokens may create holds")
        if target == ROOT / NUCLEUS / "tokens.npk":
            allowed = {
                "src/nucleus/runtime.npk": "let_go",
                "src/nucleus/heap_probe.npk": "let_go",
                "src/nucleus/hold_probe.npk": "hold_area, held_address, let_go",
                "src/nucleus/lock.npk": "hold_lock",
                "src/nucleus/sleep_lock.npk": "hold_sleep",
                "src/nucleus/wait.npk": "hold_wait",
                "src/nucleus/page.npk": "hold_page",
                "src/nucleus/ref.npk": "hold_cell",
                "src/nucleus/reserve.npk": "hold_block",
                "src/nucleus/storage.npk": "hold_bytes",
                "src/nucleus/page_probe.npk": "let_go",
                "src/nucleus/reserve_probe.npk": "let_go",
                "src/nucleus/lock_probe.npk": "hold_area, held_address, let_go",
                "src/nucleus/sleep_probe.npk": "let_go",
                "src/nucleus/preempt_probe.npk": "hold_area",
            }
            if public or name not in allowed or not re.match(
                    r"\s*\.\s*\{" + allowed[name] + r"\};", after):
                complain(name, line, "only owners, the runtime and memory probes may use tokens")
        if target == ROOT / NUCLEUS / "page.npk" and re.search(r"\bshared_address\b", after):
            if public or name != "src/nucleus/kvm.npk":
                complain(name, line, "only the KVM clock may take a shared page address")
        if target == ROOT / NUCLEUS / "rtc.npk":
            clock = name == "src/kernel/time.npk" and after.strip() == ".{start_wall, wall_time};"
            test = name == "tests/kernel/clock_test.npk" and after.strip() == ".{set_wall};"
            if not (clock and public or test and not public):
                complain(name, line, "use kernel time, only clock_test may set wall time")
        if target == ROOT / NUCLEUS / "kvm.npk":
            if public or name not in ("src/nucleus/clock.npk", "src/kernel/time.npk",
                                      "src/nucleus/kvm_probe.npk"):
                complain(name, line, "only clock code may import KVM operations")
            if name != "src/nucleus/kvm_probe.npk" and re.search(r"\bregistered\b", after):
                complain(name, line, "only the KVM probe may supply clock callbacks")
        if target == ROOT / NUCLEUS / "kvm_probe.npk":
            if public or name != "tests/kernel/clock_test.npk":
                complain(name, line, "only clock_test may import the KVM probe")
        if target == ROOT / NUCLEUS / "loader_probe.npk":
            if public or name != "tests/kernel/loader_test.npk":
                complain(name, line, "only loader_test may import the loader probe")
        if target == ROOT / NUCLEUS / "page_probe.npk":
            if public or name != "tests/kernel/page_test.npk":
                complain(name, line, "only page_test may import the page probes")
        if target == ROOT / NUCLEUS / "unlock.npk":
            if public or name != "src/nucleus/tokens.npk":
                complain(name, line, "only tokens may return guards")
        if target == ROOT / NUCLEUS / "lock_probe.npk":
            if public or name != "tests/kernel/lock_test.npk":
                complain(name, line, "only lock_test may import the guard probes")
        if target == ROOT / NUCLEUS / "once.npk":
            if public or not name.startswith((NUCLEUS, "tests/refuse/", "tests/accept/")):
                complain(name, line, "only the nucleus and compiler tests may import once.npk")
        if target == ROOT / NUCLEUS / "once_probe.npk":
            if public or name != "tests/kernel/once_test.npk":
                complain(name, line, "only once_test may import the initialization probes")
        if target == ROOT / NUCLEUS / "sleep_probe.npk":
            if public or name != "tests/kernel/sleep_lock_test.npk":
                complain(name, line, "only sleep_lock_test may import the sleeping guard probes")
        if target == ROOT / NUCLEUS / "hold_probe.npk":
            if public or name != "tests/kernel/hold_test.npk":
                complain(name, line, "only hold_test may import the hold probes")
        if target == ROOT / NUCLEUS / "area_owner.npk":
            allocator = name == "src/nucleus/areas.npk"
            reader = name in ("src/nucleus/door.npk", "src/nucleus/unwind.npk")
            if not (allocator and (not public or re.match(r"\s*\.\s*\{Area, Purpose, Ticket\};", after))
                    or reader and not public and re.match(r"\s*\.\s*\{Area\};", after)):
                complain(name, line, "only the area allocator may issue owners")
        if target == ROOT / NUCLEUS / "lock_context.npk":
            boot = name == "src/npkos.npk" and re.match(r"\s*\.\s*\{prepare_locks\};", after)
            probes = ("src/nucleus/list_probe.npk", "src/nucleus/hold_probe.npk",
                      "src/nucleus/lock_probe.npk", "src/nucleus/shared/ref_probe.npk",
                      "src/nucleus/reserve_probe.npk", "src/nucleus/thread_stack_probe.npk",
                      "src/nucleus/switch_probe.npk", "src/nucleus/job_probe.npk",
                      "src/nucleus/turns_probe.npk", "src/nucleus/preempt_probe.npk",
                      "src/nucleus/wait_probe.npk", "src/nucleus/sleep_probe.npk",
                      "src/nucleus/once_probe.npk")
            probe = name in probes and re.match(
                r"\s*\.\s*\{prepare_locks, retire_locks\};", after
            )
            contexts = name == "src/nucleus/threads.npk" and re.match(
                r"\s*\.\s*\{boot_context, boot_slot, new_list, give_list, install, idle\};", after
            )
            if public or not (boot or probe or contexts):
                complain(name, line, "only boot and thread code may install lock lists")
        if target == ROOT / NUCLEUS / "threads.npk":
            probe = name == "src/nucleus/thread_stack_probe.npk" and re.match(
                r"\s*\.\s*\{Context, adopt_boot, new_context, retire_context, "
                r"show_context, leave_context\};", after
            )
            switching = name == "src/nucleus/switching.npk" and re.match(
                r"\s*\.\s*\{\s*Context, adopt_boot, new_context, retire_context, "
                r"show_context, leave_context, can_leave\s*\};", after
            )
            if public or not (name == "src/nucleus/reserve_probe.npk" or probe or switching):
                complain(name, line, "only reserve_probe may select contexts on the boot stack")
        if target == ROOT / "src/structures/thread_state.npk" and re.search(r"\bthread_init\b", after):
            if public or name != "src/nucleus/switching.npk":
                complain(name, line, "only the live thread group initializes a table in place")
        if target == ROOT / NUCLEUS / "schedule.npk":
            if public or name != "src/nucleus/switching.npk":
                complain(name, line, "only the switcher may commit a ready thread")
        if target == ROOT / NUCLEUS / "wait.npk":
            probe = name in ("src/nucleus/wait_probe.npk", "src/nucleus/turns_probe.npk",
                             "src/nucleus/sleep_probe.npk", "src/nucleus/once.npk") and re.match(
                r"\s*\.\s*\{WaitList, Registration, wait_list\};", after
            )
            jobs = name == "src/nucleus/jobs.npk" and re.match(r"\s*\.\s*\{WaitList\};", after)
            examples = {
                "tests/accept/wait_owner.npk": "Registration, WakeId, wait_id",
                "tests/refuse/wait_moved.npk": "Registration",
                "tests/refuse/zero_wake_id.npk": "WakeId",
            }
            example = name in examples and after.strip() == ".{" + examples[name] + "};"
            race = name == "src/nucleus/wait_race.npk" and re.match(
                r"\s*\.\s*\{WaitList, Registration, WakeId, Reason, wait_list, wait_id\};", after
            )
            if public or not (probe or race or jobs or example or name == "src/nucleus/switching.npk"):
                complain(name, line, "only the scheduler and wait tests may use waits")
        if target == ROOT / NUCLEUS / "wait_race.npk":
            if public or name != "src/nucleus/wait_probe.npk":
                complain(name, line, "only the wait probe may run wait races")
        if target == ROOT / NUCLEUS / "wait_probe.npk":
            if public or name != "tests/kernel/wait_test.npk":
                complain(name, line, "only wait_test may import the wait probe")
        if target == ROOT / NUCLEUS / "preempt_probe.npk":
            if public or name != "tests/kernel/preempt_test.npk":
                complain(name, line, "only preempt_test may import the timer switch probe")
        if target == ROOT / NUCLEUS / "turns_probe.npk":
            if public or name != "tests/kernel/turns_test.npk":
                complain(name, line, "only turns_test may import the ready queue probe")
        if target == ROOT / NUCLEUS / "switching.npk":
            pair = name == "src/nucleus/switch_probe.npk" and re.match(
                r"\s*\.\s*\{begin_pair, transfer, arrive, reap_previous, end_group\};", after
            )
            jobs = name == "src/nucleus/job_probe.npk" and re.match(
                r"\s*\.\s*\{\s*begin_group, thread_start, run_next, yield_turn, thread_join, "
                r"join_shared, end_group\s*\};", after
            )
            turns = name == "src/nucleus/turns_probe.npk" and re.match(
                r"\s*\.\s*\{\s*begin_group, thread_start, run_next, yield_turn, charge, "
                r"park, wake, stale_choice, end_group,\s*"
                r"wait_begin, wait_add, wait_sleep, wake_one, wake_all, link_count, thread_join\s*\};",
                after
            )
            timer = name == "src/nucleus/preempt_probe.npk" and re.match(
                r"\s*\.\s*\{\s*begin_group, thread_start, run_next, yield_turn, idle_once, "
                r"park, wake, end_group\s*\};", after
            )
            waits = name == "src/nucleus/wait_probe.npk" and re.match(
                r"\s*\.\s*\{\s*begin_group, thread_start, run_next, yield_turn, end_group,\s*"
                r"wait_begin, wait_add, wait_sleep, wait_with_hook, wake_one, wake_all, join_shared, "
                r"thread_join\s*\};", after
            )
            race = name == "src/nucleus/wait_race.npk" and re.match(
                r"\s*\.\s*\{\s*thread_start, run_next, thread_join, wait_interruptible, wait_add, "
                r"wait_event,\s*wait_event_hook, wake_attempt, request_stop, wake_one, wake_all, "
                r"link_count\s*\};", after
            )
            sleeping = name == "src/nucleus/sleep_probe.npk" and re.match(
                r"\s*\.\s*\{\s*begin_group, thread_start, run_next, yield_turn, end_group,\s*"
                r"wait_begin, wait_sleep, wake_one, request_stop, wake\s*\};", after
            )
            lock = name == "src/nucleus/sleep_lock.npk" and after.strip() == ".{wait_for_lock};"
            once = {
                "src/nucleus/once_probe.npk": "begin_group, thread_start, run_next, yield_turn, end_group",
                "src/nucleus/once.npk": "worker_identity, wait_begin, wait_sleep, wake_all, link_count",
            }
            allowed = name in once and after.strip() == ".{" + once[name] + "};"
            if public or not (pair or jobs or turns or timer or waits or race or sleeping or lock or allowed):
                complain(name, line, "only the thread probes may dispatch threads")
        if target == ROOT / NUCLEUS / "jobs.npk":
            probe = name == "src/nucleus/job_probe.npk" and re.match(
                r"\s*\.\s*\{Outcome, Join, box_job, finished\};", after
            )
            turns = name in ("src/nucleus/turns_probe.npk", "src/nucleus/preempt_probe.npk",
                             "src/nucleus/wait_probe.npk", "src/nucleus/wait_race.npk",
                             "src/nucleus/sleep_probe.npk", "src/nucleus/once_probe.npk")
            turns = turns and re.match(
                r"\s*\.\s*\{Join, box_job, finished\};", after
            )
            example = name in ("tests/accept/join_owner.npk", "tests/refuse/join_moved.npk")
            example = example and re.match(r"\s*\.\s*\{Join\};", after)
            if public or not (name == "src/nucleus/switching.npk" or probe or turns or example):
                complain(name, line, "only the switcher may assign and run jobs")
        if target == ROOT / NUCLEUS / "job_probe.npk":
            if public or name != "tests/kernel/threads_test.npk":
                complain(name, line, "only threads_test may import the job probe")
        if target == ROOT / NUCLEUS / "switch_probe.npk":
            if public or name != "tests/kernel/threads_test.npk":
                complain(name, line, "only threads_test may import the switch probe")
        if target == ROOT / NUCLEUS / "thread_stack_probe.npk":
            if public or name != "tests/kernel/thread_stacks.npk":
                complain(name, line, "only thread_stacks may import the thread stack probes")
        if target == ROOT / NUCLEUS / "unwind.npk" and re.search(r"\bwalk\b", after):
            if public or name != "src/nucleus/thread_stack_probe.npk":
                complain(name, line, "only the thread stack probe may walk synthetic frames")
        if target == ROOT / NUCLEUS / "list_probe.npk":
            if public or name != "tests/kernel/lock_lists.npk":
                complain(name, line, "only lock_lists may import the lock list probes")
        if target == ROOT / NUCLEUS / "stacks.npk":
            boot = name in (
                "src/npkos.npk", "tests/support/guarded.npk", "src/nucleus/stack_probe.npk",
            ) and re.match(r"\s*\.\s*\{enter_stacks\};", after)
            contexts = name == "src/nucleus/threads.npk" and re.match(
                r"\s*\.\s*\{new_stack, free_stack, publish_stack, withdraw_stack\};", after
            )
            minimum = name == "src/nucleus/switching.npk" and re.match(
                r"\s*\.\s*\{stack_minimum\};", after
            )
            if public or not (boot or contexts or minimum):
                complain(name, line, "only boot and thread code may manage stacks")
        if target == ROOT / NUCLEUS / "scheduler_tick.npk":
            allowed = {
                "src/nucleus/switching.npk": ".{commit_tick};",
                "src/nucleus/preempt_probe.npk": ".{prepare_tick, begin_tick, takeover};",
            }
            if public or after.strip() != allowed.get(name):
                complain(name, line, "only the switcher and preemption test may run the tick")
        if target == ROOT / NUCLEUS / "pic.npk" and re.search(
                r"\b(pic_borrow|pic_return)\b", after.partition(";")[0]):
            if public or name != "src/nucleus/scheduler_tick.npk":
                complain(name, line, "only the scheduler tick may borrow counter zero")
        if target == ROOT / NUCLEUS / "apic.npk":
            tick = name == "src/nucleus/scheduler_tick.npk" and after.strip() == (
                ".{start_apic, route_pic};"
            )
            if public or not (tick or name == "src/nucleus/apic_probe.npk"):
                complain(name, line, "only the APIC probe and scheduler tick may start the controller")
        if target == ROOT / NUCLEUS / "apic_probe.npk":
            if public or name != "tests/kernel/apic_test.npk":
                complain(name, line, "only apic_test may import the APIC probe")
        if target == ROOT / NUCLEUS / "local_irq.npk":
            handler = name == "src/nucleus/trap.npk" and re.match(
                r"\s*\.\s*\{local_handle\};", after
            )
            if public or not handler:
                complain(name, line, "local registers belong to the APIC and its interrupt handler")
        if target == ROOT / NUCLEUS / "apic_timer.npk":
            handler = name == "src/nucleus/local_irq.npk" and re.match(
                r"\s*\.\s*\{timer_interrupt\};", after
            )
            tick = name == "src/nucleus/scheduler_tick.npk" and after.strip() == (
                ".{timer_start, timer_set, timer_cancel};"
            )
            if public or not (handler or tick or name == "src/nucleus/apic_probe.npk"):
                complain(name, line, "the local timer belongs to the APIC and its interrupt handler")
        if target == ROOT / NUCLEUS / "apic_io.npk":
            if public or name not in (
                "src/nucleus/apic.npk", "src/nucleus/apic_probe.npk",
                "src/nucleus/apic_timer.npk", "src/nucleus/local_irq.npk",
            ):
                complain(name, line, "local registers belong to the APIC and its interrupt handler")
        if target == ROOT / NUCLEUS / "areas.npk" and re.search(r"\barea_for_apic\b", after):
            if name not in ("src/nucleus/apic.npk", "src/nucleus/apic_probe.npk"):
                complain(name, line, "only the APIC may reserve its register page")
        if target == ROOT / NUCLEUS / "external.npk":
            if public or name not in (
                "src/nucleus/areas.npk", "src/nucleus/edits.npk", "src/nucleus/external_probe.npk",
            ):
                complain(name, line, "external mappings must go through the guarded area registry")
        if target == ROOT / NUCLEUS / "stack_probe.npk":
            if public or name != "tests/kernel/stack_areas.npk":
                complain(name, line, "only stack_areas may import the stack probes")
        if target == ROOT / NUCLEUS / "heap_probe.npk":
            if public or name != "tests/kernel/heap_test.npk":
                complain(name, line, "only heap_test may import the heap probes")
        if target == ROOT / NUCLEUS / "text_probe.npk":
            if public or name != "tests/kernel/text_test.npk":
                complain(name, line, "only text_test may count text blocks")
        if target == ROOT / NUCLEUS / "slab_probe.npk":
            if public or name != "tests/kernel/slabs_test.npk":
                complain(name, line, "only slabs_test may import the slab probes")
        if target == ROOT / NUCLEUS / "edits.npk" and re.search(r"\bprogram_root\b", after):
            if public or name != "src/nucleus/copy_probe.npk":
                complain(name, line, "only the copy probe may create a program root")
        if target == ROOT / DOOR and re.search(r"\bprepare_smap\b", after):
            if public or name != "src/nucleus/tables.npk":
                complain(name, line, "only root activation may select the SMAP instructions")
        if target == ROOT / DOOR and re.search(
                r"\bOP_(COPY_(IN|OUT)_NOW|OUTSIDE_(PEEK|EXCHANGE))\b", after):
            if public or name != "src/nucleus/program_memory.npk":
                complain(name, line, "only program_memory may issue program copies")
        if target == ROOT / NUCLEUS / "copy_probe.npk":
            if public or name != "tests/kernel/copy_test.npk":
                complain(name, line, "only copy_test may import the program copy probes")
        if target == ROOT / NUCLEUS / "table_probe.npk":
            if (name in ("src/nucleus/kvm_probe.npk", "src/nucleus/copy_probe.npk")
                    and not public and after.strip() == ".{available};"):
                continue
            if public or name not in (
                "tests/kernel/table_test.npk", "src/nucleus/flush_probe.npk",
                "src/nucleus/area_probe.npk", "src/nucleus/stack_probe.npk",
                "src/nucleus/slab_probe.npk", "src/nucleus/heap_probe.npk",
                "src/nucleus/hold_probe.npk", "src/nucleus/list_probe.npk",
                "src/nucleus/lock_probe.npk", "src/nucleus/page_probe.npk",
                "src/nucleus/shared/ref_probe.npk", "src/nucleus/reserve_probe.npk",
                "src/nucleus/thread_stack_probe.npk", "src/nucleus/job_probe.npk",
            ):
                complain(name, line, "only memory tests may use the shared probes")
        if target == ROOT / NUCLEUS / "pat_probe.npk":
            if public or name != "tests/kernel/pat_test.npk":
                complain(name, line, "only pat_test may import the page attribute probes")
        if target.parent == ROOT / NUCLEUS and target.name in (
            "area_probe.npk", "external_probe.npk",
        ):
            if public or name != "tests/kernel/areas_test.npk":
                complain(name, line, "only areas_test may import the guarded area probes")
        if target == ROOT / NUCLEUS / "flush_probe.npk":
            if public or name != "tests/kernel/flush_test.npk":
                complain(name, line, "only flush_test may import the live mapping probes")
        if target == ROOT / NUCLEUS / "frame_probe.npk":
            if public or name != "tests/kernel/buddy_test.npk":
                complain(name, line, "only buddy_test may import the allocator probes")


def check_host_imports(modules):
    """Follow local imports, including re-exports and paths through other layers."""
    seen = set()

    def visit(name, parents):
        if name in seen:
            return
        seen.add(name)
        for line, _, file, _ in modules[name].uses:
            target = ((ROOT / name).parent / file).resolve()
            if not target.is_relative_to(ROOT):
                continue
            relative = str(target.relative_to(ROOT))
            if relative.startswith(NUCLEUS):
                path = " -> ".join((*parents, name, relative))
                complain(name, line, f"host code imports the nucleus: {path}")
            elif relative in modules:
                visit(relative, (*parents, name))

    folders = ("src/formats/", "src/structures/", "tests/host/")
    for name in modules:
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
    modules = parse({name: text for name, text in texts.items() if name.endswith(".npk")})
    for name, module in modules.items():
        check_imports(name, module)
    for name, line, error in ownership_errors(modules):
        complain(name, line, error)
    check_owner_examples(texts)
    check_host_imports(modules)
    check_door(texts[DOOR], texts[FLOOR])
    if problems:
        sys.exit("\n".join(problems + [f"{len(problems)} problem{'s'[:len(problems) != 1]}"]))
    print(f"{len(texts)} files keep the rules of the repository")


main()
