import os
from dataclasses import replace

import numpy as np
import psycopg
import pytest
from conftest import FILES, Topics

from requisight.code import Source
from requisight.search import Shelf
from requisight.store import Database, Memory

ADDRESS = os.environ.get("TEST_DATABASE_URL")


class Wide(Topics):
    @staticmethod
    def encode(texts):
        return np.pad(Topics.encode(texts), ((0, 0), (0, 380)))


@pytest.fixture(params=["memory", "database"])
def store(request):
    if request.param == "memory":
        kept = Memory()
    elif ADDRESS:
        kept = Database(ADDRESS, Wide())
        with kept.pool.connection() as link:
            link.execute("truncate accounts, spending, visits cascade")
    else:
        pytest.skip("TEST_DATABASE_URL is not set")
    yield kept
    kept.close()


@pytest.fixture
def shelf():
    sources = [Source("shop", path, text) for path, text in FILES.items()]
    sources.append(Source("shop", "zero.sql", "select 'a\0b' as odd;\n"))
    return Shelf.build("Someone", sources, Wide(), 0.6, {"shop": "Ceny „zabawek”"})


def age(store, shelf):
    if isinstance(store, Memory):
        store.shelves["someone"] = (-1e9, shelf)
    else:
        with store.pool.connection() as link:
            link.execute("update accounts set read_at = now() - interval '12 hours'")


def test_kept_shelf_gives_the_same_answers(store, shelf):
    store.keep_shelf(shelf)
    kept = store.shelf("someone")
    assert (kept.login, kept.about) == ("Someone", {"shop": "Ceny „zabawek”"})
    assert [source.text for source in kept.sources] == [source.text for source in shelf.sources]
    asked = shelf.model.ask("select and join")
    assert np.allclose(kept.vectors.near(asked), shelf.vectors.near(asked), atol=1e-3)
    for requirement in ("Zapytania SQL", "Kafka", "Trying again when a call fails"):
        before, after = shelf.search(requirement), kept.search(requirement)
        assert before.verdict == after.verdict
        places = [[(proof.source.name, proof.line) for proof in finding.proofs] for finding in before.findings]
        assert places == [[(proof.source.name, proof.line) for proof in finding.proofs] for finding in after.findings]


def test_code_and_reports_are_forgotten_together(store, shelf):
    events = [{"type": "done", "whole": True}]
    store.keep_shelf(shelf)
    store.keep_report("mark", "Someone", events)
    assert store.report("mark") == events
    age(store, shelf)
    assert store.shelf("someone") is None
    assert store.report("mark") is None
    store.clean()
    if isinstance(store, Database):
        with store.pool.connection() as link:
            left = [link.execute(f"select count(*) from {name}").fetchone()[0] for name in ("files", "fragments")]
        assert left == [0, 0]


def test_newer_code_replaces_the_older(store, shelf):
    store.keep_shelf(shelf)
    store.keep_shelf(Shelf.build("someone", [Source("shop", "new.py", "print(1)\n")], Wide(), 0.6))
    assert [source.path for source in store.shelf("SOMEONE").sources] == ["new.py"]


def test_report_of_an_unknown_account_is_not_kept(store):
    store.keep_report("mark", "stranger", [{"type": "done"}])
    assert store.report("mark") is None


def test_spending_of_the_day_adds_up(store):
    assert store.spent() == 0
    store.spend(120.5)
    store.spend(30)
    assert store.spent() == pytest.approx(150.5)


def test_visits_are_counted_for_everybody_apart(store):
    assert [store.visit("one"), store.visit("two"), store.visit("one")] == [1, 1, 2]


def test_visits_are_forgotten_on_the_next_day(store, monkeypatch):
    monkeypatch.setattr("requisight.store.today", lambda: "2026-05-01")
    assert [store.visit("one"), store.visit("one")] == [1, 2]
    monkeypatch.setattr("requisight.store.today", lambda: "2026-05-02")
    assert store.visit("one") == 1
    store.clean()
    if isinstance(store, Database):
        with store.pool.connection() as link:
            assert link.execute("select count(*) from visits").fetchone()[0] == 1
    else:
        assert store.visits == {("2026-05-02", "one"): 1}


def test_database_keeps_a_limited_number_of_accounts(store, shelf, monkeypatch):
    if isinstance(store, Memory):
        pytest.skip("Memory has its own limit")
    monkeypatch.setattr("requisight.store.MOST_ACCOUNTS", 2)
    for login in ("one", "two", "three"):
        store.keep_shelf(replace(shelf, login=login))
    assert [store.shelf(login) is None for login in ("one", "two", "three")] == [True, False, False]


def test_memory_keeps_a_few_accounts(shelf):
    memory = Memory(accounts=2)
    for login in ("one", "two", "three"):
        memory.keep_shelf(Shelf(login, [], [], {}, shelf.vectors, shelf.model))
    assert [memory.shelf(login) is None for login in ("one", "two", "three")] == [True, False, False]


def test_schema_can_be_applied_again():
    if not ADDRESS:
        pytest.skip("TEST_DATABASE_URL is not set")
    for _ in range(2):
        Database(ADDRESS, Wide()).close()
    with psycopg.connect(ADDRESS) as link:
        assert link.execute("select count(*) from pg_extension where extname = 'vector'").fetchone()[0] == 1
