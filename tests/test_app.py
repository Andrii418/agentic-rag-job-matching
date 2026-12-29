import asyncio
import json
from operator import itemgetter

import httpx
import pytest
from conftest import FILES, Script, Topics, says
from fastapi.testclient import TestClient

from requisight import app as server
from requisight.code import Source
from requisight.github import Account, LimitReached, UnknownAccount
from requisight.llm import connection

OFFER = "Wymagania:\n- zapytania SQL\n- Kafka"
POINTS = [{"quote": "zapytania SQL", "text": "Zapytania SQL", "search": "SQL queries", "kind": "must", "code": True}]
JOIN = {"file": "shop/shop/queries.py", "line": 4, "code": "JOIN users u ON u.id = o.user_id"}


def answer(body, turn):
    tools = {tool["function"]["name"] for tool in body["tools"]}
    if "save_offer" in tools:
        return says(("save_offer", {"title": "Offer", "points": POINTS}))
    if "give_advice" in tools:
        return says(("give_advice", {}))
    return says(("decide", {"verdict": "found", "reason": "Kod łączy tabele.", "proofs": [JOIN]}))


@pytest.fixture
def script(monkeypatch):
    script = Script(answer)
    transport = httpx.MockTransport(script)
    monkeypatch.setattr(server, "connection", lambda account, token: connection(account, token, transport))
    return script


@pytest.fixture
def client(monkeypatch, script):
    read = []

    async def read_account(login, token):
        read.append(login)
        if login == "nobody":
            raise UnknownAccount(login)
        if login == "busy":
            raise LimitReached(login)
        return Account([Source("shop", path, text) for path, text in FILES.items()], {"shop": "Prices of toys"})

    monkeypatch.setattr(server, "read_account", read_account)
    monkeypatch.setattr(server, "reader", Topics)
    with TestClient(server.app) as client:
        client.read = read
        yield client


@pytest.fixture
def with_key(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "account")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "key")


def analyse(client, login="someone", offer=OFFER):
    response = client.post("/api/analyses", json={"login": login, "offer": offer})
    assert response.status_code == 200
    return [json.loads(line) for line in response.text.splitlines()]


def test_analysis_is_streamed_line_by_line(with_key, client):
    events = analyse(client)
    assert {event["type"] for event in events} == {"offer", "account", "verdict", "advice", "done"}
    verdict = min((event for event in events if event["type"] == "verdict"), key=itemgetter("id"))
    assert verdict["reason"] == "Kod łączy tabele."
    assert verdict["proofs"][0]["code"][3].strip() == "JOIN users u ON u.id = o.user_id"


def test_same_analysis_costs_nothing_the_second_time(with_key, client, script):
    first = analyse(client)
    asked = len(script.asked)
    assert analyse(client, "https://github.com/SomeOne", f"  {OFFER}  ") == first
    assert len(script.asked) == asked
    assert client.read == ["someone"]


def test_without_a_key_the_search_answers(client, script):
    events = analyse(client)
    assert events[0] == {"type": "note", "code": "no_key"}
    verdicts = {event["id"]: event["verdict"] for event in events if event["type"] == "verdict"}
    assert verdicts == {0: "found", 1: "missing"}
    assert not script.asked


def test_daily_limit_is_respected(monkeypatch, with_key, client, script):
    monkeypatch.setattr(client.app.state.store, "spent", lambda: 1e9)
    assert analyse(client)[0] == {"type": "note", "code": "ai_limit"}
    assert not script.asked


@pytest.mark.parametrize(
    ("login", "code"), [("not a login", "unknown_account"), ("nobody", "unknown_account"), ("busy", "github_limit")]
)
def test_problems_with_the_account(client, login, code):
    assert analyse(client, login)[-1] == {"type": "problem", "code": code}


def test_broken_database_is_told_to_the_page(client, monkeypatch):
    def broken(*_):
        raise OSError("no connection")

    monkeypatch.setattr(client.app.state.store, "report", broken)
    assert analyse(client) == [{"type": "problem", "code": "failed"}]


def test_cleaning_goes_on_after_an_error(monkeypatch):
    class Store:
        cleaned = 0

        def clean(self):
            self.cleaned += 1
            if self.cleaned == 1:
                raise OSError("no connection")

    async def three_rounds(store):
        monkeypatch.setattr(server, "HOUR", 0)
        task = asyncio.create_task(server.clean(store))
        while store.cleaned < 3:
            await asyncio.sleep(0)
        task.cancel()

    store = Store()
    asyncio.run(asyncio.wait_for(three_rounds(store), 5))
    assert store.cleaned >= 3


@pytest.mark.parametrize("body", [{}, {"login": "someone", "offer": ""}, {"login": "someone", "offer": "x" * 20_001}])
def test_wrong_orders_are_refused(client, body):
    assert client.post("/api/analyses", json=body).status_code == 422


def test_page_and_health(client):
    assert "Requisight" in client.get("/").text
    assert client.get("/style.css").status_code == 200
    assert client.get("/api/health").json() == {"status": "ok"}
