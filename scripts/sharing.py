"""Check the shared object and typed accessor forms in roadmap/patterns.md."""

import posixpath
import re
from collections import defaultdict

# Keep the two closing angles of Ref<List<T>> separate. A literal stays
# one token, including any braces or comment starts inside it.
TOKEN = re.compile(
    r'(?P<comment>//[^\n]*|/\*.*?\*/)|r"[^"]*"|""".*?"""|'
    r'"(?:\\.|[^"\\])*"|`(?:\\.|[^`\\])*`|\'(?:\\.|[^\'\\])*\''
    r'|->|<-|=>|==|!=|<=|>=|\w+|\S', re.S
)


def words(text):
    return [m[0] for m in TOKEN.finditer(text) if not m.lastgroup]


class Module:
    """Keep token positions so a diagnostic points to the original source line."""

    def __init__(self, path, text):
        self.path = path
        self.tokens = []
        self.lines = []
        self.uses = []
        self.imports = {}
        self.structs = {}
        self.implementations = []
        self.functions = []
        # Match blocks and calls before inspecting any declarations.
        # Either can contain nested expressions and literals.
        ends = []
        stack = []
        self.closing = closing = {}
        last = 0
        line = 1
        for m in TOKEN.finditer(text):
            if m.lastgroup:
                continue
            line += text.count("\n", last, m.start())
            last = m.start()
            i = len(self.tokens)
            ends.append(m.end())
            self.lines.append(line)
            self.tokens.append(m[0])
            if m[0] in ("{", "("):
                stack.append(i)
            elif m[0] in ("}", ")") and stack:
                closing[stack.pop()] = i

        t = self.tokens
        for i, word in enumerate(t):
            if word == "use" and i + 1 < len(t) and t[i + 1].startswith('"'):
                public = i > 0 and t[i - 1] == "pub"
                file = t[i + 1][1:-1]
                j = i + 2
                while j < len(t) and t[j] != ";":
                    j += 1
                # Retain the source spelling for modules whose imports
                # must match a specific list of permitted names.
                suffix = text[ends[i + 1]:ends[min(j, len(t) - 1)]]
                suffix = re.sub(r"//[^\n]*|/\*.*?\*/", "", suffix, flags=re.S)
                self.uses.append((self.lines[i], public, file, suffix))
                if i + 3 < j and t[i + 2] == ".":
                    target = posixpath.join(posixpath.dirname(path), file)
                    for name in t[i + 3:j]:
                        if name not in ("{", ",", "}"):
                            self.imports[name] = posixpath.normpath(target)
            if word not in ("struct", "impl", "func") or t[i + 1:i + 2] != [":"]:
                continue
            j = i + 2
            while j < len(t) and t[j] not in ("{", ";"):
                j += 1
            if j not in closing:
                continue
            if word == "struct":
                self.structs[t[i + 2]] = (j + 1, closing[j])
            elif word == "impl" and i + 4 < j and t[i + 3] == ":":
                self.implementations.append((self.lines[i], t[i + 2], t[i + 4]))
            elif word == "func":
                self.functions.append((i, j, closing[j]))

    def fields(self, name):
        start, stop = self.structs[name]
        for i in range(start, stop):
            if self.tokens[i] == ";":
                yield self.lines[start], self.tokens[start:i]
                start = i + 1

    def method_uses(self, name, field):
        # Hidden rules out access from other modules. Within this module
        # permit calls, but no replacement, move or address of the field.
        t = self.tokens
        for i in range(len(t) - 1):
            if t[i:i + 2] != [".", field]:
                continue
            if t[i + 2:i + 3] == ["."] and t[i + 4:i + 5] == ["("]:
                continue
            j = i + 2
            while j < len(t) and t[j] == ")":
                j += 1
            at = j if t[j:j + 1] == ["="] else i
            yield self.path, self.lines[at], f"use {name}.{field} only to call a method"

    def accessors(self, shared):
        """Find raw conversions, including extra conversions without a Ref parameter."""
        t = self.tokens
        for start, brace, stop in self.functions:
            body = t[brace:stop]
            if "wild_ptr" not in body:
                continue
            # Skip func : identifier =. Test the result and all raw targets
            # independently so a mismatch cannot hide the accessor.
            header = t[start + 4:brace]
            targets = [body[i + 3] for i in range(len(body) - 3)
                       if body[i:i + 3] == ["#", "wild_ptr", "<"]]
            names = [word for word in header[:1] + targets if shared(word)]
            address = any(body[i:i + 2] == [".", "place"] for i in range(len(body)))
            if not names and "Ref" not in header and not address:
                continue
            name = names[0] if names else t[start + 2]
            parameter = header[header.index(":") + 1] if ":" in header[:-1] else ""
            prior = start - 1
            while prior >= 0 and t[prior] not in (";", "{", "}"):
                prior -= 1
            private = "pub" not in t[prior + 1:start]
            valid = private and t[start + 4:stop + 1] == accessor(name, parameter)
            yield self.lines[start], name, valid

    def pointer_stores(self, shared):
        # A fixed field still allows replacement of the *whole* value
        # through a pointer (N24). Check typed locals and parameters,
        # including a trait method's self, and direct accessor calls.
        t = self.tokens
        results = {t[i + 2]: t[i + 4] for i, brace, _ in self.functions
                   if i + 6 < brace and t[i + 5:i + 7] == ["->", "("] and shared(t[i + 4])}
        for start, brace, stop in self.functions:
            pointers = {}
            for i in range(start, stop):
                if t[i + 1:i + 3] == ["->", ":"] and shared(t[i]):
                    pointers[t[i + 3]] = t[i]
                if i <= brace or t[i] != "<-":
                    continue
                j = i + 1
                while t[j] == "(":
                    j += 1
                if t[j] == "raw" and j + 2 in self.closing:
                    target = results.get(t[j + 1])
                    j = self.closing[j + 2] + 1
                else:
                    target = pointers.get(t[j])
                    j += 1
                while j < stop and t[j] == ")":
                    j += 1
                if target and j < stop and t[j] == "=":
                    yield self.path, self.lines[j], f"cannot replace shared {target} through a pointer"


def protected(kind):
    if kind[:1] in (["hidden"], ["sealed"]):
        kind = kind[1:]
    if kind[:1] == ["fixed"]:
        return True
    # The wrapper must be the whole field. A pointer to a lock could
    # itself change without the lock, as could an optional tag.
    if len(kind) < 4 or kind[0] not in ("atomic", "Lock", "SleepLock", "Once", "Published"):
        return False
    if kind[1] != "<" or kind[-1] != ">":
        return False
    depth = 1
    for word in kind[2:-1]:
        depth += (word == "<") - (word == ">")
        if depth == 0:
            return False
    return depth == 1


def accessor(name, parameter):
    """One spelling, with arbitrary whitespace, comments and binding names."""
    return words(f"""
        {name}->(Ref<{name}>->:{parameter}) never fails {{
            if ({parameter}.place == 0i64) {{ pass raw none({parameter}); }}
            pass #wild_ptr<{name}>({parameter}.place) =>! {name}->;
        }}
    """)


def shared_errors(modules, nucleus):
    def symbol(path, name):
        # A trait can arrive through several named re-exports. The same
        # spelling in an unrelated module need not denote a shared trait.
        seen = set()
        while path in modules and name in modules[path].imports and path not in seen:
            seen.add(path)
            path = modules[path].imports[name]
        return path, name

    marked = {}
    implementations = defaultdict(list)
    for path, module in modules.items():
        for line, name, trait in module.implementations:
            key = symbol(path, name)
            entry = key, path, line
            if trait == "Shared":
                marked[key] = entry
            else:
                implementations[symbol(path, trait)].append(entry)

    published = implementations[("src/nucleus/once.npk", "OnceValue")]
    # A fixed field can still point into the starting thread's stack.
    # Follow named structures and type arguments, including nested fields.
    # Compiler refusals exercise the lifetime error itself (N28).
    roots = [(key, "job") for key, path, _ in implementations[("src/kernel/job.npk", "Job")]
             if not path.startswith("tests/refuse/")]
    roots.extend((key, "published") for key, _, _ in published)
    checked = set()
    while roots:
        key, role = roots.pop()
        if (key, role) in checked:
            continue
        checked.add((key, role))
        path, name = key
        module = modules.get(path)
        if not module or name not in module.structs:
            continue
        for number, field in module.fields(name):
            kind = field[:-2]
            if "->" in kind or any(a == "[" and b == "]" for a, b in zip(kind, kind[1:])):
                yield path, number, f"{role} field {name}.{field[-1]} must not borrow"
            for word in kind:
                child, target = symbol(path, word)
                if child in modules and target in modules[child].structs:
                    roots.append(((child, target), role))
            if role == "published" and kind[:2] == ["hidden", "dyn"] and len(kind) == 3:
                roots.extend((impl, role) for impl, _, _ in implementations[symbol(path, kind[2])])

    # Follow every trait held by a shared object, including one held by
    # another implementation. Cycles require only one check per type.
    pending = list(marked.values()) + published
    seen = set()
    while pending:
        key, declared, line = pending.pop()
        if key in seen:
            continue
        seen.add(key)
        path, name = key
        module = modules.get(path)
        if not module or name not in module.structs:
            yield declared, line, f"cannot check the fields of {name}"
            continue
        for number, field in module.fields(name):
            if len(field) < 3 or field[-2] != ":":
                yield path, number, f"cannot check a field of {name}"
                continue
            kind, member = field[:-2], field[-1]
            if len(kind) == 3 and kind[:2] == ["hidden", "dyn"]:
                pending.extend(implementations[symbol(path, kind[2])])
                yield from module.method_uses(name, member)
            elif "dyn" in kind or not protected(kind):
                yield path, number, f"{name}.{member} needs fixed, an atomic or a lock"

    found = set()
    for path, module in modules.items():
        yield from module.pointer_stores(lambda word: symbol(path, word) in seen)
        if not path.startswith(nucleus):
            continue  # The ordinary boundary check rejects every raw pointer here.
        for line, name, valid in module.accessors(lambda word: symbol(path, word) in marked):
            key = symbol(path, name)
            if key not in marked or key[0] != path or key in found or not valid:
                yield path, line, f"use the checked accessor form for {name}"
            found.add(key)
    for key in sorted(marked.keys() - found):
        _, path, line = marked[key]
        yield path, line, f"{key[1]} needs a typed accessor in its declaring module"
