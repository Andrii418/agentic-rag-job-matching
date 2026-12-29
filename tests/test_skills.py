import re

import pytest

from requisight.code import Source
from requisight.skills import skills


def keys(text):
    return [skill.key for skill in skills().mentioned(text)]


@pytest.mark.parametrize(
    ("requirement", "expected"),
    [
        ("Podstawowa znajomość Reacta", ["react"]),
        ("Umiejętność skryptowania w Bashu i Pythonie", ["shell", "python"]),
        ("Doświadczenie w budowaniu API z wykorzystaniem FastAPI", ["rest-api", "fastapi"]),
        ("JavaScript/TypeScript", ["javascript", "typescript"]),
        ("Java 17", ["java"]),
        ("Znajomość C++ oraz .NET", ["cpp", "csharp"]),
        ("Experience with RAG and vector databases", ["rag", "vector-database"]),
        ("the rest of the team", []),
        ("Good communication skills", ["beyond"]),
        ("Język angielski na poziomie B2", ["beyond"]),
        ("AI, R", ["ai", "r-language"]),
    ],
)
def test_skills_are_recognised_in_both_languages(requirement, expected):
    assert keys(requirement) == expected


@pytest.mark.parametrize(
    ("path", "text", "key", "line"),
    [
        (
            "api.py",
            'from fastapi import FastAPI\n\napp = FastAPI()\n\n@app.get("/items")\ndef items():\n    return []',
            "fastapi",
            4,
        ),
        ("queries.py", 'QUERY = """\nSELECT a.id\nFROM a\nLEFT JOIN b ON b.id = a.id\n"""', "sql", 3),
        ("train.py", "import torch\n\nfor x in data:\n    loss = model(x)\n    loss.backward()", "pytorch", 4),
        ("Dockerfile", "FROM python:3.13\nWORKDIR /app\nRUN pip install .", "docker", 2),
        ("app/page.tsx", 'import { useState } from "react";\n\nconst [a, b] = useState(0);', "react", 2),
        (
            ".github/workflows/tests.yml",
            "on: push\njobs:\n  tests:\n    runs-on: ubuntu-latest\n    steps:\n      - run: pytest",
            "ci-cd",
            5,
        ),
    ],
)
def test_the_most_telling_line_is_found(path, text, key, line):
    lines = skills().signs(Source("repo", path, text))[key]
    assert min(lines, key=lines.get) == line


def test_a_package_list_is_the_weakest_sign():
    found = skills().signs(Source("repo", "requirements.txt", "fastapi>=0.115\nhttpx"))
    assert found["fastapi"][0] > len(skills()["fastapi"].code)


def test_comment_is_not_a_proof_and_use_is_stronger_than_import():
    text = "import torch\n# loss.backward() goes here\nloss.backward()"
    lines = skills().signs(Source("repo", "train.py", text))["pytorch"]
    assert 1 not in lines
    assert lines[2] < lines[0]


def test_reading_from_a_database_is_not_an_api_call():
    code = "user = session.get(User, 1)\nreply = client.get(url)"
    assert set(skills().signs(Source("repo", "a.py", code))["api-integration"]) == {1}


def test_general_term_takes_signs_from_what_it_covers():
    found = skills().signs(Source("repo", "train.py", "import torch\n\nloss.backward()"))
    assert found["ai"] == {line: found["pytorch"][line] for line in found["pytorch"]}
    assert "backend" not in found


def test_words_alone_do_not_make_a_sign():
    found = skills().signs(Source("repo", "notes.py", "# I would like to learn Kafka, Spark and Kubernetes\nvalue = 1"))
    assert not {"queues", "spark", "kubernetes"} & found.keys()


def test_quick_check_never_hides_a_match():
    for skill in skills():
        for sign in skill.code:
            assert sign.anchors, (skill.key, sign.pattern.pattern)
            assert all(word == word.lower() for word in sign.anchors)


def test_dictionary_is_consistent():
    book = skills()
    for skill in book:
        assert skill.name and skill.words
        assert set(skill.parents) <= set(book.all)
        assert skill.key not in book.ancestors(skill.key)
        assert re.fullmatch(r"[a-z0-9-]+", skill.key)


def test_every_product_is_known_by_its_name():
    for skill in skills():
        for product in skill.products:
            assert product in skill.products_in(f"Znajomość {product}"), product
            assert skill in skills().mentioned(f"Znajomość {product}"), product


def test_samples_of_code_in_tests_are_not_signs():
    sample = '''import pytest

PAGE = """
from fastapi import FastAPI
app = FastAPI()
"""


@pytest.mark.parametrize("code", ["app = FastAPI()", 'const [a, b] = useState(0)'])
def test_code(code):
    assert "it's fine" and "model.fit(a, b)"
    app = FastAPI()
'''
    signs = skills().signs(Source("shop", "tests/test_code.py", sample))
    assert set(signs["fastapi"]) == {11}
    assert "react" not in signs
    assert "pytest" in signs
    outside = skills().signs(Source("shop", "samples.py", sample))
    assert set(outside["fastapi"]) == {3, 4, 8, 11}
