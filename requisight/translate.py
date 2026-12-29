import re
import tomllib
from dataclasses import dataclass
from functools import lru_cache

from requisight.paths import PACKAGE

WORD = re.compile(r"[\w+#./-]*[\w+#]")
POLISH = re.compile(r"(?i)[ąćęłńóśźż]|\b(?:i|oraz|lub|w|we|z|ze|na|do|przez|jest|się|dla|po|od|nie|jak)\b")
SHORTEST = 2


@dataclass(frozen=True)
class Glossary:
    stems: dict[str, str]
    whole: dict[str, str]
    skipped_stems: tuple[str, ...]
    skipped_words: frozenset[str]
    fillers: frozenset[str]
    offers: frozenset[str]

    def translate(self, word: str) -> str | None:
        lowered = word.lower()
        if lowered in self.whole:
            return self.whole[lowered]
        if lowered in self.skipped_words:
            return ""
        ends = range(len(lowered), SHORTEST, -1)
        found = next((self.stems[lowered[:end]] for end in ends if lowered[:end] in self.stems), None)
        if found is None and lowered.startswith(self.skipped_stems):
            return ""
        return found


@lru_cache
def glossary() -> Glossary:
    entries = tomllib.loads((PACKAGE / "glossary.toml").read_text(encoding="utf-8"))
    skip = entries["skip"]
    return Glossary(
        entries["words"],
        entries["whole"],
        tuple(skip["stems"]),
        frozenset(skip["whole"]),
        frozenset(skip["english"]),
        frozenset(skip["offers"]),
    )


def translated(text: str) -> tuple[str, bool]:
    words = [(word, glossary().translate(word)) for word in WORD.findall(text)]
    kept = [word if english is None else english for word, english in words]
    return " ".join(filter(None, kept)), any(english for _, english in words)


def to_english(text: str) -> str:
    if not POLISH.search(text):
        return text
    english, changed = translated(text)
    return english if changed else text
