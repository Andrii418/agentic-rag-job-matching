import asyncio

import pytest
from conftest import FILES, Topics, refuses, says

from requisight.analysis import Analysis, mark_of
from requisight.code import Source
from requisight.github import UnknownAccount
from requisight.search import Shelf

OFFER = "Junior Python Developer. Wymagania: złączenia tabel w SQL, Kafka, ponawianie zapytań, angielski B2."
POINTS = [
    {"quote": "tabel w SQL", "text": "Złączenia tabel w SQL", "search": "SQL joins", "kind": "must", "code": True},
    {"quote": "Kafka", "text": "Kafka", "search": "Kafka consumer", "kind": "must", "code": True},
    {"quote": "ponawianie zapytań", "text": "Ponawianie", "search": "retry requests", "kind": "nice", "code": True},
    {"quote": "angielski B2", "text": "Angielski B2", "search": "English", "kind": "must", "code": False},
]
JOIN = {"file": "shop/shop/queries.py", "line": 4, "code": "JOIN users u ON u.id = o.user_id"}
ADVICE = {
    "add": [{"point": 1, "repository": "shop", "what": "Wysyłaj zamówienia do kolejki."}],
    "letter": "Piszę zapytania SQL ze złączeniami [1].",
    "questions": [{"proof": 1, "question": "Co zwróci zapytanie bez użytkownika?"}],
}


def answer(body, turn):
    tools = {tool["function"]["name"] for tool in body["tools"]}
    if "save_offer" in tools:
        return says(("save_offer", {"title": "Junior Python Developer", "points": POINTS}))
    if "give_advice" in tools:
        return says(("give_advice", ADVICE))
    return says(("decide", {"verdict": "found", "reason": "Kod łączy tabele.", "proofs": [JOIN]}))


async def shelf_for(login):
    if login == "nobody":
        raise UnknownAccount(login)
    files = {} if login == "empty" else FILES
    return Shelf.build(login, [Source("shop", path, text) for path, text in files.items()], Topics(), 0.6)


def run(llm, login="someone", offer=OFFER):
    async def collect():
        analysis = Analysis(login, offer, "pl", llm, shelf_for)
        return [event async for event in analysis.events()], analysis

    return asyncio.run(collect())


def test_whole_analysis(scripted):
    llm = scripted(answer)
    events, analysis = run(llm)
    kinds = [event["type"] for event in events]
    assert set(kinds[:2]) == {"offer", "account"}
    assert kinds[2:] == ["verdict"] * 4 + ["advice", "done"]
    verdicts = {event["id"]: event for event in events if event["type"] == "verdict"}
    assert [verdicts[number]["verdict"] for number in range(4)] == ["found", "missing", "found", "unseen"]
    assert verdicts[0]["proofs"][0]["url"].endswith("/shop/queries.py#L4")
    assert verdicts[1]["absent"] == ["Kafka"]
    assert verdicts[0]["proofs"][0]["code"][3] == [("s", "    JOIN users u ON u.id = o.user_id")]
    advice = events[-2]
    assert advice["letter"] == [{"text": "Piszę zapytania SQL ze złączeniami.", "proofs": [1]}]
    assert advice["proofs"] == [{"point": 0, "proof": 0}, {"point": 2, "proof": 0}]
    assert analysis.whole
    assert len(llm.script.asked) == 4


def test_offer_comes_back_with_its_requirements_marked(scripted):
    events, _ = run(scripted(answer))
    offer = next(event for event in events if event["type"] == "offer")
    marked = {text: number for line in offer["lines"] for text, number in line["parts"] if number is not None}
    assert marked == {"tabel w SQL": 0, "Kafka": 1, "ponawianie zapytań": 2, "angielski B2": 3}


def test_used_up_limit_leaves_the_search(scripted):
    used_up = refuses(429, 3036, "You have used up your daily free allocation of 10,000 neurons.")
    events, analysis = run(scripted(lambda body, turn: answer(body, turn) if turn == 1 else used_up))
    verdicts = {event["id"]: event["verdict"] for event in events if event["type"] == "verdict"}
    assert verdicts == {0: "found", 1: "missing", 2: "possible", 3: "unseen"}
    assert [event["code"] for event in events if event["type"] == "note"] == ["ai_limit"]
    assert events[-1] == {"type": "done", "whole": False}
    assert not analysis.whole


@pytest.mark.parametrize(
    ("refusal", "note", "asked"),
    [
        (refuses(401, 10000, "Authentication error"), "ai_key", 1),
        (refuses(404, 7003, "Could not route to the account"), "ai_error", 1),
    ],
)
def test_broken_access_is_noticed_at_once(scripted, refusal, note, asked):
    llm = scripted(lambda body, turn: refusal)
    events, _ = run(llm, offer="Wymagania:\n- zapytania SQL\n- ponawianie zapytań HTTP")
    assert [event["code"] for event in events if event["type"] == "note"] == [note]
    assert events[-1] == {"type": "done", "whole": False}
    assert len(llm.script.asked) == asked


def test_one_bad_answer_does_not_stop_the_rest(scripted):
    def once_bad(body, turn):
        return refuses(400, 5004, "Invalid data") if turn == 2 else answer(body, turn)

    events, analysis = run(scripted(once_bad))
    assert sorted(event["verdict"] for event in events if event["type"] == "verdict")[:1] == ["found"]
    assert not [event for event in events if event["type"] == "note"]
    assert not analysis.whole


def test_closed_page_stops_the_work(scripted):
    async def leave():
        llm = scripted(answer)
        events = Analysis("someone", OFFER, "pl", llm, shelf_for).events()
        await anext(events)
        await events.aclose()
        asked = len(llm.script.asked)
        await asyncio.sleep(0.2)
        return len(llm.script.asked) - asked

    assert asyncio.run(leave()) == 0


def test_analysis_works_without_a_model():
    events, _ = run(None, offer="Wymagania:\n- zapytania SQL\n- Kafka\nOwocowe czwartki")
    rows = next(event for event in events if event["type"] == "offer")["requirements"]
    assert [row["text"] for row in rows] == ["Zapytania SQL", "Kafka"]
    assert events[-1]["type"] == "done"


@pytest.mark.parametrize(
    ("login", "offer", "code"),
    [
        ("nobody", OFFER, "unknown_account"),
        ("empty", OFFER, "no_code"),
        ("someone", "Owocowe czwartki i karta sportowa", "no_requirements"),
    ],
)
def test_problems_have_their_names(login, offer, code):
    events, _ = run(None, login, offer)
    assert events[-1] == {"type": "problem", "code": code}


def test_mark_ignores_spaces_and_case_of_the_login():
    assert mark_of("Someone", "SQL  and\nPython", "pl") == mark_of("someone", "SQL and Python", "pl")
    assert mark_of("someone", OFFER, "pl") != mark_of("someone", OFFER, "en")
