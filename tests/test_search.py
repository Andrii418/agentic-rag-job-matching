import re

import numpy as np
import pytest

from requisight.code import Source
from requisight.search import Shelf

TOPICS = ("retry|attempt|fails|again", "distance|haversine|coordinates|points", "theme|dark|light", "select|join|sql")
FILES = {
    "shop/client.py": "import httpx\n\n\ndef load(address):\n    for attempt in range(3):\n        try:\n"
    "            return httpx.get(address)\n        except httpx.HTTPError:\n            again(attempt)\n",
    "shop/map.py": "def distance(a, b):\n    return haversine(a, b)\n",
    "shop/queries.py": 'ORDERS = """\n    SELECT o.id\n    FROM orders o\n    JOIN users u ON u.id = o.user_id\n"""\n',
    "tests/test_map.py": "from shop.map import distance\n\n\ndef test_distance():\n"
    "    assert distance((0, 0), (0, 0)) == 0\n",
    "requirements.txt": "httpx\npsycopg\n",
}


class Topics:
    @staticmethod
    def encode(texts):
        counts = [[len(re.findall(topic, text, re.IGNORECASE)) for topic in TOPICS] for text in texts]
        vectors = np.array(counts, dtype=np.float32)
        return vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9)

    def ask(self, question):
        return self.encode([question])[0]


@pytest.fixture
def shelf():
    return Shelf("someone", [Source("shop", path, text) for path, text in FILES.items()], Topics(), 0.6)


def test_named_technology_points_at_the_line(shelf):
    answer = shelf.search("Pisanie zapytań SQL")
    proof = answer.findings[0].proofs[0]
    assert answer.verdict == "found"
    assert proof.source.lines[proof.line].strip().startswith("JOIN")
    assert proof.url == "https://github.com/someone/shop/blob/main/shop/queries.py#L4"
    assert proof.start <= proof.line < proof.stop


def test_technology_without_a_trace_is_missing(shelf):
    answer = shelf.search("Praktyczna znajomość Apache Spark")
    assert answer.verdict == "missing"
    assert not answer.findings[0].proofs


def test_one_of_two_technologies_is_partly(shelf):
    assert shelf.search("SQL and Kubernetes").verdict == "partly"


def test_requirement_without_known_words_is_found_by_meaning(shelf):
    answer = shelf.search("Trying again when a call fails")
    assert answer.verdict == "possible"
    assert answer.findings[0].skill is None
    assert answer.findings[0].proofs[0].source.path == "shop/client.py"


def test_nothing_similar_gives_no_proof(shelf):
    assert shelf.search("Obsługa klienta w restauracji").verdict == "missing"


def test_program_code_comes_before_its_tests(shelf):
    paths = [proof.source.path for proof in shelf.search("distance between points").findings[0].proofs]
    assert paths.index("shop/map.py") < paths.index("tests/test_map.py")


def test_git_is_visible_on_the_account_and_not_in_the_code(shelf):
    answer = shelf.search("Praktyczna znajomość Gita i code review")
    assert answer.verdict == "account"
    both = shelf.search("Git, Python")
    assert [(finding.skill.key, finding.state) for finding in both.findings] == [("git", "unseen"), ("python", "sure")]
    assert both.verdict == "found"


def test_language_skills_are_not_judged_by_the_code(shelf):
    assert shelf.search("Język angielski na poziomie B2").verdict == "unseen"


def test_proven_technology_makes_its_general_name_unnecessary():
    text = 'from fastapi import FastAPI\n\napp = FastAPI()\n\n\n@app.get("/")\ndef home():\n    return 1'
    shelf = Shelf("someone", [Source("site", "api.py", text)], Topics(), 0.6)
    assert [item.skill.key for item in shelf.search("REST API in Python with FastAPI").findings] == ["fastapi"]
    django = shelf.search("Python, Django").findings
    assert [(item.skill.key, bool(item.proofs)) for item in django] == [("python", True), ("django", False)]


def test_a_package_that_is_only_listed_has_to_be_checked():
    listed = Source("site", "requirements.txt", "kafka-python\n")
    assert Shelf("someone", [listed], Topics(), 0.6).search("Kafka").verdict == "possible"
    used = Source("site", "send.py", "from kafka import KafkaProducer\n\nproducer = KafkaProducer()\n")
    answer = Shelf("someone", [listed, used], Topics(), 0.6).search("Kafka")
    assert answer.verdict == "found"
    assert [proof.source.path for proof in answer.findings[0].proofs] == ["send.py"]
