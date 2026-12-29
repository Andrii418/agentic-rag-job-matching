import json
import random
import tomllib
from dataclasses import dataclass

import numpy as np
import pyarrow.parquet as pq

from requisight.code import Source
from requisight.paths import BUILD, PACKAGE
from requisight.skills import skills
from requisight.translate import to_english

LESSONS = BUILD / "lessons"
ENGLISH = (
    "{}",
    "Experience with {}",
    "Good knowledge of {}",
    "Hands-on experience with {}",
    "Practical knowledge of {}",
    "Familiarity with {}",
    "Nice to have: {}",
    "Understanding of {}",
    "Working knowledge of {} is a plus",
    "You know {}",
)
POLISH = (
    "{}",
    "Znajomość: {}",
    "Praktyczna znajomość {}",
    "Doświadczenie: {}",
    "Mile widziane: {}",
    "Dobra znajomość {}",
    "Podstawowa wiedza: {}",
    "Umiejętność pracy z {}",
    "Wymagania: {}",
)
OWN_WORDS = 0.55


def shown(path: str) -> str:
    return "/".join(path.split("/")[-3:])


def document(path: str, text: str) -> str:
    return f"{shown(path)}\n{text}"


def own_examples() -> list[dict]:
    entries = tomllib.loads((PACKAGE / "training" / "examples.toml").read_text(encoding="utf-8"))["example"]
    rows = []
    for entry in entries:
        source = Source("own", entry["path"], entry["text"].strip("\n"))
        found = {key: [3, min(lines, key=lines.get)] for key, lines in skills().signs(source).items()}
        found.setdefault(entry["skill"], [3, len(source.lines) // 2])
        rows.append({"repo": "own", "path": source.path, "text": source.text, "skills": found, "exam": False})
    return rows


@dataclass(frozen=True)
class Batch:
    questions: list[str]
    documents: list[str]
    positive: np.ndarray
    allowed: np.ndarray


class Lessons:
    def __init__(self, exam: bool, seed: int = 5) -> None:
        self.dice = random.Random(seed)
        self.phrases = tomllib.loads((PACKAGE / "training" / "phrases.toml").read_text(encoding="utf-8"))
        self.exam = exam
        rows = pq.read_table(LESSONS / "fragments.parquet").to_pylist()
        self.fragments = [row | {"skills": json.loads(row["skills"])} for row in rows if row["exam"] is exam]
        if not exam:
            self.fragments += own_examples()
        self.described = [
            row for row in pq.read_table(LESSONS / "described.parquet").to_pylist() if row["exam"] is exam
        ]
        self.by_skill: dict[str, list[dict]] = {}
        for row in self.fragments:
            for key, (strength, _) in row["skills"].items():
                if strength >= 2 and key in self.phrases:
                    self.by_skill.setdefault(key, []).append(row)
        self.keys = sorted(key for key, found in self.by_skill.items() if len(found) >= (3 if exam else 2))
        self.weights = [max(6.0, min(len(self.by_skill[key]), 600) ** 0.5) for key in self.keys]

    def phrase(self, key: str) -> str:
        if self.exam:
            return to_english(self.phrases[key][-1])
        if self.dice.random() < OWN_WORDS:
            return to_english(self.dice.choice(self.phrases[key][:-1]))
        skill = skills()[key]
        polish = self.dice.random() < 0.5
        text = self.dice.choice(POLISH if polish else ENGLISH).format(skill.name if polish else skill.english)
        return to_english(text)

    def fragment(self, row: dict, key: str | None) -> str:
        lines = row["text"].split("\n")
        if key and len(lines) >= 8 and self.dice.random() < 0.3:
            del lines[min(row["skills"][key][1], len(lines) - 1)]
        text = "\n".join(lines)
        return text if self.dice.random() < 0.25 else document(row["path"], text)

    def batch(self, asked: int, described: int, extra: int) -> Batch:
        keys = self.dice.choices(self.keys, self.weights, k=asked)
        keys = list(dict.fromkeys(keys))
        rows = [self.dice.choice(self.by_skill[key]) for key in keys]
        pairs = self.dice.sample(self.described, described)
        others = self.dice.sample(self.fragments, extra)
        found = [row["skills"] for row in rows] + [{}] * described + [row["skills"] for row in others]
        texts = [self.fragment(row, key) for row, key in zip(rows, keys, strict=True)]
        texts += [pair["text"] for pair in pairs] + [self.fragment(row, None) for row in others]
        positive = np.zeros((len(keys) + described, len(texts)), dtype=bool)
        allowed = np.ones_like(positive)
        for number, key in enumerate(keys):
            for place, labels in enumerate(found):
                strength = labels.get(key, (0, 0))[0]
                positive[number, place] = strength >= 2
                allowed[number, place] = strength != 1
            allowed[number, len(rows) : len(rows) + described] = key not in {
                "python",
                "typing",
                "architecture",
                "algorithms",
            }
        for number in range(described):
            positive[len(keys) + number, len(rows) + number] = True
        return Batch([self.phrase(key) for key in keys] + [pair["words"] for pair in pairs], texts, positive, allowed)
