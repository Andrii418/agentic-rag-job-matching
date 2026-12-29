import pytest

from requisight.translate import is_polish, to_english


@pytest.mark.parametrize(
    ("polish", "english"),
    [
        ("Ponawianie zapytań, gdy serwis zawodzi", "retrying request query when service fails"),
        ("Umiejętność szyfrowania plików w przeglądarce", "encryption file in browser"),
        ("Wczytywanie modeli 3D w C++", "loading models 3D in C++"),
    ],
)
def test_words_known_to_programmers_are_translated(polish, english):
    assert to_english(polish) == english


@pytest.mark.parametrize(
    ("text", "polish"),
    [
        ("Praca z API i bazami danych", True),
        ("We do what we like: Python, SQL and the cloud. You can do it from Łódź", False),
        ("Kafka", False),
        ("", False),
    ],
)
def test_polish_is_told_from_english(text, polish):
    assert is_polish(text) is polish


@pytest.mark.parametrize("text", ["Retrying requests when a service fails", "Kafka", ""])
def test_english_is_left_alone(text):
    assert to_english(text) == text


def test_sentence_without_known_words_stays_as_it_was():
    assert to_english("Chęć nauki się gry") != ""
    assert to_english("Uśmiech i życzliwość") == "Uśmiech i życzliwość"
