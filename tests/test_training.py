import json

import pytest

pa = pytest.importorskip("pyarrow")
pq = pytest.importorskip("pyarrow.parquet")

from requisight.code import Source, split  # noqa: E402
from requisight.skills import skills  # noqa: E402
from requisight.training import batches  # noqa: E402
from requisight.training.lessons import choose, described, held_out, labels  # noqa: E402
from requisight.translate import to_english  # noqa: E402


@pytest.fixture
def lessons(tmp_path, monkeypatch):
    def row(skill, strength, number):
        return {
            "repo": f"r{number}",
            "path": "a.py",
            "text": f"code {number}",
            "skills": json.dumps({skill: [strength, 0]}),
            "exam": False,
        }

    rows = [row("sql", 3, n) for n in range(20)] + [row("docker", 3, n) for n in range(20)]
    rows += [row("sql", 1, n) for n in range(20)]
    pairs = [{"words": f"does thing {n}", "text": f"def thing_{n}(): ...", "exam": False} for n in range(10)]
    pq.write_table(pa.Table.from_pylist(rows), tmp_path / "fragments.parquet")
    pq.write_table(pa.Table.from_pylist(pairs), tmp_path / "described.parquet")
    monkeypatch.setattr(batches, "LESSONS", tmp_path)
    monkeypatch.setattr(batches, "own_examples", list)
    return batches.Lessons(exam=False)


def test_batch_marks_right_answers_and_leaves_doubtful_ones_out(lessons):
    batch = lessons.batch(asked=8, described=4, extra=12)
    assert batch.positive.shape == (len(batch.questions), len(batch.documents))
    assert batch.positive.any(axis=1).all()
    assert not (batch.positive & ~batch.allowed).any()
    assert (~batch.allowed).any()
    assert batch.positive[-4:].sum() == 4


def test_last_phrase_is_kept_for_the_exam(lessons):
    taught = {lessons.phrase("sql") for _ in range(300)}
    assert to_english(lessons.phrases["sql"][-1]) not in taught
    lessons.exam = True
    assert lessons.phrase("sql") == to_english(lessons.phrases["sql"][-1])


def test_every_skill_visible_in_code_has_phrases(lessons):
    taught = {skill.key for skill in skills() if skill.visible == "code" and not skill.umbrella}
    assert taught == set(lessons.phrases)


def test_written_examples_belong_to_known_skills():
    for row in batches.own_examples():
        assert set(row["skills"]) <= set(skills().all)


def test_function_and_its_description_become_a_pair():
    lines = [
        "def area(a, b):",
        '    """Return the area of a rectangle."""',
        "    if a < 0:",
        "        raise ValueError",
        "    return a * b",
    ]
    pair = described(Source("someone/repo", "shapes.py", "\n".join(lines)))[0]
    assert pair["words"] == "Return the area of a rectangle."
    assert "rectangle" not in pair["text"]


def test_labels_remember_the_place_of_the_sign():
    text = 'from fastapi import FastAPI\n\napp = FastAPI()\n\n\n@app.get("/")\ndef home():\n    return 1'
    source = Source("someone/repo", "api.py", text)
    found = json.loads(labels(source)[0]["skills"])
    assert split(source)[0].lines[found["fastapi"][1]].startswith("@app.get")


def test_whole_repository_is_on_one_side():
    assert held_out("someone/repo", "a/b.py") == held_out("someone/repo", "c/d.py")


def test_copies_are_taken_once():
    import random

    rows = [{"repo": f"r{n}", "text": "same   text"} for n in range(5)] + [{"repo": "x", "text": "other"}]
    assert len(choose(rows, 10, random.Random(1))) == 2
