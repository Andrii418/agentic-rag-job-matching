import asyncio

import pytest
from conftest import Topics, last_answer, says

from requisight.agent import DECISIONS, LOOKS, MOST_CALLS, Agent, by_turns, from_search, settled
from requisight.code import Source
from requisight.offer import Requirement
from requisight.search import Shelf

RETRY = Requirement(0, "Ponawianie nieudanych zapytań", "retrying failed requests", "must", "code")
JOINS = Requirement(1, "Złożone zapytania SQL ze złączeniami", "SQL queries with joins", "must", "code")
LINE = {"file": "shop/shop/client.py", "line": 7, "code": "return httpx.get(address)"}
JOIN = {"file": "shop/shop/queries.py", "line": 4, "code": "JOIN users u ON u.id = o.user_id"}


@pytest.fixture
def judge(shelf, scripted):
    def run(answer, wanted=RETRY, shelf=shelf):
        steps = []

        async def tell(number, action, text, found):
            steps.append((number, action, text))

        llm = scripted(answer)
        agent = Agent(llm, shelf, "pl", tell, wanted, shelf.search(wanted.text, wanted.search))
        return asyncio.run(agent.judge()), steps, llm.script.asked

    return run


def decides(verdict, *proofs, reason="Kod to robi."):
    return says(("decide", {"verdict": verdict, "reason": reason, "proofs": list(proofs)}))


def test_agent_looks_further_and_decides(judge):
    turns = {
        1: says(("search_code", {"query": "waiting before the next attempt"})),
        2: says(("find_text", {"text": "attempt"}), ("open_file", {"file": "shop/shop/client.py", "line": 5})),
        3: decides("found", LINE, reason="Kod ponawia  zapytania."),
    }
    judgement, steps, asked = judge(lambda body, turn: turns[turn])
    assert (judgement.verdict, judgement.reason) == ("found", "Kod ponawia zapytania.")
    assert judgement.proofs[0].line == 6
    assert [action for _, action, _ in steps] == ["search", "find", "open"]
    assert [message["role"] for message in asked[2]["messages"]] == [
        "system",
        "user",
        "assistant",
        "user",
        "assistant",
        "user",
    ]
    assert "Answer of find_text:\nLines with this text: 2" in last_answer(asked[2])
    assert "7|             return httpx.get(address)" in last_answer(asked[2])


def test_agent_sees_fragments_and_looked_up_names(judge):
    _, _, asked = judge(lambda body, turn: decides("missing"), JOINS)
    question = asked[0]["messages"][1]["content"]
    assert "SQL: there are traces" in question
    assert "4|     JOIN users u ON u.id = o.user_id" in question


def test_invented_proof_goes_back_to_the_agent(judge):
    invented = LINE | {"code": "requests.get(address, retries=5)"}
    judgement, _, asked = judge(
        lambda body, turn: decides("found" if turn == 1 else "partly", [invented, LINE][turn - 1])
    )
    assert judgement.verdict == "partly"
    assert "Not accepted" in last_answer(asked[1])


def test_verdict_without_a_confirmed_line_is_never_accepted(judge):
    judgement, _, asked = judge(lambda body, turn: decides("found"), JOINS)
    assert len(asked) == LOOKS + DECISIONS
    assert judgement.verdict == "possible"
    assert not judgement.reason


def test_last_turns_leave_only_the_decision(judge):
    _, _, asked = judge(lambda body, turn: says(("search_code", {"query": f"attempt {turn}"})))
    assert [len(body["tools"]) for body in asked] == [4] * LOOKS + [1] * DECISIONS


def test_same_question_is_not_answered_twice(judge):
    _, steps, asked = judge(lambda body, turn: says(("find_text", {"text": "attempt"})))
    assert len(steps) == 1
    assert "You have asked for this already" in last_answer(asked[2])


def test_point_that_no_code_can_show(judge):
    judgement, _, _ = judge(lambda body, turn: decides("unseen", reason="Stażu pracy kod nie pokaże."))
    assert (judgement.verdict, judgement.proofs) == ("unseen", [])


def test_nothing_is_found_as_long_as_a_named_technology_is_absent(judge):
    wanted = Requirement(0, "Złożone zapytania SQL i procesy w Azure", "SQL queries on Azure", "must", "code")
    judgement, _, _ = judge(lambda body, turn: decides("found", JOIN), wanted)
    assert (judgement.verdict, judgement.absent) == ("partly", ["Azure"])


def test_one_of_the_named_technologies_is_enough_for_partly(judge):
    wanted = Requirement(0, "Złożone zapytania SQL i procesy w Azure", "SQL queries on Azure", "must", "code")
    judgement, _, _ = judge(lambda body, turn: decides("missing", reason="Nie ma Azure."), wanted)
    assert (judgement.verdict, judgement.reason) == ("partly", "Nie ma Azure.")
    assert judgement.proofs[0].source.path == "shop/queries.py"


def test_agent_knows_that_the_point_gives_alternatives(judge):
    wanted = Requirement(0, "Ponawianie zapytań lub kolejka zadań", "retry or queue", "must", "code")
    for point, hint in ((wanted, True), (RETRY, False)):
        _, _, asked = judge(lambda body, turn: decides("missing"), point)
        assert ("gives alternatives" in last_answer(asked[0])) == hint


@pytest.mark.parametrize(
    "proof",
    [
        {"file": "shop/requirements.txt", "line": 2, "code": "psycopg"},
    ],
)
def test_package_list_alone_is_not_enough(judge, proof):
    judgement, _, asked = judge(lambda body, turn: decides("found", proof))
    assert (judgement.verdict, len(asked)) == ("partly", 2)
    assert "Give a line that uses it" in last_answer(asked[1])
    judgement = judge(lambda body, turn: decides("found", proof, LINE))[0]
    assert (judgement.verdict, [found.line for found in judgement.proofs]) == ("found", [6])


def test_mistakes_in_calls_are_explained(judge):
    turns = {
        1: says(("fly", {}), ("open_file", {"line": 3})),
        2: says(("open_file", {"file": "shop/lost.py"}), ("find_text", {"text": "nowhere to be seen"})),
        3: decides("missing"),
    }
    judgement, _, asked = judge(lambda body, turn: turns[turn])
    assert "There is no tool fly." in last_answer(asked[1])
    assert "Wrong arguments. file" in last_answer(asked[1])
    assert "There is no file shop/lost.py." in last_answer(asked[2])
    assert "No file contains this text." in last_answer(asked[2])
    assert judgement.verdict == "missing"


def test_exact_names_go_before_general_ones():
    files = {
        "site/index.html": "<html><body><form><button>Send</button></form></body></html>\n",
        "api.py": "from fastapi import FastAPI\n\napp = FastAPI()\n\n\n@app.get('/')\ndef home():\n    return {}\n",
    }
    shelf = Shelf.build("someone", [Source("site", path, text) for path, text in files.items()], Topics())
    proofs = by_turns(shelf.search("Rozwój aplikacji webowych w FastAPI"))
    assert [proof.source.path for proof in proofs][:2] == ["api.py", "site/index.html"]


@pytest.mark.parametrize(
    ("text", "alone", "verdict"),
    [
        ("Kafka i Kubernetes", True, "missing"),
        ("Dobra znajomość SQL", True, "found"),
        ("SQL i Kubernetes", True, "partly"),
        ("Złożone zapytania SQL ze złączeniami", False, "found"),
        ("Trying again when a call fails", False, "possible"),
        ("Komercyjne doświadczenie w SQL", False, "found"),
    ],
)
def test_plain_lists_of_names_need_no_agent(shelf, text, alone, verdict):
    answer = shelf.search(text)
    assert (settled(answer), answer.verdict) == (alone, verdict)


def test_search_alone_says_what_is_there_and_what_is_not(shelf):
    judgement = from_search(shelf.search("SQL i Kubernetes"), "pl")
    assert (judgement.seen, judgement.absent) == (["SQL"], ["Kubernetes"])


def test_only_a_few_calls_at_once(judge):
    many = says(*(("find_text", {"text": f"word {number}"}) for number in range(9)))
    _, steps, asked = judge(lambda body, turn: many if turn == 1 else decides("missing"))
    assert len(steps) == MOST_CALLS
    assert last_answer(asked[1]).count("This one was left out") == 9 - MOST_CALLS


def test_nothing_is_missing_before_a_look(judge):
    turns = {
        1: decides("missing"),
        2: says(("search_code", {"query": "waiting and trying again"})),
        3: decides("missing"),
    }
    judgement, steps, asked = judge(lambda body, turn: turns[turn])
    assert (judgement.verdict, len(steps)) == ("missing", 1)
    assert "Look for it once" in last_answer(asked[1])


def test_name_looked_up_by_the_program_needs_no_second_look(judge):
    wanted = Requirement(0, "Bezpieczne procesy w Kubernetes", "Kubernetes deployments", "must", "code")
    judgement, _, asked = judge(lambda body, turn: decides("missing", reason="Nie ma takich plików."), wanted)
    assert (judgement.verdict, len(asked)) == ("missing", 1)


def test_import_becomes_the_line_that_uses_it(judge):
    judgement, _, _ = judge(
        lambda body, turn: decides("found", {"file": "client.py", "line": 1, "code": "import httpx"})
    )
    assert (judgement.verdict, [proof.line for proof in judgement.proofs]) == ("found", [6])


def test_names_given_as_examples_may_be_replaced(judge):
    for text, verdict in (("Ponawianie w Azure lub podobnym narzędziu", "found"), ("Ponawianie w Azure", "partly")):
        wanted = Requirement(0, text, "retrying failed requests", "must", "code")
        judgement, _, asked = judge(lambda body, turn: decides("found", LINE), wanted)
        assert judgement.verdict == verdict
        assert ("only examples" in last_answer(asked[0])) == (verdict == "found")
