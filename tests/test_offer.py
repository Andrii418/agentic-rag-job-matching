import asyncio

import pytest
from conftest import says

from requisight.offer import MOST, language_of, read_offer, without_model

OFFER = """Junior Python Developer
Wymagania:
- dobra znajomość Pythona oraz FastAPI
- praktyka w pisaniu zapytań SQL
- angielski na poziomie B2
- praca z systemem Git
Mile widziane: Docker
Oferujemy kartę sportową i owocowe czwartki."""


def point(quote, text, kind="must", code=True, search="python code"):
    return {"quote": quote, "text": text, "search": search, "kind": kind, "code": code}


def read(scripted, *points):
    llm = scripted(lambda body, turn: says(("save_offer", {"title": "Junior Python Developer", "points": points})))
    return asyncio.run(read_offer(llm, OFFER))


def test_points_of_the_offer_become_requirements(scripted):
    offer = read(
        scripted,
        point("dobra znajomość Pythona oraz FastAPI", "znajomość FastAPI."),
        point("angielski na poziomie B2", "Angielski B2", code=False),
        point("praca z systemem Git", "Git"),
        point("Mile widziane: Docker", "Docker", kind="nice"),
    )
    assert (offer.title, offer.language) == ("Junior Python Developer", "pl")
    assert [wanted.text for wanted in offer.requirements] == ["Znajomość FastAPI", "Angielski B2", "Git", "Docker"]
    assert [wanted.visible for wanted in offer.requirements] == ["code", "no", "account", "code"]
    assert offer.requirements[-1].kind == "nice"


def test_points_without_a_basis_in_the_offer_are_dropped(scripted):
    offer = read(
        scripted,
        point("five years of experience with Kubernetes", "Kubernetes"),
        point("praktyka w pisaniu zapytań SQL", "Zapytania SQL"),
        point("praktyka w pisaniu zapytań SQL", "zapytania SQL"),
    )
    assert [wanted.text for wanted in offer.requirements] == ["Zapytania SQL"]


def test_long_offers_are_cut_to_the_most_important_points(scripted):
    offer = read(scripted, *(point("praktyka w pisaniu zapytań SQL", f"Point {number}") for number in range(40)))
    assert len(offer.requirements) == MOST


def test_offer_can_be_read_without_a_model():
    offer = without_model(OFFER)
    texts = [wanted.text for wanted in offer.requirements]
    assert offer.title == "Junior Python Developer"
    assert "Junior Python Developer" not in texts
    assert "Dobra znajomość Pythona oraz FastAPI" in texts
    assert "Praktyka w pisaniu zapytań SQL" in texts
    assert not any("czwartki" in text for text in texts)
    assert {wanted.text: wanted.kind for wanted in offer.requirements}["Mile widziane: Docker"] == "nice"


def test_headings_say_what_kind_of_point_it_is():
    offer = without_model("""Your responsibilities:
- building REST APIs
Requirements
- SQL
- Python would be a must
Nice to have:
- Kafka
- Kubernetes""")
    assert [wanted.kind for wanted in offer.requirements] == ["duty", "must", "must", "nice", "nice"]


@pytest.mark.parametrize(("text", "language"), [(OFFER, "pl"), ("Good knowledge of Python and SQL is a must", "en")])
def test_language_of_the_offer(text, language):
    assert language_of(text) == language
