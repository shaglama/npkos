#!/usr/bin/env python3
"""Read the plan in roadmap/ and keep it consistent.

    scripts/roadmap.py            check it; scripts/test.sh does this
    scripts/roadmap.py next       the cards that can be started now
    scripts/roadmap.py show M3.4  one card, what it builds on and what waits for it
    scripts/roadmap.py progress   how far each milestone is

roadmap/README.md explains what a card is.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLAN = ROOT / "roadmap"
CALLS = PLAN / "syscalls.tsv"

# In this order. Those in brackets may be missing; "As built" has to be there once a card is done.
FIELDS = ["After", "Files", "[Read]", "Do", "Done when", "Must catch", "State", "[As built]"]
STATE = re.compile(r"open|in work \([\w./#-]+\)|done \(#\d+\)")
CARD = r"M\d+\.\d+"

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


def check_card(card, cards):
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
        if not re.fullmatch(rf"{CARD}(?:, {CARD})*", after):
            complain(card.path, card.line, f"{card.name}: **After** is `nothing` or a list like `M1.2, M1.5`")
    for name in card.after:
        if name not in cards:
            complain(card.path, card.line, f"{card.name} comes after {name}, which does not exist")
        elif cards[name].order >= card.order:
            complain(card.path, card.line, f"{card.name} comes after {name}, which is not before it")
        elif card.done() and not cards[name].done():
            complain(card.path, card.line, f"{card.name} is done, but {name} is not")


def check_mentions(cards):
    """Every card that a text of the plan names exists."""
    for path in sorted(PLAN.glob("**/*.md")):
        for number, line in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
            for name in re.findall(rf"\b{CARD}\b", line):
                if name not in cards:
                    complain(path, number, f"there is no card {name}")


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


def check_readme(titles):
    readme = PLAN / "README.md"
    text = readme.read_text(encoding="utf-8")
    for path in sorted(PLAN.glob("steps/*.md")):
        if f"](steps/{path.name})" not in text:
            complain(readme, 1, f"steps/{path.name} is not in the table of milestones")


def startable(cards):
    return [c for c in cards.values() if c.state() == "open" and all(cards[a].done() for a in c.after)]


def main():
    cards, titles = read_steps()
    for card in cards.values():
        check_card(card, cards)
    check_mentions(cards)
    check_calls(cards)
    check_readme(titles)
    if problems:
        sys.exit("\n".join(problems + [f"{len(problems)} problem{'s'[:len(problems) != 1]} in the plan"]))

    words = sys.argv[1:]
    if not words:
        done = sum(c.done() for c in cards.values())
        print(f"the plan is consistent: {len(cards)} cards in {len(titles)} milestones, {done} done")
    elif words == ["next"]:
        for card in cards.values():
            if card.state().startswith("in work"):
                print(f"{card.name:7} {card.title}: {card.state()}")
        for card in startable(cards):
            waiting = sum(card.name in c.after for c in cards.values())
            print(f"{card.name:7} {card.title}" + (f" ({waiting} wait for it)" if waiting else ""))
    elif words[0] == "show" and len(words) == 2 and words[1] in cards:
        card = cards[words[1]]
        print(f"{card.name} {card.title}    {card.path.relative_to(ROOT)}:{card.line}\n\n{card.text()}\n")
        for name in card.after:
            print(f"builds on  {name} {cards[name].title}: {cards[name].state()}")
        for other in cards.values():
            if card.name in other.after:
                print(f"needed by  {other.name} {other.title}")
    elif words == ["progress"]:
        for milestone, title in sorted(titles.items()):
            mine = [c for c in cards.values() if c.milestone == milestone]
            print(f"M{milestone:<3} {sum(c.done() for c in mine):3} of {len(mine):3}  {title}")
    else:
        sys.exit(__doc__)


main()
