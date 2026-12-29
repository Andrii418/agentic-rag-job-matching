import re

from pydantic import BaseModel

from requisight.code import Source
from requisight.search import Proof, Shelf
from requisight.skills import BORROWING, COMMENT

EMPTY = re.compile(r"[\s\])}>;,({]*$")
TAG = re.compile(r"</?[A-Za-z][^<>]*>?")
CODE = re.compile(r"[{}=();]")
SHORTEST = 6
LONGEST_IMPORT = 30
LISTED = (
    re.compile(r"\s*from\s+\S+\s+import\s+(.+)", re.DOTALL),
    re.compile(r"\s*import\s+(?:type\s+)?(.+?)\s+from\s+['\"]", re.DOTALL),
    re.compile(r"\s*(?:const|let|var)\s+(.+?)\s*=\s*require\(", re.DOTALL),
    re.compile(r"\s*import\s+(?:static\s+)?([\w.]+(?:\s+as\s+\w+)?)"),
)


class Unconfirmed(Exception):
    pass


class Claim(BaseModel):
    file: str
    line: int
    code: str


def squeeze(text: str) -> str:
    return re.sub(r"\s+", "", text)


def same(line: str, wanted: str) -> bool:
    line = squeeze(line)
    if line == wanted:
        return True
    shorter, longer = sorted((line, wanted), key=len)
    return len(shorter) >= SHORTEST and shorter in longer


def only_text(source: Source, line: str) -> bool:
    if source.language == "HTML":
        return bool(TAG.search(line)) or not CODE.search(line)
    said = TAG.sub(" ", line)
    return line.lstrip().startswith("<") and len(re.findall(r"[^\W\d_]{2,}", said)) > 1 and not CODE.search(said)


def marked(shelf: Shelf, source: Source, line: int, named: set[str]) -> bool:
    signs = (sign for key in named for sign in shelf.signs.get(key, []))
    return any(place == line and shelf.fragments[number].source is source for number, place, _ in signs)


def borrowed(source: Source, line: int) -> set[str]:
    text = source.lines[line]
    if re.search(r"[({]\s*$", text):
        text = "\n".join(source.lines[line : line + LONGEST_IMPORT])
        text = re.split(r"\)|;|\bfrom\b(?=[^\n]*$)", text)[0] if text.lstrip().startswith("from") else text
    listed = next((found.group(1) for pattern in LISTED if (found := pattern.match(text))), "")
    names = (re.split(r"\s+as\s+", part.strip())[-1] for part in re.split(r"[,{}()\n]", listed))
    return {part for name in names for part in (name, name.rpartition(".")[2]) if re.fullmatch(r"[\w$.]+", part)}


def use_of(source: Source, line: int) -> int | None:
    names = borrowed(source, line)
    if not names:
        return None
    used = re.compile(rf"(?<![\w$.])(?:{'|'.join(map(re.escape, names))})\s*[.(<\[]")
    for number in range(line + 1, len(source.lines)):
        text = source.lines[number]
        if used.search(text) and not BORROWING.match(text) and not COMMENT.match(text):
            return number
    return None


def source_of(shelf: Shelf, name: str) -> Source:
    name = name.strip().strip("/")
    if name in shelf.files:
        return shelf.files[name]
    close = [source for path, source in shelf.files.items() if path.endswith(f"/{name}")]
    if len(close) != 1:
        raise Unconfirmed(f"There is no file {name}.")
    return close[0]


def confirm(shelf: Shelf, claim: Claim, named: set[str] = frozenset()) -> Proof:
    source = source_of(shelf, claim.file)
    wanted = next((squeeze(line) for line in claim.code.split("\n") if not EMPTY.match(line)), "")
    if not wanted:
        raise Unconfirmed(f"The proof in {claim.file} has no code.")
    asked = claim.line - 1
    places = [number for number, line in enumerate(source.lines) if same(line, wanted) and not EMPTY.match(line)]
    if not places:
        raise Unconfirmed(f"{claim.file} has no line with this code: {claim.code.strip()[:120]}")
    line = min(places, key=lambda number: abs(number - asked))
    if COMMENT.match(source.lines[line]):
        raise Unconfirmed(f"Line {line + 1} of {claim.file} is a comment, and comments prove nothing.")
    if only_text(source, source.lines[line]) and not marked(shelf, source, line, named):
        raise Unconfirmed(f"Line {line + 1} of {claim.file} is a text of a page, and texts prove nothing.")
    if BORROWING.match(source.lines[line]):
        used = use_of(source, line)
        return shelf.proof_at(source, line if used is None else used, sure=used is not None)
    return shelf.proof_at(source, line, sure=source.language != "Manifest")
