from requisight.offer import Requirement
from requisight.paper import laid_out

OFFER = """Junior Python Developer

Czym będziesz się zajmować:
- tworzeniem API w Pythonie i FastAPI,
• pisaniem testów • przeglądem kodu
Szukamy osoby, która zna Dockera i Kubernetes, lubi porządek w kodzie oraz potrafi spokojnie wytłumaczyć swoje decyzje \
reszcie zespołu na spotkaniu.
Mile widziane: Kafka albo RabbitMQ (choć trochę)
Oferujemy kartę sportową."""


def wanted(number, quote, text=""):
    return Requirement(number, text or quote, quote, "must", "code", quote)


def marks(lines):
    return {number: text for line in lines for text, number in line["parts"] if number is not None}


def test_offer_keeps_every_word_except_the_title():
    lines = laid_out(OFFER, "Junior Python Developer", [])
    assert [line["kind"] for line in lines] == ["head", "item", "item", "item", "text", "head", "text"]
    assert [line["parts"] for line in lines][:2] == [
        [["Czym będziesz się zajmować:", None]],
        [["tworzeniem API w Pythonie i FastAPI,", None]],
    ]
    assert lines[-1]["parts"] == [["Oferujemy kartę sportową.", None]]


def test_quotes_are_marked_where_they_stand():
    points = [
        wanted(0, "API w Pythonie"),
        wanted(1, "przeglądem kodu"),
        wanted(2, "zna Dockera i Kubernetes", "Docker"),
        wanted(3, "zna Dockera i Kubernetes", "Kubernetes"),
        wanted(4, "Kafka albo RabbitMQ"),
        wanted(5, "pięć lat w Kubernetes na produkcji"),
    ]
    assert marks(laid_out(OFFER, "Junior Python Developer", points)) == {
        0: "tworzeniem API w Pythonie i FastAPI",
        1: "przeglądem kodu",
        2: "Dockera",
        3: "Kubernetes",
        4: "Kafka albo RabbitMQ (choć trochę)",
    }


def test_marks_never_change_the_text():
    points = [wanted(0, "zna Dockera"), wanted(1, "lubi porządek w kodzie"), wanted(2, "Kafka")]
    plain, marked = (laid_out(OFFER, "", rows) for rows in ([], points))
    assert ["".join(text for text, _ in line["parts"]) for line in marked] == [
        "".join(text for text, _ in line["parts"]) for line in plain
    ]
    assert len(marks(marked)) == 3


def test_empty_offer_has_no_lines():
    assert laid_out("", "", []) == []
    assert laid_out("Title only", "Title only", [wanted(0, "Python")]) == []
