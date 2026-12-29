import ast
import hashlib
import json
import random
import re
import warnings
import zipfile
from collections import Counter, defaultdict, deque
from concurrent.futures import ProcessPoolExecutor
from itertools import chain
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from requisight.code import Source, handwritten, language, readable, split
from requisight.paths import BUILD, OPEN_CODE, PROJECTS
from requisight.skills import skills

LICENCES = {"mit", "apache-2.0", "bsd-2-clause", "bsd-3-clause", "isc", "unlicense", "cc0-1.0"}
LESSONS = BUILD / "lessons"
WORKERS = 6
COMMON = 0.12
MOST_PER_SKILL = 1_800
MOST_PLAIN = 40_000
MOST_DESCRIBED = 90_000
LONGEST = 2_400


def share(text: str) -> float:
    return int.from_bytes(hashlib.blake2b(text.encode(), digest_size=4).digest()) / 2**32


def held_out(repo: str, path: str) -> bool:
    place = repo if "/" in repo and not repo.startswith("fresh/") else f"{repo}/{'/'.join(path.split('/')[:2])}"
    return share(place) < 0.06


def labels(source: Source) -> list[dict]:
    signs = skills().signs(source)
    rows = []
    for fragment in split(source):
        found = {}
        for key, lines in signs.items():
            inside = {line: rank for line, rank in lines.items() if fragment.start <= line < fragment.stop}
            if inside:
                strength = len(set(inside.values())) + (min(inside.values()) < 4)
                found[key] = [strength, min(inside, key=inside.get) - fragment.start]
        rows.append(
            {
                "repo": source.repo,
                "path": source.path,
                "language": source.language,
                "text": fragment.text[:LONGEST],
                "skills": json.dumps(found),
                "exam": held_out(source.repo, source.path),
            }
        )
    return rows


def described(source: Source) -> list[dict]:
    try:
        tree = ast.parse(source.text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return []
    rows = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) or not ast.get_docstring(node):
            continue
        words = re.split(r"\n\s*\n|(?<=[a-z)])\.\s", ast.get_docstring(node).strip())[0]
        words = re.sub(r"\s+", " ", words)
        lines = source.lines[node.lineno - 1 : node.end_lineno]
        opening = node.body[0]
        body = lines[: opening.lineno - node.lineno] + lines[opening.end_lineno - node.lineno + 1 :]
        if 4 <= len(words.split()) <= 24 and len(body) >= 4 and words.isascii() and ">>>" not in words:
            rows.append(
                {
                    "words": words,
                    "text": "\n".join(body)[:LONGEST],
                    "exam": held_out(source.repo, source.path),
                }
            )
    return rows


def study(sources: list[tuple[str, str, str]]) -> tuple[list[dict], list[dict]]:
    warnings.simplefilter("ignore")
    fragments, pairs = [], []
    for repo, path, text in sources:
        if not handwritten(text):
            continue
        source = Source(repo, path, text)
        fragments += labels(source)
        if source.language == "Python":
            pairs += described(source)
    return fragments, pairs


def open_code():
    for file in sorted(OPEN_CODE.glob("*.parquet")):
        for batch in pq.ParquetFile(file).iter_batches(4_000):
            columns = (batch[name].to_pylist() for name in ("repo_name", "path", "content", "license", "size"))
            part = []
            for repo, path, text, licence, size in zip(*columns, strict=True):
                if licence not in LICENCES or not readable(path, int(size)):
                    continue
                if language(path) in {"C", "C++", "PHP", "Java", "C#"} and share(repo + path) > 0.4:
                    continue
                part.append((repo, path, text))
            yield part


def fresh_projects():
    for file in sorted(PROJECTS.glob("*.zip")):
        part = []
        with zipfile.ZipFile(file) as pack:
            for item in pack.infolist():
                path = item.filename.partition("/")[2]
                if not item.is_dir() and readable(path, item.file_size):
                    part.append((f"fresh/{file.stem}", path, pack.read(item).decode("utf-8", "replace")))
        for start in range(0, len(part), 500):
            yield part[start : start + 500]


def studied(pool: ProcessPoolExecutor, parts, most: int = 2 * WORKERS):
    waiting = deque()
    for part in parts:
        waiting.append(pool.submit(study, part))
        if len(waiting) >= most:
            yield waiting.popleft().result()
    while waiting:
        yield waiting.popleft().result()


def choose(rows: list[dict], most: int, dice: random.Random) -> list[dict]:
    dice.shuffle(rows)
    seen, kept, per_repo = set(), [], Counter()
    for row in rows:
        mark = hashlib.blake2b(re.sub(r"\W+", "", row["text"])[:400].encode(), digest_size=8).digest()
        if mark in seen or per_repo[row["repo"]] >= max(12, most // 12):
            continue
        seen.add(mark)
        per_repo[row["repo"]] += 1
        kept.append(row)
        if len(kept) >= most:
            break
    return kept


def write(rows: list[dict], name: str) -> None:
    pq.write_table(pa.Table.from_pylist(rows), LESSONS / name)
    print(f"{name}: {len(rows)} rows, {Path(LESSONS / name).stat().st_size / 1e6:.0f} MB")


def main() -> None:
    LESSONS.mkdir(parents=True, exist_ok=True)
    dice = random.Random(7)
    by_skill, plain, pairs = defaultdict(list), [], []
    with ProcessPoolExecutor(WORKERS) as pool:
        for fragments, words in studied(pool, chain(fresh_projects(), open_code())):
            pairs += words
            for row in fragments:
                found = json.loads(row["skills"])
                strong = [key for key, (strength, _) in found.items() if strength >= 2]
                for key in strong:
                    if len(by_skill[key]) < 30_000 or dice.random() < COMMON:
                        by_skill[key].append(row)
                if not strong and dice.random() < COMMON:
                    plain.append(row)
    print("fragments per skill:", {key: len(rows) for key, rows in sorted(by_skill.items(), key=lambda i: len(i[1]))})
    chosen = {}
    for key in sorted(by_skill, key=lambda key: len(by_skill[key])):
        for exam in (True, False):
            rows = [row for row in by_skill[key] if row["exam"] is exam]
            for row in choose(rows, 60 if exam else MOST_PER_SKILL, dice):
                chosen[id(row)] = row
    for row in choose(plain, MOST_PLAIN, dice):
        chosen[id(row)] = row
    write(list(chosen.values()), "fragments.parquet")
    dice.shuffle(pairs)
    write(pairs[:MOST_DESCRIBED], "described.parquet")


if __name__ == "__main__":
    main()
