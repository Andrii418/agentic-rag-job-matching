import re
from collections import Counter
from dataclasses import dataclass, field
from functools import cached_property
from typing import Protocol

import numpy as np

from requisight.code import Fragment, Source, split
from requisight.skills import Skill, skills
from requisight.translate import glossary, to_english


class Model(Protocol):
    def encode(self, texts: list[str]) -> np.ndarray: ...

    def ask(self, question: str) -> np.ndarray: ...


WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
TEST = re.compile(r"(?i)(?:^|/)(?:tests?|spec|__tests__|e2e)/|(?:^|/)test_|[._](?:test|spec)\.")
QUIET = re.compile(r"^\s*(?:$|#|//|/?\*|\"\"\"|'''|<!--|import\b|from\b.+\bimport\b|using\b|package\b|[\])}>;,]+\s*$)")
SETTINGS = {"Manifest", "Hosting", "TOML", "YAML"}
WINDOW = 3
CONTEXT = 6
BEST = 3
FAMILIAR = 0.7
SMALL = 800

Candidate = tuple[float, int, int | None, bool]


def words(text: str) -> list[str]:
    return [word.lower() for word in WORD.findall(text) if len(word) > 2]


def stem(word: str) -> str:
    return re.sub(r"(?<=\w{3})(?:ings?|ed|es|s|e)$", "", word)


def document(path: str, text: str) -> str:
    return f"{'/'.join(path.split('/')[-3:])}\n{text}"


@dataclass(frozen=True)
class Proof:
    login: str
    source: Source
    line: int
    start: int
    stop: int
    score: float
    sure: bool

    @property
    def code(self) -> list[str]:
        return self.source.lines[self.start : self.stop]

    @property
    def url(self) -> str:
        place = f"{self.login}/{self.source.repo}/blob/{self.source.branch}/{self.source.path}"
        return f"https://github.com/{place}#L{self.line + 1}"


@dataclass
class Finding:
    skill: Skill | None
    proofs: list[Proof] = field(default_factory=list)

    @property
    def state(self) -> str:
        if self.skill and self.skill.visible != "code":
            return "unseen"
        if not self.proofs:
            return "none"
        return "sure" if self.proofs[0].sure else "possible"


@dataclass
class Answer:
    requirement: str
    findings: list[Finding]

    @property
    def verdict(self) -> str:
        states = {finding.state for finding in self.findings} - {"unseen"}
        if not states:
            on_account = any(finding.skill.visible == "account" for finding in self.findings)
            return "account" if on_account else "unseen"
        if states == {"none"}:
            return "missing"
        if states == {"sure"}:
            return "found"
        return "partly" if "sure" in states else "possible"


class Shelf:
    def __init__(self, login: str, sources: list[Source], model: Model, threshold: float) -> None:
        self.login = login
        self.sources = sources
        self.model = model
        self.threshold = threshold
        self.fragments: list[Fragment] = []
        self.signs: dict[str, list[tuple[int, int, int]]] = {}
        for source in sources:
            found = skills().signs(source)
            for fragment in split(source):
                number = len(self.fragments)
                self.fragments.append(fragment)
                for key, lines in found.items():
                    inside = [(rank, line) for line, rank in lines.items() if fragment.start <= line < fragment.stop]
                    if inside:
                        rank, line = min(inside)
                        self.signs.setdefault(key, []).append((number, line, rank))
        self.vectors = model.encode([document(piece.source.path, piece.text) for piece in self.fragments])

    @cached_property
    def terms(self) -> list[Counter]:
        return [Counter(words(f"{piece.source.path}\n{piece.text}")) for piece in self.fragments]

    @cached_property
    def rarity(self) -> dict[str, float]:
        seen = Counter(term for terms in self.terms for term in terms)
        return {term: float(np.log(1 + len(self.terms) / count)) for term, count in seen.items()}

    def spoken(self, text: str) -> np.ndarray:
        asked = {term for term in words(text) if term in self.rarity}
        if not asked:
            return np.zeros(len(self.fragments), dtype=np.float32)
        scores = [
            sum(self.rarity[term] * terms[term] / (terms[term] + 1.5) for term in asked & terms.keys())
            for terms in self.terms
        ]
        return np.array(scores, dtype=np.float32) / sum(self.rarity[term] for term in asked)

    def line_in(self, fragment: Fragment, asked: np.ndarray) -> int:
        places = [n for n in range(fragment.start, fragment.stop) if not QUIET.match(fragment.source.lines[n])]
        if not places:
            return fragment.start
        around = ["\n".join(fragment.source.lines[max(0, n - 1) : n + WINDOW - 1]) for n in places]
        return places[int(np.argmax(self.model.encode(around) @ asked))]

    def proof(self, number: int, line: int, score: float, sure: bool) -> Proof:
        fragment = self.fragments[number]
        start = max(fragment.start, line - CONTEXT // 2)
        stop = min(fragment.stop, start + CONTEXT + 1)
        return Proof(self.login, fragment.source, line, start, stop, round(float(score), 3), sure)

    def used(self, number: int) -> bool:
        return self.fragments[number].source.language != "Manifest"

    @cached_property
    def stems(self) -> set[str]:
        return {stem(term) for term in self.rarity}

    def familiar(self, question: str) -> bool:
        asked = {stem(word) for word in set(words(question)) - glossary().fillers}
        return len(self.rarity) < SMALL or len(asked & self.stems) >= FAMILIAR * len(asked)

    def penalty(self, number: int, asked: str) -> float:
        source = self.fragments[number].source
        testing = bool(re.search(r"(?i)test|jest|junit|mock|e2e|playwright|qa\b", asked))
        return 0.15 * (source.language in SETTINGS) + 0.12 * (bool(TEST.search(source.path)) and not testing)

    def best(self, ranked: list[Candidate], asked: np.ndarray) -> list[Proof]:
        proofs, files, repos = [], set(), Counter()
        for score, number, line, sure in sorted(ranked, key=lambda item: (-item[3], -item[0])):
            if proofs and proofs[0].sure and not sure:
                break
            source = self.fragments[number].source
            if (source.repo, source.path) in files or repos[source.repo] >= BEST - 1:
                continue
            files.add((source.repo, source.path))
            repos[source.repo] += 1
            place = self.line_in(self.fragments[number], asked) if line is None else line
            proofs.append(self.proof(number, place, score, sure))
            if len(proofs) == BEST:
                break
        return proofs

    def by_name(self, skill: Skill, requirement: str) -> Finding:
        signs = self.signs.get(skill.key, [])
        if not signs:
            return Finding(skill)
        question = f"{skill.english}: {to_english(requirement)}"
        asked = self.model.ask(question)
        near = self.vectors @ asked
        ranked = [
            (near[number] - 0.04 * min(rank, 6) - self.penalty(number, question), number, line, self.used(number))
            for number, line, rank in signs
        ]
        return Finding(skill, self.best(ranked, asked))

    def by_meaning(self, requirement: str, skill: Skill | None = None) -> Finding:
        question = f"{skill.english}: {to_english(requirement)}" if skill else to_english(requirement)
        asked = self.model.ask(question)
        near = self.vectors @ asked
        scores = near + 0.1 * self.spoken(question)
        signs = {number: (line, rank) for number, line, rank in self.signs.get(skill.key, [])} if skill else {}
        for number, (_, rank) in signs.items():
            scores[number] += 0.12 - 0.02 * min(rank, 5)
        familiar = self.familiar(question)
        ranked = []
        for number in map(int, np.argsort(-scores)[:60]):
            known = number in signs
            if not known and (not familiar or self.fragments[number].prose or near[number] < self.threshold):
                continue
            line = signs[number][0] if known else None
            sure = known and self.used(number)
            ranked.append((scores[number] - self.penalty(number, question), number, line, sure))
        return Finding(skill, self.best(ranked, asked))

    def search(self, requirement: str) -> Answer:
        named = skills().mentioned(requirement)
        findings = [self.find(requirement, skill) for skill in named]
        proven = {finding.skill.key for finding in findings if finding.proofs}
        implied = {parent for key in proven for parent in skills().ancestors(key)}
        findings = [finding for finding in findings if finding.skill.key not in implied]
        return Answer(requirement, findings or [self.by_meaning(requirement)])

    def find(self, requirement: str, skill: Skill) -> Finding:
        if skill.visible != "code":
            return Finding(skill)
        return self.by_meaning(requirement, skill) if skill.concept else self.by_name(skill, requirement)
