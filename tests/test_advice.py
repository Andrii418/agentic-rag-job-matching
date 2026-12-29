import pytest
from conftest import FILES, Topics

from requisight.advice import Addition, Advice, Question, Statement, clean, described, statements
from requisight.code import Source
from requisight.search import Shelf

REPOS = ["shop", "toy-map", "backend"]
ORIGINS = ["shop", "toy-map"]


def test_repositories_are_described_with_words_of_the_owner():
    sources = [Source(repo, path, text) for repo in ("shop", "bare") for path, text in FILES.items()]
    about = described(Shelf.build("someone", sources, Topics(), about={"shop": "Prices of toys", "bare": ""}))
    assert about["shop"].startswith("Prices of toys; ")
    assert about["shop"].endswith(about["bare"])


def test_advice_keeps_only_what_can_be_checked():
    advice = Advice(
        add=[
            Addition(point=1, repository="SHOP", what="Dodaj kolejkę, opis na https://example.com/x"),
            Addition(point=0, repository="shop", what="To już jest."),
            Addition(point=1, repository="other", what="Nie ma takiego projektu."),
        ],
        letter="Piszę zapytania [1]. Konfiguruję Kafkę [1, 7].",
        questions=[Question(proof=1, question="Dlaczego tak?"), Question(proof=9, question="Skąd to?")],
    )
    kept = clean(advice, {0: "found", 1: "missing"}, ["shop"], ["shop"])
    assert [(item.repository, item.what) for item in kept.add] == [("shop", "Dodaj kolejkę, opis na")]
    assert kept.letter == [Statement(text="Piszę zapytania.", proofs=[1])]
    assert [item.proof for item in kept.questions] == [1]


@pytest.mark.parametrize(
    ("letter", "told"),
    [
        (
            "W projekcie shop łączę tabele [1]. Używam np. PostgreSQL [1].",
            [("W projekcie shop łączę tabele.", [1]), ("Używam np. PostgreSQL.", [1])],
        ),
        (
            "In shop, I join tables. [1] In toy-map, I count distances. [2]",
            [("In shop, I join tables.", [1]), ("In toy-map, I count distances.", [2])],
        ),
        ("I join tables and count distances [1, 2].", [("I join tables and count distances.", [1, 2])]),
        ("The shop compares prices.", [("The shop compares prices.", [])]),
    ],
)
def test_letter_is_cut_into_sentences_with_proofs(letter, told):
    assert [(row.text, row.proofs) for row in statements(letter, REPOS, ORIGINS)] == told


@pytest.mark.parametrize(
    ("sentence", "told"),
    [
        ("For toy-map, I join tables [1].", ["For shop, I join tables."]),
        ("In Shop, I count distances [2].", ["In toy-map, I count distances."]),
        ("I write the backend in Python [1].", ["I write the backend in Python."]),
        ("In toy-map, which shows streets, I join tables [1].", []),
        ("In shop and in toy-map I join tables [1].", []),
        ("Konfiguruję Kafkę [7].", []),
    ],
)
def test_sentence_names_the_project_of_its_proof(sentence, told):
    assert [row.text for row in statements(sentence, REPOS, ORIGINS)] == told
