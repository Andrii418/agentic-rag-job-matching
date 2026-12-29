import asyncio
import base64
import hashlib
import logging
from collections.abc import AsyncIterator, Awaitable, Callable

from requisight.advice import advise
from requisight.agent import Agent, Judgement, from_search, settled
from requisight.github import GitHubError, LimitReached, UnknownAccount
from requisight.llm import KeyRefused, LimitUsedUp, Llm, ModelError
from requisight.offer import Offer, Requirement, read_offer, without_model
from requisight.paper import laid_out
from requisight.search import Answer, Shelf

AGENTS = 8
MOST_FAILURES = 3
log = logging.getLogger("requisight")


class NothingToCheck(Exception):
    pass


class NoCode(Exception):
    pass


PROBLEMS = {
    UnknownAccount: "unknown_account",
    LimitReached: "github_limit",
    GitHubError: "github_error",
    NothingToCheck: "no_requirements",
    NoCode: "no_code",
}


def mark_of(login: str, text: str, language: str) -> str:
    words = f"{login.lower()}\n{language}\n{' '.join(text.split())}"
    return base64.urlsafe_b64encode(hashlib.blake2b(words.encode(), digest_size=9).digest()).decode()


async def together[Result](*work: Awaitable[Result]) -> list[Result]:
    async def run(one: Awaitable[Result]) -> Result:
        return await one

    try:
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(run(one)) for one in work]
    except ExceptionGroup as failed:
        raise failed.exceptions[0] from None
    return [task.result() for task in tasks]


class Analysis:
    def __init__(
        self,
        login: str,
        text: str,
        language: str,
        llm: Llm | None,
        shelf_for: Callable[[str], Awaitable[Shelf]],
    ) -> None:
        self.login = login
        self.text = text
        self.language = language
        self.llm = llm
        self.shelf_for = shelf_for
        self.whole = llm is not None
        self.failures = 0
        self.queue: asyncio.Queue[dict | None] = asyncio.Queue()

    async def events(self) -> AsyncIterator[dict]:
        task = asyncio.create_task(self.work())
        try:
            while event := await self.queue.get():
                yield event
        finally:
            task.cancel()

    async def tell(self, kind: str, **values: object) -> None:
        await self.queue.put({"type": kind, **values})

    async def work(self) -> None:
        try:
            await self.answer()
        except tuple(PROBLEMS) as error:
            await self.tell("problem", code=next(code for kind, code in PROBLEMS.items() if isinstance(error, kind)))
        except Exception:
            log.exception("The analysis failed")
            await self.tell("problem", code="failed")
        finally:
            self.queue.put_nowait(None)

    async def answer(self) -> None:
        offer, shelf = await together(self.offer(), self.shelf())
        gate = asyncio.Semaphore(AGENTS)
        judged = await together(*(self.check(shelf, wanted, gate) for wanted in offer.requirements))
        await self.advise(shelf, offer, judged)
        await self.tell("done", whole=self.whole)

    async def offer(self) -> Offer:
        offer = None
        if self.llm:
            try:
                offer = await read_offer(self.llm, self.text)
            except ModelError as error:
                self.failures = MOST_FAILURES
                await self.note_failure(error)
        offer = offer or without_model(self.text)
        if not offer.requirements:
            raise NothingToCheck
        rows = [{"id": wanted.id, "text": wanted.text, "kind": wanted.kind} for wanted in offer.requirements]
        lines = laid_out(self.text, offer.title, offer.requirements)
        await self.tell("offer", title=offer.title, lines=lines, requirements=rows)
        return offer

    async def shelf(self) -> Shelf:
        shelf = await self.shelf_for(self.login)
        if not shelf.fragments:
            raise NoCode
        await asyncio.to_thread(shelf.prepare)
        repositories = len({source.repo for source in shelf.sources})
        await self.tell("account", login=shelf.login, repositories=repositories, files=len(shelf.sources))
        return shelf

    async def check(self, shelf: Shelf, wanted: Requirement, gate: asyncio.Semaphore) -> tuple[Requirement, Judgement]:
        async with gate:
            judgement = await self.judge(shelf, wanted)
            proofs = await asyncio.to_thread(lambda: [proof.shown() for proof in judgement.proofs])
        await self.tell(
            "verdict",
            id=wanted.id,
            verdict=judgement.verdict,
            reason=judgement.reason,
            seen=judgement.seen,
            absent=judgement.absent,
            proofs=proofs,
        )
        return wanted, judgement

    async def judge(self, shelf: Shelf, wanted: Requirement) -> Judgement:
        if wanted.visible != "code":
            return Judgement("account" if wanted.visible == "account" else "unseen")
        answer: Answer = await asyncio.to_thread(shelf.search, wanted.text, wanted.search)
        if self.llm and not settled(answer):
            try:
                return await Agent(self.llm, shelf, self.language, self.step, wanted, answer).judge()
            except ModelError as error:
                await self.note_failure(error)
        return from_search(answer, self.language)

    async def step(self, number: int, action: str, text: str, found: int | None) -> None:
        await self.tell("step", id=number, action=action, text=text[:120], found=found)

    async def note_failure(self, error: ModelError) -> None:
        log.warning("The language model did not answer: %s", error)
        self.whole = False
        self.failures += 1
        final = {LimitUsedUp: "ai_limit", KeyRefused: "ai_key"}.get(type(error))
        if self.llm and (final or self.failures >= MOST_FAILURES):
            self.llm = None
            await self.tell("note", code=final or "ai_error")

    async def advise(self, shelf: Shelf, offer: Offer, judged: list[tuple[Requirement, Judgement]]) -> None:
        if not self.llm:
            return
        try:
            advice, proofs = await advise(self.llm, shelf, offer, judged, self.language)
        except ModelError as error:
            self.failures = MOST_FAILURES
            await self.note_failure(error)
            return
        places = [{"point": point, "proof": proof} for point, proof in proofs]
        await self.tell("advice", **advice.model_dump(), proofs=places)
