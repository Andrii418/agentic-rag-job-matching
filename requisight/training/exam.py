import argparse
from collections import Counter
from collections.abc import Callable

import numpy as np

from requisight.paths import BASE_MODEL, BUILD
from requisight.search import words
from requisight.training.batches import Lessons, document

Encode = Callable[[list[str]], np.ndarray]
Compare = Callable[[list[str], list[str]], np.ndarray]
TOP = 5
MOST = 5_000


def by_words(questions: list[str], documents: list[str]) -> np.ndarray:
    terms = [Counter(words(text)) for text in documents]
    seen = Counter(term for counts in terms for term in counts)
    average = sum(sum(counts.values()) for counts in terms) / len(terms)
    scores = np.zeros((len(questions), len(documents)), dtype=np.float32)
    for row, question in enumerate(questions):
        for term in set(words(question)) & seen.keys():
            rarity = np.log(1 + (len(terms) - seen[term] + 0.5) / (seen[term] + 0.5))
            for column, counts in enumerate(terms):
                if term in counts:
                    length = 0.25 + 0.75 * sum(counts.values()) / average
                    scores[row, column] += rarity * counts[term] * 2.2 / (counts[term] + 1.2 * length)
    return scores


def by_vectors(encode: Encode, ask: Encode | None = None) -> Compare:
    return lambda questions, documents: np.asarray((ask or encode)(questions)) @ np.asarray(encode(documents)).T


def examine(compare: Compare, exam: Lessons) -> dict[str, float]:
    rows = exam.fragments[:MOST]
    questions = [exam.phrase(key) for key in exam.keys]
    scores = compare(questions, [document(row["path"], row["text"]) for row in rows])
    top = np.argsort(-scores, axis=1)[:, :TOP]
    hits = np.array([[key in rows[n]["skills"] for n in line] for key, line in zip(exam.keys, top, strict=True)])
    pairs = exam.described[:MOST]
    found = compare([pair["words"] for pair in pairs], [pair["text"] for pair in pairs])
    rank = (found > np.diag(found)[:, None]).sum(1) + 1
    return {
        "first": round(float(hits[:, 0].mean()), 3),
        "of_five": round(float(hits.mean()), 3),
        "described": round(float((1 / rank).mean()), 3),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("models", nargs="*", default=["words", "base", "teacher", "reader"])
    exam = Lessons(exam=True)
    for name in parser.parse_args().models:
        if name == "words":
            compare = by_words
        elif name == "reader":
            from requisight.reader import Reader

            small = Reader()
            compare = by_vectors(small.encode, lambda texts, small=small: np.stack([small.ask(text) for text in texts]))
        else:
            from requisight.training.teacher import Encoder

            encoder = Encoder(BASE_MODEL if name == "base" else BUILD / name)
            compare = by_vectors(lambda texts, encoder=encoder: encoder.encode(texts).cpu().numpy())
        print(name, examine(compare, exam), flush=True)


if __name__ == "__main__":
    main()
