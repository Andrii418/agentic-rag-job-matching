import numpy as np
import pytest
from fastapi.testclient import TestClient

from requisight import app as server
from requisight.code import Source
from requisight.github import LimitReached


class Plain:
    @staticmethod
    def encode(texts):
        return np.ones((len(texts), 1), dtype=np.float32)

    @staticmethod
    def ask(question):
        return np.ones(1, dtype=np.float32)


@pytest.fixture
def client(monkeypatch):
    calls = []

    async def read(login):
        calls.append(login)
        if login == "busy":
            raise LimitReached(login)
        return [Source("site", "api.py", 'app = FastAPI()\n\n@app.get("/")\ndef home():\n    return "fastapi"\n')]

    monkeypatch.setattr(server, "read_account", read)
    monkeypatch.setattr(server, "reader", Plain)
    server.shelves.clear()
    with TestClient(server.app) as client:
        client.calls = calls
        yield client


def test_report_shows_the_line_that_proves_the_requirement(client):
    report = client.post("/api/search", json={"login": "someone", "requirements": ["FastAPI", " ", "Kafka"]}).json()
    assert [answer["verdict"] for answer in report["answers"]] == ["found", "missing"]
    proof = report["answers"][0]["findings"][0]["proofs"][0]
    assert proof["line"] == 3
    assert proof["code"][proof["line"] - proof["start"]] == '@app.get("/")'


def test_account_is_read_once(client):
    for _ in range(2):
        client.post("/api/search", json={"login": "Someone", "requirements": ["Python"]})
    assert client.calls == ["Someone"]


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"login": "not a login", "requirements": ["SQL"]}, 404),
        ({"login": "busy", "requirements": ["SQL"]}, 429),
        ({"login": "someone", "requirements": []}, 422),
        ({"login": "someone", "requirements": ["  "]}, 422),
    ],
)
def test_problems_have_their_own_answers(client, body, status):
    assert client.post("/api/search", json=body).status_code == status


def test_page_and_health(client):
    assert "Requisight" in client.get("/").text
    assert client.get("/style.css").status_code == 200
    assert client.get("/api/health").json() == {"status": "ok"}


def test_code_of_an_account_is_forgotten(client, monkeypatch):
    monkeypatch.setattr(server, "KEPT_SECONDS", 0)
    client.post("/api/search", json={"login": "someone", "requirements": ["FastAPI"]})
    client.get("/api/health")
    assert not server.shelves
