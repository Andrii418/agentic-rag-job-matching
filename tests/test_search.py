import pytest
from conftest import Topics

from requisight.agent import from_search
from requisight.code import Source
from requisight.search import Shelf, beyond_names


@pytest.mark.parametrize(
    ("requirement", "verdict", "absent"),
    [
        ("SQL i Kubernetes", "partly", ["kubernetes"]),
        ("SQL lub Oracle", "found", []),
        ("Kubernetes lub Docker", "missing", ["kubernetes", "docker"]),
        ("SQL oraz AWS/GCP", "partly", ["aws", "gcp"]),
        ("CI/CD i SQL", "partly", ["ci-cd"]),
        ("Python, Kafka, Docker", "partly", ["queues", "docker"]),
    ],
)
def test_and_with_or_are_understood(shelf, requirement, verdict, absent):
    answer = shelf.search(requirement)
    assert (answer.verdict, [finding.skill.key for finding in answer.absent]) == (verdict, absent)


@pytest.mark.parametrize(
    ("text", "rest"),
    [
        ("Bardzo dobra znajomość Pythona i SQL", set()),
        ("Rozwijanie aplikacji w FastAPI", set()),
        ("Hands-on experience with Docker or Kubernetes", set()),
        ("Komercyjne doświadczenie w Pythonie", {"komercyjne"}),
        ("Optymalizacja zapytań SQL", {"query", "request"}),
    ],
)
def test_words_beyond_the_names(text, rest):
    assert beyond_names(text) == rest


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
    shelf = Shelf.build("someone", [Source("site", "api.py", text)], Topics(), 0.6)
    assert [item.skill.key for item in shelf.search("REST API in Python with FastAPI").findings] == ["fastapi"]
    django = shelf.search("Python, Django").findings
    assert [(item.skill.key, bool(item.proofs)) for item in django] == [("python", True), ("django", False)]


def test_a_package_that_is_only_listed_has_to_be_checked():
    listed = Source("site", "requirements.txt", "kafka-python\n")
    assert Shelf.build("someone", [listed], Topics(), 0.6).search("Kafka").verdict == "possible"
    used = Source("site", "send.py", "from kafka import KafkaProducer\n\nproducer = KafkaProducer()\n")
    answer = Shelf.build("someone", [listed, used], Topics(), 0.6).search("Kafka")
    assert answer.verdict == "found"
    assert [proof.source.path for proof in answer.findings[0].proofs] == ["send.py"]


CONSUMER = """from confluent_kafka import Consumer

orders = Consumer({"bootstrap.servers": "kafka:9092", "group.id": "shop"})
orders.subscribe(["orders"])


def next_order():
    return orders.poll(1.0)
"""


@pytest.mark.parametrize(
    ("requirement", "verdict", "seen", "absent"),
    [
        ("Kafka", "found", ["Kafka"], []),
        ("Kolejki wiadomości", "found", ["Kolejki i brokery wiadomości"], []),
        ("Kafka lub RabbitMQ", "found", ["Kafka"], []),
        ("Kafka i RabbitMQ", "partly", ["Kafka"], ["RabbitMQ"]),
        ("RabbitMQ", "partly", ["Kafka"], ["RabbitMQ"]),
        ("RabbitMQ lub Celery", "partly", ["Kafka"], ["RabbitMQ", "Celery"]),
        ("Kolejki, np. RabbitMQ", "found", ["Kafka"], []),
        ("Snowflake", "missing", [], ["Snowflake"]),
        ("Hurtownie danych", "missing", [], ["Hurtownie danych"]),
        ("Snowflake lub Kafka", "found", ["Kafka"], []),
    ],
)
def test_product_is_not_replaced_by_its_relative(requirement, verdict, seen, absent):
    shelf = Shelf.build("someone", [Source("shop", "orders.py", CONSUMER)], Topics())
    judged = from_search(shelf.search(requirement), "pl")
    assert (judged.verdict, judged.seen, judged.absent) == (verdict, seen, absent)


def test_product_named_only_in_a_comment_is_absent():
    shelf = Shelf.build("someone", [Source("shop", "orders.py", f"# simpler than RabbitMQ\n{CONSUMER}")], Topics())
    assert from_search(shelf.search("RabbitMQ"), "pl").absent == ["RabbitMQ"]


def test_proof_comes_from_the_product_that_was_asked_for():
    worker = "from celery import Celery\n\napp = Celery('shop')\n\n\n@app.task\ndef pay(order):\n    return order\n"
    sources = [Source("shop", "orders.py", CONSUMER), Source("shop", "worker.py", worker)]
    shelf = Shelf.build("someone", sources, Topics())
    for product, path in (("Kafka", "orders.py"), ("Celery", "worker.py")):
        assert {proof.source.path for proof in shelf.search(product).findings[0].proofs} == {path}
