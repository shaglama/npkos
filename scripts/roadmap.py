#!/usr/bin/env python3
"""Read the plan in roadmap/ and keep it consistent.

    scripts/roadmap.py            check it; scripts/test.sh does this
    scripts/roadmap.py next       the cards that can be started now, those of the nearest version first
    scripts/roadmap.py show M3.4  one card, what it builds on and what waits for it
    scripts/roadmap.py progress   how far each milestone and each version is

roadmap/README.md explains what a card is.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLAN = ROOT / "roadmap"
OVERVIEW = PLAN / "README.md"
CALLS = PLAN / "syscalls.tsv"

# In this order. Those in brackets may be missing; "As built" has to be there once a card is done.
FIELDS = ["After", "Files", "[Read]", "Do", "Done when", "Must catch", "State", "[As built]"]
STATE = re.compile(r"open|in work \([\w./#-]+\)|done \(#\d+\)")
CARD = r"M\d+\.\d+"
LIST = rf"{CARD}(?:, {CARD})*"

problems = []


def complain(path, line, text):
    problems.append(f"{path.relative_to(ROOT)}:{line}: {text}")


class Card:
    def __init__(self, name, title, path, line):
        self.name, self.title, self.path, self.line = name, title, path, line
        self.milestone, self.number = map(int, name[1:].split("."))
        self.lines, self.fields, self.after = [], {}, []

    @property
    def order(self):
        return self.milestone, self.number

    @property
    def anchor(self):
        """The name that GitHub gives to the card's heading."""
        return re.sub(r"[^\w\- ]", "", f"{self.name} {self.title}".lower()).replace(" ", "-")

    def text(self):
        return "\n".join(self.lines).strip()

    def state(self):
        return self.fields.get("State", "").strip()

    def done(self):
        return self.state().startswith("done")


def read_steps():
    """The cards by name, and the titles of the milestones by number."""
    cards, titles = {}, {}
    for path in sorted(PLAN.glob("steps/*.md")):
        lines = path.read_text(encoding="utf-8").split("\n")
        file_name = re.fullmatch(r"(\d\d)-[a-z0-9-]+\.md", path.name)
        title = re.fullmatch(r"# M(\d+): (.+)", lines[0])
        if not file_name or not title or int(file_name[1]) != int(title[1]):
            complain(path, 1, "the file is NN-name.md, and its first line `# MN: Title` with the same number")
            continue
        milestone = int(title[1])
        titles[milestone] = title[2]
        card = None
        for number, line in enumerate(lines, 1):
            heading = re.fullmatch(rf"### ({CARD}) (.+)", line)
            if heading:
                card = Card(heading[1], heading[2], path, number)
                expected = f"M{milestone}.{sum(c.milestone == milestone for c in cards.values()) + 1}"
                if card.name != expected:
                    complain(path, number, f"this card should be {expected}")
                cards[card.name] = card
            elif re.match(r"##? ", line):
                card = None
            elif line.startswith("###"):
                complain(path, number, "a heading of this size is a card: `### M3.4 Title`")
            elif card:
                card.lines.append(line)
    return cards, titles


def check_card(card):
    names = [field.strip("[]") for field in FIELDS]
    found = []
    for line in card.lines:
        field = re.fullmatch(rf"\*\*({'|'.join(names)})\*\* (.+)", line)
        if field:
            found.append(field[1])
            card.fields[field[1]] = field[2]
    for field in FIELDS:
        if not field.startswith("[") and field not in found:
            complain(card.path, card.line, f"{card.name} has no line that starts with **{field}**")
    if found != sorted(set(found), key=names.index):
        complain(card.path, card.line, f"{card.name}: the fields are {', '.join(names)}, in this order")
    if not STATE.fullmatch(card.state()):
        complain(card.path, card.line, f"{card.name}: the state is `open`, `in work (branch)` or `done (#12)`")
    if card.done() and "As built" not in found:
        complain(card.path, card.line, f"{card.name} is done, so it needs **As built**")

    after = card.fields.get("After", "").strip()
    if after != "nothing":
        card.after = re.findall(CARD, after)
        if not re.fullmatch(LIST, after):
            complain(card.path, card.line, f"{card.name}: **After** is `nothing` or a list like `M1.2, M1.5`")


def check_dependencies(card, cards):
    # A prerequisite in the same milestone can have a higher number.
    # Read every State before deciding whether a prerequisite is done.
    for name in card.after:
        if name not in cards:
            complain(card.path, card.line, f"{card.name} comes after {name}, which does not exist")
        elif cards[name].milestone > card.milestone:
            complain(card.path, card.line, f"{card.name} comes after {name}, which is in a later milestone")
        elif card.done() and not cards[name].done():
            complain(card.path, card.line, f"{card.name} is done, but {name} is not")


def with_all_before(names, cards):
    """These cards and everything they build on, directly or not."""
    found, open_ones = set(), [name for name in names if name in cards]
    while open_ones:
        name = open_ones.pop()
        if name not in found:
            found.add(name)
            open_ones += [before for before in cards[name].after if before in cards]
    return found


def check_circles(cards):
    for card in cards.values():
        if card.name in with_all_before(card.after, cards):
            complain(card.path, card.line, f"{card.name} waits for itself, directly or through others")


def check_mentions(cards):
    """Every card that a text names exists, and a link with a card's name leads to that card."""
    texts = [ROOT / "README.md", ROOT / "AGENTS.md", *sorted(ROOT.glob("research/**/*.md"))]
    for path in texts + sorted(PLAN.glob("**/*.md")):
        for number, line in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
            for name in re.findall(rf"\b{CARD}\b", line):
                if name not in cards:
                    complain(path, number, f"there is no card {name}")
            for name, target in re.findall(rf"\[({CARD})\]\(([^)]*)\)", line):
                card = cards.get(name)
                file, _, anchor = target.partition("#")
                if card and file and (path.parent / file).resolve() != card.path:
                    complain(path, number, f"{name} is in {card.path.name}, and this link leads to {file}")
                elif card and anchor != card.anchor and (anchor or not file or path == card.path):
                    complain(path, number, f"the link to {name} should end with #{card.anchor}")


def check_calls(cards):
    """Every system call of Linux has a card, or an answer that says why not."""
    if not CALLS.exists():
        return
    seen = {}
    for number, line in enumerate(CALLS.read_text(encoding="utf-8").strip().split("\n")[1:], 2):
        fields = line.split("\t")
        if len(fields) not in (4, 5):
            complain(CALLS, number, "number, name, programs, card, and a note if there is something to say")
            continue
        call, name, _, card, note = (fields + [""])[:5]
        if call in seen:
            complain(CALLS, number, f"{call} is there twice")
        seen[call] = name
        if card not in cards and not (card == "-" and note):
            complain(CALLS, number, f"{name} needs a card that exists, or `-` and a reason")


def check_milestones(cards, titles):
    """The table of milestones has all of them, with their titles and the number of their cards."""
    rows = {}
    for number, line in enumerate(OVERVIEW.read_text(encoding="utf-8").split("\n"), 1):
        row = re.match(r"(\| \[M\d+ [^]]+\]\((steps/[^)]+)\) \| \d+ \|)", line)
        if row:
            rows[row[2]] = number, row[1]
    for path in sorted(PLAN.glob("steps/*.md")):
        milestone, file = int(path.name[:2]), f"steps/{path.name}"
        count = sum(c.milestone == milestone for c in cards.values())
        expected = f"| [M{milestone} {titles.get(milestone)}]({file}) | {count} |"
        number, found = rows.get(file, (1, ""))
        if found != expected:
            complain(OVERVIEW, number, f"the table of milestones needs a line that begins with {expected}")


def read_versions(cards):
    """The names of the versions in their order, and the version of each card: the first one that needs it."""
    versions, version_of = [], {}
    section = ""
    for number, line in enumerate(OVERVIEW.read_text(encoding="utf-8").split("\n"), 1):
        if line.startswith("## "):
            section = line
        row = re.fullmatch(r"\| \*\*(.+?)\*\* \| .+ \| (.*) \|", line)
        if section != "## Versions" or not row:
            continue
        version, names = row[1], re.findall(CARD, row[2])
        if not re.fullmatch(LIST, row[2]):
            complain(OVERVIEW, number, f"version {version} needs a list of cards like `M1.2, M1.5`")
        for name in names:
            others = with_all_before([other for other in names if other != name], cards)
            if name in version_of or name in others:
                where = version_of.get(name, version)
                complain(OVERVIEW, number, f"{name} belongs to {where} already, because others build on it")
        versions.append(version)
        for name in with_all_before(names, cards):
            version_of.setdefault(name, version)
    left = [card for card in cards.values() if card.name not in version_of]
    for card in left:
        if not any(card.name in other.after for other in left):
            complain(card.path, card.line, f"{card.name} is in no version: roadmap/README.md has the table")
    return versions, version_of


def startable(cards):
    return [c for c in cards.values() if c.state() == "open" and all(cards[a].done() for a in c.after)]


def main():
    cards, titles = read_steps()
    for card in cards.values():
        check_card(card)
    for card in cards.values():
        check_dependencies(card, cards)
    check_circles(cards)
    check_mentions(cards)
    check_calls(cards)
    check_milestones(cards, titles)
    versions, version_of = read_versions(cards)
    if problems:
        sys.exit("\n".join(problems + [f"{len(problems)} problem{'s'[:len(problems) != 1]} in the plan"]))

    words = sys.argv[1:]
    if not words:
        done = sum(c.done() for c in cards.values())
        print(f"the plan is consistent: {len(cards)} cards in {len(titles)} milestones, {done} done")
    elif words == ["next"]:
        for card in cards.values():
            if card.state().startswith("in work"):
                print(f"{card.state()}: {card.name} {card.title}")
        before = {name: with_all_before(card.after, cards) for name, card in cards.items()}
        for card in sorted(startable(cards), key=lambda c: (versions.index(version_of[c.name]), c.order)):
            waiting = sum(card.name in names for names in before.values())
            print(f"{version_of[card.name]:<10} {card.name:<7} {card.title} ({waiting} wait for it)")
    elif words[0] == "show" and len(words) == 2 and words[1] in cards:
        card = cards[words[1]]
        print(f"{card.name} {card.title}    {card.path.relative_to(ROOT)}:{card.line}\n\n{card.text()}\n")
        print(f"version    {version_of[card.name]}")
        for name in card.after:
            print(f"builds on  {name} {cards[name].title}: {cards[name].state()}")
        for other in cards.values():
            if card.name in other.after:
                print(f"needed by  {other.name} {other.title}")
    elif words == ["progress"]:
        groups = [(f"M{n}", title, [c for c in cards.values() if c.milestone == n]) for n, title in sorted(titles.items())]
        groups += [(v, "", [c for c in cards.values() if version_of[c.name] == v]) for v in versions]
        for name, title, mine in groups:
            print(f"{name:<10} {sum(c.done() for c in mine):3} of {len(mine):3}  {title}".rstrip())
    else:
        sys.exit(__doc__)


main()
