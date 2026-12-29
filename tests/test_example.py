import asyncio
import json

import httpx
import pytest
from conftest import FILES, Script, Topics, refuses, says

from requisight import example
from requisight.code import Source
from requisight.github import Account
from requisight.llm import connection

POINTS = [{"quote": "zapytania SQL", "text": "Zapytania SQL", "search": "SQL", "kind": "must", "code": True}]


def answer(body, turn):
    if body["tools"][0]["function"]["name"] == "save_offer":
        return says(("save_offer", {"title": "Offer", "points": POINTS}))
    return says(("give_advice", {}))


@pytest.fixture
def record(monkeypatch, tmp_path):
    async def read_account(login, token):
        return Account([Source("shop", path, text) for path, text in FILES.items()], {})

    (tmp_path / "offer-pl.txt").write_text("Wymagania:\n- zapytania SQL", encoding="utf-8")
    (tmp_path / "example-pl.json").write_text("[]", encoding="utf-8")
    monkeypatch.setattr(example, "OFFERS", tmp_path)
    monkeypatch.setattr(example, "PAGE", tmp_path)
    monkeypatch.setattr(example, "reader", Topics)
    monkeypatch.setattr(example, "read_account", read_account)

    def run(answers):
        transport = httpx.MockTransport(Script(answers))
        monkeypatch.setattr(example, "connection", lambda account, token: connection(account, token, transport))
        asyncio.run(example.record("someone", ["pl"]))
        return json.loads((tmp_path / "example-pl.json").read_text(encoding="utf-8"))

    return run


def test_example_is_kept_in_the_order_of_reading(record):
    assert [event["type"] for event in record(answer)] == ["offer", "account", "verdict", "advice", "done"]


def test_broken_recording_leaves_the_old_example(record):
    assert record(lambda body, turn: refuses(429, 3036, "You have used up your daily free allocation.")) == []
