from functools import cached_property, lru_cache
from pathlib import Path

import numpy as np
from onnxruntime import InferenceSession, SessionOptions
from tokenizers import Tokenizer

from requisight.paths import MODEL

LONGEST_CODE, LONGEST_QUESTION = 512, 64
PORTION = 64


class Reader:
    def __init__(self, folder: Path = MODEL) -> None:
        self.folder = folder
        with np.load(folder / "reader.npz") as pack:
            self.table, self.scale, self.weight, self.lift = (
                pack[name] for name in ("table", "scale", "weight", "lift")
            )
            kept = pack["kept"]
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.no_padding()
        self.tokenizer.enable_truncation(LONGEST_CODE)
        self.known = np.zeros(self.tokenizer.get_vocab_size(), dtype=np.int32)
        self.known[kept] = np.arange(1, len(kept) + 1)

    @cached_property
    def network(self) -> InferenceSession:
        options = SessionOptions()
        options.intra_op_num_threads = 2
        return InferenceSession(str(self.folder / "question.onnx"), options, providers=["CPUExecutionProvider"])

    def ask(self, question: str) -> np.ndarray:
        tokens = self.tokenizer.encode(question).ids[:LONGEST_QUESTION]
        return self.network.run(None, {"tokens": np.array([tokens], dtype=np.int64)})[0][0]

    def encode(self, texts: list[str]) -> np.ndarray:
        parts = [self._portion(texts[at : at + PORTION]) for at in range(0, len(texts), PORTION)]
        return np.concatenate(parts) if parts else np.zeros((0, len(self.lift)), dtype=np.float32)

    def _portion(self, texts: list[str]) -> np.ndarray:
        rows = []
        for item in self.tokenizer.encode_batch(texts, add_special_tokens=False):
            tokens = self.known[item.ids]
            rows.append(np.concatenate([[0], tokens[tokens > 0]]))
        tokens = np.concatenate(rows).astype(np.int32)
        starts = np.concatenate([[0], np.cumsum([len(row) for row in rows])[:-1]])
        weights = np.where(tokens > 0, self.weight[tokens], 0)
        sums = np.add.reduceat(self.table[tokens] * (self.scale[tokens] * weights)[:, None], starts, axis=0)
        pooled = sums / np.maximum(np.add.reduceat(weights, starts), 1e-6)[:, None]
        vectors = pooled @ self.lift.T
        return (vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9)).astype(np.float32)


@lru_cache
def reader() -> Reader:
    return Reader()
