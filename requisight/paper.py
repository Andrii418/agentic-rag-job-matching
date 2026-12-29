import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field

from requisight.offer import TERM, Requirement, heading

BULLET = re.compile(r"^\s*(?:[•·▪◦‣●○■✓✔➤►*–—-]|\d{1,2}[.)])\s+")
INLINE_BULLET = re.compile(r"\s+[•▪◦‣●■✓✔➤►]\s+")
LABEL = re.compile(r"[^:,.()]{3,40}:\s+")
EDGES = " \t.,;:-–"
SPARE_WORDS = 2
LIKENESS = 0.6
SHORT_LINE = 140
SHORT_HEADING = 70
ENDING = 2

Span = tuple[int, int]


@dataclass
class Line:
    text: str
    listed: bool
    marks: dict[int, Span] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.places = [found.span() for found in TERM.finditer(self.text)]
        self.words = [self.text[first:last].lower() for first, last in self.places]

    @property
    def kind(self) -> str:
        if self.marks or self.listed or len(self.text) > SHORT_HEADING:
            return "item" if self.listed else "text"
        return "head" if self.text.endswith(":") or heading(self.text) else "text"

    def free(self, first: int, last: int) -> bool:
        return all(last < start or stop < first for start, stop in self.marks.values())

    def nearest(self, asked: list[str]) -> tuple[int, int, int]:
        best = (0, 0, 0)
        for first, word in enumerate(self.words):
            if word not in asked:
                continue
            waiting, count, last = Counter(asked), 0, first
            for number, near in enumerate(self.words[first : first + len(asked) + SPARE_WORDS], first):
                if waiting[near]:
                    waiting[near] -= 1
                    count, last = count + 1, number
            best = max(best, (count, first - last, -first))
        return best

    def shown(self) -> dict:
        spans = dict(self.marks)
        if len(spans) == 1 and (self.listed or len(self.text) <= SHORT_LINE):
            number, (first, _) = next(iter(spans.items()))
            label = LABEL.match(self.text)
            start = next(place for place, (at, _) in enumerate(self.places) if not label or at >= label.end())
            spans = {number: (min(start, first), len(self.places) - 1)}
        parts, done = [], 0
        for number, (first, last) in sorted(spans.items(), key=lambda item: item[1]):
            start, stop = self.places[first][0], self.places[last][1]
            closing = self.text[stop : stop + 1]
            stop += closing == ")" and "(" in self.text[start:stop]
            parts += [[self.text[done:start], None], [self.text[start:stop], number]]
            done = stop
        parts.append([self.text[done:], None])
        return {"kind": self.kind, "parts": [part for part in parts if part[0]]}


def alike(one: str, other: str) -> bool:
    size = max(4, min(len(one), len(other)) - ENDING)
    return one == other or (len(one) >= 4 <= len(other) and one[:size] == other[:size])


def lines_of(text: str, title: str) -> list[Line]:
    lines = [
        Line(" ".join(BULLET.sub("", part).split()), bool(number or BULLET.match(part)))
        for row in text.splitlines()
        for number, part in enumerate(INLINE_BULLET.split(row))
        if part.strip(EDGES)
    ]
    first = lines[0].text.strip(EDGES).lower() if lines else ""
    return lines[1:] if title and len(first) < 2 * len(title) and first.startswith(title.lower()) else lines


def region(lines: list[Line], quote: str) -> tuple[int, int, int] | None:
    asked = [term.lower() for term in TERM.findall(quote)]
    ranked = [(*line.nearest(asked), -number) for number, line in enumerate(lines)]
    count, width, first, number = max(ranked, default=(0, 0, 0, 0))
    if not count or count < LIKENESS * len(asked):
        return None
    return -number, -first, -first - width


def own_part(line: Line, first: int, last: int, wanted: Requirement, others: list[Requirement]) -> Span | None:
    def belongs(word: str, requirement: Requirement) -> bool:
        return any(alike(word, term.lower()) for term in TERM.findall(requirement.text))

    own = [
        place
        for place in range(first, last + 1)
        if belongs(line.words[place], wanted) and not any(belongs(line.words[place], other) for other in others)
    ]
    return (own[0], own[-1] if own[-1] - own[0] < 2 * len(own) else own[0]) if own else None


def laid_out(text: str, title: str, requirements: Iterable[Requirement]) -> list[dict]:
    lines = lines_of(text, title)
    found: dict[tuple[int, int, int], list[Requirement]] = {}
    for wanted in requirements:
        place = region(lines, wanted.quote)
        if place:
            found.setdefault(place, []).append(wanted)
    for (number, first, last), together in sorted(found.items(), key=lambda item: item[0][1] - item[0][2]):
        for wanted in together:
            others = [other for other in together if other is not wanted]
            line = lines[number]
            span = own_part(line, first, last, wanted, others) if others else (first, last)
            if span and not line.free(*span):
                span = own_part(line, first, last, wanted, others)
            if span and line.free(*span):
                line.marks[wanted.id] = span
    return [line.shown() for line in lines]
