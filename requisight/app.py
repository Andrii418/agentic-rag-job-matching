import asyncio
import time
from collections import OrderedDict

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from requisight.github import GitHubError, LimitReached, UnknownAccount, login_from, read_account
from requisight.paths import PACKAGE
from requisight.reader import reader
from requisight.search import Answer, Shelf

PAGE = PACKAGE / "page"
KEPT_ACCOUNTS = 8
KEPT_SECONDS = 3600
THRESHOLD = 0.7

app = FastAPI(title="Requisight", docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")
shelves: OrderedDict[str, tuple[float, Shelf]] = OrderedDict()
reading: dict[str, asyncio.Lock] = {}


class Question(BaseModel):
    login: str = Field(min_length=1, max_length=80)
    requirements: list[str] = Field(min_length=1, max_length=30)


class ProofView(BaseModel):
    repo: str
    path: str
    line: int
    start: int
    code: list[str]
    url: str


class FindingView(BaseModel):
    skill: str | None
    state: str
    proofs: list[ProofView]


class AnswerView(BaseModel):
    requirement: str
    verdict: str
    findings: list[FindingView]


class Report(BaseModel):
    login: str
    repositories: int
    files: int
    answers: list[AnswerView]


def view(answer: Answer) -> AnswerView:
    return AnswerView(
        requirement=answer.requirement,
        verdict=answer.verdict,
        findings=[
            FindingView(
                skill=finding.skill.name if finding.skill else None,
                state=finding.state,
                proofs=[
                    ProofView(
                        repo=proof.source.repo,
                        path=proof.source.path,
                        line=proof.line + 1,
                        start=proof.start + 1,
                        code=proof.code,
                        url=proof.url,
                    )
                    for proof in finding.proofs
                ],
            )
            for finding in answer.findings
        ],
    )


async def shelf_for(login: str) -> Shelf:
    key = login.lower()
    async with reading.setdefault(key, asyncio.Lock()):
        kept = shelves.get(key)
        if kept and time.monotonic() - kept[0] < KEPT_SECONDS:
            shelves.move_to_end(key)
            return kept[1]
        sources = await read_account(login)
        shelf = await asyncio.to_thread(Shelf, login, sources, reader(), THRESHOLD)
        shelves[key] = (time.monotonic(), shelf)
        while len(shelves) > KEPT_ACCOUNTS:
            shelves.popitem(last=False)
        asyncio.get_running_loop().call_later(KEPT_SECONDS, forget, key, shelf)
        return shelf


def forget(key: str, shelf: Shelf) -> None:
    if key in shelves and shelves[key][1] is shelf:
        del shelves[key]


@app.post("/api/search")
async def search(question: Question) -> Report:
    requirements = [line.strip()[:240] for line in question.requirements if line.strip()]
    if not requirements:
        raise HTTPException(422, "no_requirements")
    try:
        shelf = await shelf_for(login_from(question.login))
    except UnknownAccount as error:
        raise HTTPException(404, "unknown_account") from error
    except LimitReached as error:
        raise HTTPException(429, "github_limit") from error
    except GitHubError as error:
        raise HTTPException(502, "github_error") from error
    answers = await asyncio.to_thread(lambda: [view(shelf.search(line)) for line in requirements])
    repositories = len({source.repo for source in shelf.sources})
    return Report(login=shelf.login, repositories=repositories, files=len(shelf.sources), answers=answers)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(PAGE / "index.html")


app.mount("/", StaticFiles(directory=PAGE), name="page")
