import re
from collections import Counter
from dataclasses import dataclass, field
from functools import cached_property
from typing import Protocol
from urllib.parse import quote

import numpy as np

from requisight.code import Fragment, Source, split
from requisight.ink import cut
from requisight.skills import COMMENT, Skill, skills
from requisight.translate import glossary, is_polish, to_english, translated


class Model(Protocol):
    def encode(self, texts: list[str]) -> np.ndarray: ...

    def ask(self, question: str) -> np.ndarray: ...


class Vectors(Protocol):
    def near(self, asked: np.ndarray) -> np.ndarray: ...


@dataclass(frozen=True)
class InMemory:
    table: np.ndarray

    def near(self, asked: np.ndarray) -> np.ndarray:
        return self.table @ asked


WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")
QUIET = re.compile(r"^\s*(?:$|#|//|/?\*|\"\"\"|'''|<!--|import\b|from\b.+\bimport\b|using\b|package\b|[\])}>;,]+\s*$)")
ALL = re.compile(r"(?i)\s(?:i|oraz|a także|and|as well as|&|\+)\s|;")
ANY = re.compile(
    r"(?i)\b(?:lub|albo|bądź|np|jak|inn\w+|podobn\w*|or|either|e\.g|such as|like|similar|equivalent|other)\b|/"
)
EXAMPLES = re.compile(r"(?i)\b(?:np|inn\w+|podobn\w*|e\.g|such as|like|similar|equivalent|other)\b")
SETTINGS = {"Manifest", "Hosting", "TOML", "YAML"}
WINDOW = 3
CONTEXT = 6
AROUND = 7
BEST = 3
FAMILIAR = 0.7
SMALL = 800
THRESHOLD = 0.7

Candidate = tuple[float, int, int | None, bool]
Sign = tuple[int, int, int]


def words(text: str) -> list[str]:
    return [word.lower() for word in WORD.findall(text) if len(word) > 2]


def stem(word: str) -> str:
    return re.sub(r"(?<=\w{3})(?:ings?|ed|es|s|e)$", "", word)


def beyond_names(text: str) -> set[str]:
    rest = skills().beyond(text)
    rest = translated(rest)[0] if is_polish(text) else rest
    return set(words(rest)) - glossary().fillers - glossary().offers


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
        place = quote(f"{self.login}/{self.source.repo}/blob/{self.source.version}/{self.source.path}")
        return f"https://github.com/{place}#L{self.line + 1}"

    def shown(self) -> dict:
        start = max(0, min(self.line - AROUND, len(self.source.lines) - 2 * AROUND - 1))
        return {
            "repo": self.source.repo,
            "path": self.source.path,
            "language": self.source.language,
            "line": self.line + 1,
            "start": start + 1,
            "code": [cut(line) for line in self.source.colours[start : start + 2 * AROUND + 1]],
            "url": self.url,
        }


@dataclass
class Finding:
    skill: Skill | None
    proofs: list[Proof] = field(default_factory=list)
    lost: tuple[str, ...] = ()
    held: tuple[str, ...] = ()

    @property
    def state(self) -> str:
        if self.skill and self.skill.visible != "code":
            return "unseen"
        if not self.proofs:
            return "none"
        if not self.proofs[0].sure:
            return "possible"
        return "related" if self.lost else "sure"

    def named(self, language: str) -> str:
        return self.skill.name if language == "pl" else self.skill.english

    def present(self, language: str) -> list[str]:
        return list(self.held) or [self.named(language)]

    def missing(self, language: str) -> list[str]:
        return list(self.lost) or [self.named(language)]


def strongest(findings: list[Finding]) -> str:
    states = {finding.state for finding in findings}
    return next((state for state in ("sure", "related", "possible", "none") if state in states), "unseen")


@dataclass
class Answer:
    requirement: str
    findings: list[Finding]
    implied: frozenset[str] = frozenset()

    @cached_property
    def groups(self) -> list[list[Finding]]:
        waiting = {finding.skill.key: finding for finding in self.findings if finding.skill}
        groups = [[finding] for finding in self.findings if not finding.skill]
        for part in ALL.split(self.requirement):
            keys = [skill.key for skill in skills().mentioned(part)]
            members = [waiting.pop(key) for key in keys if key in waiting]
            if not ANY.search(skills().beyond(part)):
                groups += [[member] for member in members]
            elif members and self.implied.intersection(keys):
                groups += [[member] for member in members if member.state in ("sure", "related")]
            elif members:
                groups.append(members)
        return groups + [[finding] for finding in waiting.values()]

    @property
    def verdict(self) -> str:
        states = {strongest(group) for group in self.groups} - {"unseen"}
        if not states:
            on_account = any(finding.skill.visible == "account" for finding in self.findings)
            return "account" if on_account else "unseen"
        if states == {"none"}:
            return "missing"
        if states == {"sure"}:
            return "found"
        return "partly" if states & {"sure", "related"} else "possible"

    @property
    def seen(self) -> list[Finding]:
        return [finding for finding in self.findings if finding.skill and finding.state in ("sure", "related")]

    @property
    def absent(self) -> list[Finding]:
        lost = [finding for group in self.groups if strongest(group) in ("related", "none") for finding in group]
        return [finding for finding in lost if finding.skill and finding.state in ("related", "none")]

    @cached_property
    def only_names(self) -> bool:
        exact = all(finding.skill and not finding.skill.concept for finding in self.findings)
        return exact and not beyond_names(self.requirement)


@dataclass(eq=False)
class Shelf:
    login: str
    sources: list[Source]
    fragments: list[Fragment]
    signs: dict[str, list[Sign]]
    vectors: Vectors
    model: Model
    threshold: float = THRESHOLD
    about: dict[str, str] = field(default_factory=dict)

    @classmethod
    def build(
        cls,
        login: str,
        sources: list[Source],
        model: Model,
        threshold: float = THRESHOLD,
        about: dict[str, str] | None = None,
    ) -> "Shelf":
        fragments: list[Fragment] = []
        signs: dict[str, list[Sign]] = {}
        for source in sources:
            found = skills().signs(source)
            for fragment in split(source):
                number = len(fragments)
                fragments.append(fragment)
                for key, lines in found.items():
                    inside = [(rank, line) for line, rank in lines.items() if fragment.start <= line < fragment.stop]
                    if inside:
                        rank, line = min(inside)
                        signs.setdefault(key, []).append((number, line, rank))
        table = model.encode([document(piece.source.path, piece.text) for piece in fragments])
        return cls(login, sources, fragments, signs, InMemory(table), model, threshold, about or {})

    @cached_property
    def files(self) -> dict[str, Source]:
        return {source.name: source for source in self.sources}

    @cached_property
    def terms(self) -> list[Counter]:
        return [Counter(words(f"{piece.source.path}\n{piece.text}")) for piece in self.fragments]

    @cached_property
    def rarity(self) -> dict[str, float]:
        seen = Counter(term for terms in self.terms for term in terms)
        return {term: float(np.log(1 + len(self.terms) / count)) for term, count in seen.items()}

    def prepare(self) -> None:
        for name in ("files", "stems"):
            getattr(self, name)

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

    def proof_at(self, source: Source, line: int, sure: bool) -> Proof:
        start = max(0, line - CONTEXT // 2)
        stop = min(len(source.lines), start + CONTEXT + 1)
        return Proof(self.login, source, line, start, stop, 1.0, sure)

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
        return 0.15 * (source.language in SETTINGS) + 0.12 * (source.testing and not testing)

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

    def places_of(self, skill: Skill, products: list[str]) -> dict[str, set[int]]:
        places: dict[str, set[int]] = {name: set() for name in products}
        for number in {number for number, _, _ in self.signs.get(skill.key, [])}:
            source = self.fragments[number].source
            text = "\n".join([source.path, *(line for line in source.lines if not COMMENT.match(line))])
            for name in products:
                if re.search(f"(?i){skill.products[name]}", text):
                    places[name].add(number)
        return places

    def lost(self, requirement: str, skill: Skill, places: dict[str, set[int]]) -> tuple[str, ...]:
        lost: list[str] = []
        for part in ALL.split(requirement):
            named, rest = skill.products_in(part), skills().beyond(part)
            absent = [name for name in named if not places[name]]
            enough = EXAMPLES.search(rest) or (len(absent) < len(named) and ANY.search(rest))
            lost += [] if enough else absent
        return tuple(dict.fromkeys(lost))

    def by_name(self, requirement: str, skill: Skill, english: str) -> Finding:
        named = skill.products_in(requirement)
        places = self.places_of(skill, list(skill.products) if named else [])
        lost = self.lost(requirement, skill, places)
        held = [name for name in named if places[name]] or [name for name in places if places[name]]
        exact = set().union(*(places[name] for name in named))
        signs = [sign for sign in self.signs.get(skill.key, []) if not exact or sign[0] in exact]
        if not signs:
            return Finding(skill, [], lost)
        question = f"{skill.english}: {english}"
        asked = self.model.ask(question)
        near = self.vectors.near(asked)
        ranked = [
            (near[number] - 0.04 * min(rank, 6) - self.penalty(number, question), number, line, self.used(number))
            for number, line, rank in signs
        ]
        return Finding(skill, self.best(ranked, asked), lost, tuple(held))

    def by_meaning(self, english: str, skill: Skill | None = None) -> Finding:
        question = f"{skill.english}: {english}" if skill else english
        asked = self.model.ask(question)
        near = self.vectors.near(asked)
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

    def nearest(self, text: str, limit: int) -> list[Proof]:
        question = to_english(text)
        asked = self.model.ask(question)
        scores = self.vectors.near(asked) + 0.1 * self.spoken(question)
        proofs, files = [], set()
        for number in map(int, np.argsort(-scores)[: limit * 20]):
            fragment = self.fragments[number]
            if fragment.prose or fragment.source.name in files:
                continue
            files.add(fragment.source.name)
            proofs.append(self.proof(number, self.line_in(fragment, asked), scores[number], False))
            if len(proofs) == limit:
                break
        return proofs

    def search(self, requirement: str, english: str = "") -> Answer:
        named = skills().mentioned(requirement)
        english = english or to_english(requirement)
        findings = [self.find(requirement, english, skill) for skill in named]
        proven = {finding.skill.key for finding in findings if finding.proofs}
        implied = {parent for key in proven for parent in skills().ancestors(key)}
        findings = [finding for finding in findings if finding.skill.key not in implied]
        return Answer(requirement, findings or [self.by_meaning(english)], frozenset(implied))

    def find(self, requirement: str, english: str, skill: Skill) -> Finding:
        if skill.visible != "code":
            return Finding(skill)
        return self.by_meaning(english, skill) if skill.concept else self.by_name(requirement, skill, english)
