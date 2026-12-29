import re
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import PurePosixPath

from requisight.ink import Piece, coloured

LANGUAGES = {
    ".py": "Python",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".vue": "Vue",
    ".svelte": "Svelte",
    ".java": "Java",
    ".kt": "Kotlin",
    ".kts": "Kotlin",
    ".cs": "C#",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".hpp": "C++",
    ".c": "C",
    ".h": "C",
    ".ino": "C++",
    ".go": "Go",
    ".rs": "Rust",
    ".php": "PHP",
    ".rb": "Ruby",
    ".scala": "Scala",
    ".swift": "Swift",
    ".dart": "Dart",
    ".r": "R",
    ".lua": "Lua",
    ".sh": "Shell",
    ".bash": "Shell",
    ".ps1": "Shell",
    ".bat": "Shell",
    ".sql": "SQL",
    ".html": "HTML",
    ".htm": "HTML",
    ".css": "CSS",
    ".scss": "CSS",
    ".sass": "CSS",
    ".less": "CSS",
    ".liquid": "Liquid",
    ".tf": "Terraform",
    ".proto": "Protobuf",
    ".prisma": "Prisma",
    ".yml": "YAML",
    ".yaml": "YAML",
    ".gradle": "Gradle",
}
NAMED = {
    "dockerfile": "Docker",
    "jenkinsfile": "Jenkins",
    "procfile": "Procfile",
    "caddyfile": "Caddy",
    "package.json": "Manifest",
    "composer.json": "Manifest",
    "vercel.json": "Hosting",
    "pom.xml": "Manifest",
    "go.mod": "Manifest",
    "cargo.toml": "Manifest",
    "gemfile": "Manifest",
    "pyproject.toml": "Manifest",
    "build.gradle": "Manifest",
    "requirements.txt": "Manifest",
    "nginx.conf": "Nginx",
    "netlify.toml": "TOML",
    "fly.toml": "TOML",
    "wrangler.toml": "TOML",
    "railway.toml": "TOML",
    "ruff.toml": "TOML",
}
SKIPPED = re.compile(
    r"(?:^|/)(?:node_modules|bower_components|vendor|vendors|third_party|dist|build|out|target|coverage|venv|\.venv|"
    r"env|site-packages|__pycache__|\.next|\.nuxt|\.expo|\.idea|\.vscode|\.git|obj|bin|Pods|DerivedData|"
    r"public/assets|static/admin|generated|__generated__|snapshots|__snapshots__|cassettes|fixtures|"
    r"components/ui|library|packagecache|plugins|thirdparty|third-party|external|extern|"
    r"standard assets|textmesh pro|docs/html|doxygen)/"
    r"|(?:^|/)(?:jquery|bootstrap|three|lodash|stb_|glad|khrplatform|json\.hpp)[\w.-]*\.\w+$"
    r"|(?:^|/)(?:gradlew|mvnw)(?:\.\w+)?$"
    r"|\.min\.\w+$|\.bundle\.js$|\.d\.ts$|-lock\.\w+$|package-lock\.json$|\.lock$|\.map$|_pb2\.pyi?$|\.g\.dart$",
    re.IGNORECASE,
)
TEMPLATE = re.compile(
    r": ReactActivity\(\)|extends ReactActivity\b|\bReactNativeHost\b"
    r"|\bRCT(?:App)?ReactNativeFactory|\bRCTAppDelegate\b"
)
TEST = re.compile(r"(?i)(?:^|/)(?:tests?|spec|__tests__|e2e)/|(?:^|/)test_|[._](?:test|spec)\.")
BLOCK = re.compile(r"(?s)(\"\"\"|''').*?\1")
LONGEST_FILE = 160_000
LONGEST_LINE = 1_200
SHORT, LONG = 10, 42


def language(path: str) -> str | None:
    place = PurePosixPath(path)
    name = place.name.lower()
    if name.startswith("dockerfile"):
        return "Docker"
    if name.startswith("requirements") and name.endswith(".txt"):
        return "Manifest"
    return NAMED.get(name) or LANGUAGES.get(place.suffix.lower())


def readable(path: str, size: int) -> bool:
    return 0 < size <= LONGEST_FILE and language(path) is not None and not SKIPPED.search(path)


def without_samples(text: str) -> str:
    return re.sub(r"(?s)<pre\b.*?</pre>", lambda sample: "\n" * sample.group().count("\n"), text)


def handwritten(text: str) -> bool:
    lines = text.splitlines()
    if not lines or "\0" in text[:2000] or max(map(len, lines)) > LONGEST_LINE * 4:
        return False
    if re.search(r"(?i)@generated|auto-?generated|do not edit", text[:600]) or TEMPLATE.search(text):
        return False
    return len(text) / len(lines) < 200


@dataclass(frozen=True)
class Source:
    repo: str
    path: str
    text: str = field(repr=False)
    version: str = "main"

    def __post_init__(self) -> None:
        clean = self.text.replace("\r\n", "\n").replace("\r", "\n").replace("\0", " ")
        object.__setattr__(self, "text", without_samples(clean) if self.path.endswith((".html", ".htm")) else clean)

    @cached_property
    def name(self) -> str:
        return f"{self.repo}/{self.path}"

    @cached_property
    def testing(self) -> bool:
        return bool(TEST.search(self.path))

    @cached_property
    def blocks(self) -> list[tuple[int, int]]:
        return [found.span() for found in BLOCK.finditer(self.text)] if self.language == "Python" else []

    def quoted(self, place: int) -> bool:
        if any(first < place < last for first, last in self.blocks):
            return True
        closing, escaped = "", False
        for character in self.text[self.text.rfind("\n", 0, place) + 1 : place]:
            if escaped or character == "\\":
                escaped = not escaped
            elif closing:
                closing = "" if character == closing else closing
            elif character in "\"'`":
                closing = character
        return bool(closing)

    @cached_property
    def lines(self) -> list[str]:
        return self.text.split("\n")

    @cached_property
    def colours(self) -> list[list[Piece]]:
        return coloured(self.path, self.text)

    @cached_property
    def language(self) -> str:
        return language(self.path) or "Text"


@dataclass(frozen=True)
class Fragment:
    source: Source
    start: int
    stop: int

    @property
    def lines(self) -> list[str]:
        return self.source.lines[self.start : self.stop]

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    @cached_property
    def prose(self) -> bool:
        text = re.sub(r"\s+", " ", self.text)
        if self.source.language == "HTML":
            text = re.sub(r"<(?:script|style).*?</(?:script|style)>", "", text)
            spoken = sum(map(len, re.findall(r">([^<>{}]{25,})<", f">{text}<")))
        else:
            spoken = sum(
                len(part)
                for part in re.findall(r"([\"'`])((?:(?!\1).)*)\1", text)
                for part in part[1:]
                if part.count(" ") > 2
            )
        return spoken > (0.2 if self.source.language == "HTML" else 0.4) * max(1, len(text))


def indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def split(source: Source) -> list[Fragment]:
    lines = source.lines
    borders, start, step = [0], 0, 0
    for number in range(1, len(lines)):
        line, before = lines[number], lines[number - 1]
        size = number - start
        if not line.strip() or size < SHORT:
            continue
        after_gap = not before.strip()
        top = indent(line) == 0 and line.lstrip()[0] not in ")}]>"
        step = 4 if size >= LONG // 2 else 0
        if (
            (top and after_gap)
            or (after_gap and step and indent(line) <= step)
            or (size >= LONG and after_gap)
            or size >= LONG + SHORT
        ):
            borders.append(number)
            start = number
    borders.append(len(lines))
    fragments = []
    for first, last in zip(borders, borders[1:], strict=False):
        while first < last and not lines[first].strip():
            first += 1
        while last > first and not lines[last - 1].strip():
            last -= 1
        if last > first:
            fragments.append(Fragment(source, first, last))
    return fragments
