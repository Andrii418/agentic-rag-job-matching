import numpy as np
import pytest
from tokenizers import Tokenizer, models, pre_tokenizers

from requisight.reader import Reader

VOCABULARY = {"[UNK]": 0, "select": 1, "join": 2, "retry": 3, "rare": 4}


@pytest.fixture
def small(tmp_path):
    tokenizer = Tokenizer(models.WordLevel(VOCABULARY, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    tokenizer.save(str(tmp_path / "tokenizer.json"))
    np.savez(
        tmp_path / "reader.npz",
        table=np.array([[0, 0], [127, 0], [127, 10], [0, 127]], dtype=np.int8),
        scale=np.full(4, 1 / 127, dtype=np.float32),
        weight=np.array([1, 1, 2, 1], dtype=np.float32),
        lift=np.eye(3, 2, dtype=np.float32),
        kept=np.array([1, 2, 3], dtype=np.int32),
    )
    return Reader(tmp_path)


def test_similar_words_are_close_and_others_are_far(small):
    select, join, retry = small.encode(["select", "join", "retry"])
    assert select @ join > 0.95
    assert abs(select @ retry) < 0.01


def test_vectors_have_length_one_and_do_not_depend_on_neighbours(small):
    texts = ["select join", "retry", "select retry retry"]
    together = small.encode(texts)
    alone = np.concatenate([small.encode([text]) for text in texts])
    assert np.allclose(together, alone)
    assert np.allclose(np.linalg.norm(together, axis=1), 1)


def test_unknown_words_and_empty_texts_are_harmless(small):
    assert np.allclose(small.encode(["select rare"]), small.encode(["select"]))
    assert not small.encode(["", "rare"]).any()
    assert small.encode([]).shape == (0, 3)


def test_heavier_word_decides(small):
    mixed = small.encode(["join retry"])[0]
    join, retry = small.encode(["join", "retry"])
    assert mixed @ join > mixed @ retry
