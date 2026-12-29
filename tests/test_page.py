import json
import re

import pytest

from requisight.analysis import PROBLEMS
from requisight.paths import PACKAGE

PAGE = PACKAGE / "page"
TEXTS = json.loads((PAGE / "texts.json").read_text(encoding="utf-8"))
SCRIPTS = {file.name: file.read_text(encoding="utf-8") for file in PAGE.glob("*.js")}
INDEX = (PAGE / "index.html").read_text(encoding="utf-8")
VERDICTS = ("found", "partly", "possible", "missing", "account", "unseen")


def codes():
    server = "".join((PACKAGE / name).read_text(encoding="utf-8") for name in ("app.py", "analysis.py"))
    told = re.findall(r'"code": "(\w+)"|code="(\w+)"|return None, "(\w+)"', server)
    return (
        {code for group in told for code in group if code} | set(PROBLEMS.values()) | {"ai_limit", "ai_key", "ai_error"}
    )


def events(language):
    return json.loads((PAGE / f"example-{language}.json").read_text(encoding="utf-8"))


def one(rows, kind):
    return next(row for row in rows if row["type"] == kind)


def test_both_languages_say_the_same_things():
    polish, english = TEXTS["pl"], TEXTS["en"]
    assert polish.keys() == english.keys()
    holes = {
        key: (set(re.findall(r"\{\w+\}", polish[key])), set(re.findall(r"\{\w+\}", english[key]))) for key in polish
    }
    assert [key for key, (one, other) in holes.items() if one != other] == []


def test_every_code_of_the_server_has_words():
    wanted = codes() | {f"short_{verdict}" for verdict in VERDICTS} | set(VERDICTS)
    wanted |= {f"step_{action}" for action in ("search", "find", "open")}
    assert {"unknown_account", "your_limit", "too_many", "failed"} <= wanted
    assert wanted - TEXTS["pl"].keys() == set()


def test_page_uses_only_known_words():
    used = set(re.findall(r'data-text="(\w+)"', INDEX))
    used |= {key for script in SCRIPTS.values() for key in re.findall(r'\bt\("(\w+)"', script)}
    used |= {key for script in SCRIPTS.values() for key in re.findall(r'\bfail\("(\w+)"', script)}
    assert len(used) > 40
    assert used - TEXTS["pl"].keys() == set()


def test_page_needs_nothing_from_other_servers():
    style = (PAGE / "style.css").read_text(encoding="utf-8")
    assert not re.findall(r"url\(|@import", style)
    assert not re.findall(r'(?:src|href)="https?://(?!github\.com|andrii418\.github\.io)', INDEX)
    parts = {name for script in SCRIPTS.values() for name in re.findall(r'from "\./([\w.]+)"', script)}
    assert parts <= SCRIPTS.keys()


@pytest.mark.parametrize("language", ["pl", "en"])
def test_example_is_whole(language):
    rows = events(language)
    points = {row["id"] for row in one(rows, "offer")["requirements"]}
    verdicts = {row["id"]: row for row in rows if row["type"] == "verdict"}
    marked = {number for line in one(rows, "offer")["lines"] for _, number in line["parts"] if number is not None}
    assert points == verdicts.keys() == marked
    assert rows[-1] == {"type": "done", "whole": True}
    for row in verdicts.values():
        assert row["verdict"] in VERDICTS
        for proof in row["proofs"]:
            assert re.search(r"/blob/[\da-f]{40}/.+#L\d+$", proof["url"])
            assert proof["start"] <= proof["line"] < proof["start"] + len(proof["code"])


@pytest.mark.parametrize("language", ["pl", "en"])
def test_summary_of_the_example_leads_to_proofs(language):
    rows = events(language)
    verdicts = {row["id"]: row for row in rows if row["type"] == "verdict"}
    advice = one(rows, "advice")
    assert advice["add"]
    assert advice["letter"]
    assert advice["questions"]
    for place in advice["proofs"]:
        assert place["proof"] < len(verdicts[place["point"]]["proofs"])
    numbers = [number for row in advice["letter"] for number in row["proofs"]] + [
        row["proof"] for row in advice["questions"]
    ]
    assert all(1 <= number <= len(advice["proofs"]) for number in numbers)
    polish = any(letter in "".join(row["text"] for row in advice["letter"]) for letter in "ąćęłńóśźż")
    assert polish is (language == "pl")
