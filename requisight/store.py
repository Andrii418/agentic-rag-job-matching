import time
from collections import OrderedDict
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Protocol

import numpy as np
import psycopg
from pgvector import HalfVector
from pgvector.psycopg import register_vector
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from requisight.code import Fragment, Source
from requisight.paths import PACKAGE
from requisight.search import Model, Shelf

SCHEMA = PACKAGE / "schema.sql"
FRESH = "read_at > now() - interval '11 hours'"
MOST_ACCOUNTS = 20
OLDEST = "delete from accounts where login in (select login from accounts order by read_at desc offset %s)"


class Store(Protocol):
    def shelf(self, login: str) -> Shelf | None: ...

    def keep_shelf(self, shelf: Shelf) -> Shelf: ...

    def report(self, mark: str) -> list[dict] | None: ...

    def keep_report(self, mark: str, login: str, events: list[dict]) -> None: ...

    def spent(self) -> float: ...

    def spend(self, neurons: float) -> None: ...

    def visit(self, visitor: str) -> int: ...

    def clean(self) -> None: ...

    def close(self) -> None: ...


def today() -> str:
    return datetime.now(UTC).date().isoformat()


class Memory:
    def __init__(self, seconds: float = 3_600, accounts: int = 8) -> None:
        self.seconds = seconds
        self.accounts = accounts
        self.shelves: OrderedDict[str, tuple[float, Shelf]] = OrderedDict()
        self.reports: dict[str, tuple[str, list[dict]]] = {}
        self.spending: dict[str, float] = {}
        self.visits: dict[tuple[str, str], int] = {}

    def shelf(self, login: str) -> Shelf | None:
        self.clean()
        kept = self.shelves.get(login.lower())
        return kept[1] if kept else None

    def keep_shelf(self, shelf: Shelf) -> Shelf:
        self.shelves[shelf.login.lower()] = (time.monotonic(), shelf)
        while len(self.shelves) > self.accounts:
            self.forget(next(iter(self.shelves)))
        return shelf

    def forget(self, login: str) -> None:
        self.shelves.pop(login, None)
        self.reports = {mark: kept for mark, kept in list(self.reports.items()) if kept[0] != login}

    def report(self, mark: str) -> list[dict] | None:
        self.clean()
        kept = self.reports.get(mark)
        return kept[1] if kept else None

    def keep_report(self, mark: str, login: str, events: list[dict]) -> None:
        if login.lower() in self.shelves:
            self.reports[mark] = (login.lower(), events)

    def spent(self) -> float:
        return self.spending.get(today(), 0.0)

    def spend(self, neurons: float) -> None:
        self.spending = {today(): self.spent() + neurons}

    def visit(self, visitor: str) -> int:
        day = today()
        self.visits = {key: number for key, number in self.visits.items() if key[0] == day}
        self.visits[day, visitor] = self.visits.get((day, visitor), 0) + 1
        return self.visits[day, visitor]

    def clean(self) -> None:
        now = time.monotonic()
        for login, (kept, _) in list(self.shelves.items()):
            if now - kept >= self.seconds:
                self.forget(login)

    def close(self) -> None:
        self.shelves.clear()
        self.reports.clear()


@dataclass(frozen=True)
class Stored:
    pool: ConnectionPool
    login: str

    def near(self, asked: np.ndarray) -> np.ndarray:
        with self.pool.connection() as link:
            rows = link.execute(
                "select -(vector <#> %s) from fragments where login = %s order by number",
                (HalfVector(asked), self.login),
            ).fetchall()
        return np.array([row[0] for row in rows], dtype=np.float32)


class Database:
    def __init__(self, address: str, model: Model) -> None:
        self.model = model
        with psycopg.connect(address) as link:
            link.execute(SCHEMA.read_text(encoding="utf-8"))
        self.pool = ConnectionPool(
            address,
            min_size=0,
            max_size=6,
            configure=register_vector,
            check=ConnectionPool.check_connection,
            kwargs={"prepare_threshold": None},
            open=True,
        )

    def shelf(self, login: str) -> Shelf | None:
        login = login.lower()
        with self.pool.connection() as link:
            account = link.execute(
                f"select name, about from accounts where login = %s and {FRESH}", (login,)
            ).fetchone()
            if not account:
                return None
            files = link.execute(
                "select repo, path, body, version from files where login = %s order by number", (login,)
            ).fetchall()
            parts = link.execute(
                "select file, first, last, signs from fragments where login = %s order by number", (login,)
            ).fetchall()
        sources = [Source(*row) for row in files]
        fragments = [Fragment(sources[file], first, last) for file, first, last, _ in parts]
        signs: dict[str, list[tuple[int, int, int]]] = {}
        for number, (_, _, _, found) in enumerate(parts):
            for key, (line, rank) in found.items():
                signs.setdefault(key, []).append((number, line, rank))
        name, about = account
        return Shelf(name, sources, fragments, signs, Stored(self.pool, login), self.model, about=about)

    def keep_shelf(self, shelf: Shelf) -> Shelf:
        login = shelf.login.lower()
        numbers = {source.name: number for number, source in enumerate(shelf.sources)}
        found: list[dict] = [{} for _ in shelf.fragments]
        for key, signs in shelf.signs.items():
            for number, line, rank in signs:
                found[number][key] = (line, rank)
        with self.pool.connection() as link, link.cursor() as cursor:
            cursor.execute("select pg_advisory_xact_lock(hashtext(%s))", (login,))
            cursor.execute("delete from accounts where login = %s", (login,))
            cursor.execute(
                "insert into accounts (login, name, about) values (%s, %s, %s)",
                (login, shelf.login, Jsonb(shelf.about)),
            )
            with cursor.copy("copy files (login, number, repo, version, path, body) from stdin") as copy:
                for number, source in enumerate(shelf.sources):
                    copy.write_row((login, number, source.repo, source.version, source.path, source.text))
            columns = "login, number, file, first, last, signs, vector"
            with cursor.copy(f"copy fragments ({columns}) from stdin with (format binary)") as copy:
                copy.set_types(["text", "int4", "int4", "int4", "int4", "jsonb", "halfvec"])
                for number, (piece, vector) in enumerate(zip(shelf.fragments, shelf.vectors.table, strict=True)):
                    place = (login, number, numbers[piece.source.name], piece.start, piece.stop)
                    copy.write_row((*place, Jsonb(found[number]), HalfVector(vector)))
            cursor.execute(OLDEST, (MOST_ACCOUNTS,))
        return replace(shelf, vectors=Stored(self.pool, login))

    def report(self, mark: str) -> list[dict] | None:
        with self.pool.connection() as link:
            row = link.execute(
                f"select events from reports join accounts using (login) where mark = %s and {FRESH}", (mark,)
            ).fetchone()
        return row[0] if row else None

    def keep_report(self, mark: str, login: str, events: list[dict]) -> None:
        with self.pool.connection() as link:
            link.execute(
                "insert into reports (mark, login, events) select %s, login, %s from accounts where login = %s "
                "on conflict (mark) do update set events = excluded.events",
                (mark, Jsonb(events), login.lower()),
            )

    def spent(self) -> float:
        with self.pool.connection() as link:
            row = link.execute("select neurons from spending where day = %s", (today(),)).fetchone()
        return row[0] if row else 0.0

    def spend(self, neurons: float) -> None:
        with self.pool.connection() as link:
            link.execute(
                "insert into spending (day, neurons) values (%s, %s) "
                "on conflict (day) do update set neurons = spending.neurons + excluded.neurons",
                (today(), neurons),
            )

    def visit(self, visitor: str) -> int:
        with self.pool.connection() as link:
            row = link.execute(
                "insert into visits (day, visitor, number) values (%s, %s, 1) "
                "on conflict (day, visitor) do update set number = visits.number + 1 returning number",
                (today(), visitor),
            ).fetchone()
        return row[0]

    def clean(self) -> None:
        with self.pool.connection() as link:
            link.execute(f"delete from accounts where not {FRESH}")
            link.execute("delete from visits where day < %s", (today(),))
            link.execute("delete from spending where day < %s::date - 30", (today(),))

    def close(self) -> None:
        self.pool.close()


def open_store(address: str, model: Model) -> Store:
    return Database(address, model) if address else Memory()
