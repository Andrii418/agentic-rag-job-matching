import re
import tomllib
from bisect import bisect_right
from dataclasses import dataclass
from functools import cached_property, lru_cache
from itertools import accumulate

from requisight.code import Source
from requisight.paths import PACKAGE

BEFORE, AFTER = r"(?<![\w+#.])", r"(?![\w+#])"
ENDINGS = r"(?:['’]?(?:a|u|ie|em|cie|rze|rem|owi|ami|ach|ów|om|ę|ą|y|i))?"
BORROWING = re.compile(
    r"\s*(?:import\b|from\b.+\bimport\b|using\s+[\w.]+;|#include\b|(?:const|var|let)\b.+\brequire\()"
)
COMMENT = re.compile(r"\s*(?://|/?\*|<!--|--\s|#(?!!|\[|include\b|define\b|[\w-]+\s*\{))")
MOST_LINES = 40


def anchors(tree) -> tuple[str, ...]:
    choices, run = [], ""
    for kind, value in [*tree, (None, None)]:
        if kind is re._constants.LITERAL:
            run += chr(value).lower()
            continue
        choices.append((run,))
        run = ""
        if kind is re._constants.SUBPATTERN or kind is re._constants.MAX_REPEAT and value[0] > 0:
            choices.append(anchors(value[-1]))
        elif kind is re._constants.BRANCH:
            choices.append(tuple(word for option in value[1] for word in anchors(option)))
    return max(choices, key=lambda words: min(map(len, words), default=0))


@dataclass(frozen=True)
class Sign:
    pattern: re.Pattern
    anchors: tuple[str, ...]

    @classmethod
    def read(cls, pattern: str) -> "Sign":
        pattern = re.sub(r"^(\(\?i\))?\^\\s\*", r"\1^[ \\t]*", pattern)
        return cls(re.compile(pattern, re.MULTILINE), anchors(re._parser.parse(pattern)))

    def possible(self, lowered: str) -> bool:
        return any(word in lowered for word in self.anchors)


@dataclass(frozen=True)
class Skill:
    key: str
    name: str
    english: str
    words: tuple[str, ...]
    files: tuple[re.Pattern, ...]
    code: tuple[Sign, ...]
    packages: tuple[str, ...]
    parents: tuple[str, ...]
    needs: tuple[str, ...]
    inside: bool
    concept: bool
    visible: str
    products: dict[str, str]

    @classmethod
    def read(cls, key: str, entry: dict) -> "Skill":
        return cls(
            key=key,
            name=entry["name"],
            english=entry.get("english", entry["name"]),
            words=tuple(entry["words"]),
            files=tuple(re.compile(pattern, re.IGNORECASE) for pattern in entry.get("files", [])),
            code=tuple(Sign.read(pattern) for pattern in entry.get("code", [])),
            packages=tuple(entry.get("packages", [])),
            parents=tuple(entry.get("parents", [])),
            needs=tuple(entry.get("needs", [])),
            inside=entry.get("inside", False),
            concept=entry.get("concept", False),
            visible=entry.get("visible", "code"),
            products=entry.get("products", {}),
        )

    @cached_property
    def mention(self) -> re.Pattern:
        longest = sorted(self.words, key=len, reverse=True)
        words = [word if re.search(r"(?<!\\)[A-Z]", word) else f"(?i:{word}{ENDINGS})" for word in longest]
        return re.compile(f"{BEFORE}(?:{'|'.join(words)}){AFTER}")

    def products_in(self, text: str) -> list[str]:
        found = (
            (match.start(), name)
            for name, pattern in self.products.items()
            if (match := re.search(rf"(?i)(?<![\w+#.])(?:{pattern})\w*", text))
        )
        return [name for _, name in sorted(found)]

    @cached_property
    def package(self) -> re.Pattern | None:
        if not self.packages:
            return None
        names = "|".join(re.escape(name) for name in sorted(self.packages, key=len, reverse=True))
        return re.compile(rf"(?im)(?:^|[\"'\s/:>])(?:{names})(?=[\"'\s\[=<>~!;:,(/]|$)")

    @property
    def umbrella(self) -> bool:
        return self.visible == "code" and not (self.code or self.files or self.packages)

    def named(self, path: str) -> bool:
        return any(pattern.search(path) for pattern in self.files)


class Skills:
    def __init__(self) -> None:
        entries = tomllib.loads((PACKAGE / "skills.toml").read_text(encoding="utf-8"))
        self.all = {key: Skill.read(key, entry) for key, entry in entries.items()}

    def __getitem__(self, key: str) -> Skill:
        return self.all[key]

    def __iter__(self):
        return iter(self.all.values())

    def __len__(self) -> int:
        return len(self.all)

    def mentioned(self, text: str) -> list[Skill]:
        spans = []
        for skill in self:
            spans += [(found.start(), found.end(), skill.key) for found in skill.mention.finditer(text)]
        kept: list[tuple[int, int, str]] = []
        for start, end, key in sorted(spans, key=lambda span: (span[0] - span[1], span[0])):
            if not any(first < end and start < last and (first, last) != (start, end) for first, last, _ in kept):
                kept.append((start, end, key))
        return [self.all[key] for key in dict.fromkeys(key for _, _, key in sorted(kept))]

    def beyond(self, text: str) -> str:
        for skill in self:
            text = skill.mention.sub(" ", text)
        return text

    def ancestors(self, key: str) -> set[str]:
        found: set[str] = set()
        waiting = list(self.all[key].parents)
        while waiting:
            parent = waiting.pop()
            if parent not in found:
                found.add(parent)
                waiting += self.all[parent].parents
        return found

    def signs(self, source: Source) -> dict[str, dict[int, int]]:
        starts = [0, *accumulate(len(line) + 1 for line in source.text.split("\n"))]
        lowered = f"{source.path}\n{source.text}".lower()
        found: dict[str, dict[int, int]] = {}
        for skill in self:
            lines = self.lines_of(skill, source, lowered, starts)
            if lines:
                found[skill.key] = lines
        for skill in self:
            below = [found[key] for key in self.below(skill.key) if key in found] if skill.umbrella else []
            for line, rank in (item for lines in below for item in lines.items()):
                own = found.setdefault(skill.key, {})
                own[line] = min(rank, own.get(line, rank))
        return found

    def below(self, key: str) -> list[str]:
        return [skill.key for skill in self if not skill.umbrella and key in self.ancestors(skill.key)]

    @staticmethod
    def lines_of(skill: Skill, source: Source, lowered: str, starts: list[int]) -> dict[int, int]:
        text, lines = source.text, {}
        if source.language == "Manifest":
            if skill.package:
                for match in skill.package.finditer(text):
                    lines.setdefault(bisect_right(starts, match.end()) - 1, len(skill.code) + 2)
            return lines
        named = skill.named(source.path)
        if (skill.inside and not named) or not (named or skill.code):
            return lines
        if skill.needs and not named and not any(word in lowered for word in skill.needs):
            return lines
        for rank, sign in enumerate(skill.code):
            if not sign.possible(lowered):
                continue
            for match in sign.pattern.finditer(text):
                line = bisect_right(starts, match.start() + len(match.group()) - len(match.group().lstrip())) - 1
                if COMMENT.match(source.lines[line]) or (source.testing and source.quoted(match.start())):
                    continue
                value = len(skill.code) if BORROWING.match(source.lines[line]) else rank
                lines[line] = min(value, lines.get(line, value))
                if len(lines) >= MOST_LINES:
                    return lines
        if named and not lines:
            first = next((number for number, line in enumerate(source.lines) if line.strip()), None)
            if first is not None:
                lines[first] = len(skill.code)
        return lines


@lru_cache
def skills() -> Skills:
    return Skills()
