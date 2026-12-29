import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal
from weakref import WeakValueDictionary

from fastapi import FastAPI
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from requisight.analysis import Analysis, mark_of
from requisight.github import UnknownAccount, login_from, read_account
from requisight.llm import Llm, connection
from requisight.paths import PACKAGE
from requisight.reader import reader
from requisight.search import Shelf
from requisight.settings import Settings
from requisight.store import Store, open_store

PAGE = PACKAGE / "page"
HOUR = 3_600
log = logging.getLogger("requisight")

reading: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()


class Order(BaseModel):
    login: str = Field(min_length=1, max_length=80)
    offer: str = Field(min_length=3, max_length=20_000)
    language: Literal["pl", "en"] = "pl"


async def clean(store: Store) -> None:
    while True:
        try:
            await asyncio.to_thread(store.clean)
        except Exception:
            log.exception("Old code was not deleted, the next attempt is in an hour")
        await asyncio.sleep(HOUR)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = Settings.read()
    app.state.settings = settings
    app.state.store = await asyncio.to_thread(open_store, settings.database, reader())
    cleaning = asyncio.create_task(clean(app.state.store))
    async with connection(settings.account, settings.token) as app.state.http:
        yield
    cleaning.cancel()
    await asyncio.to_thread(app.state.store.close)


app = FastAPI(
    title="Requisight", docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json", lifespan=lifespan
)


async def shelf_for(login: str) -> Shelf:
    store: Store = app.state.store
    async with reading.setdefault(login.lower(), asyncio.Lock()):
        kept = await asyncio.to_thread(store.shelf, login)
        if kept:
            return kept
        account = await read_account(login, app.state.settings.github)
        shelf = await asyncio.to_thread(Shelf.build, login, account.sources, reader(), about=account.about)
        return await asyncio.to_thread(store.keep_shelf, shelf)


async def model_for_today() -> tuple[Llm | None, str]:
    settings: Settings = app.state.settings
    if not (settings.account and settings.token):
        return None, "no_key"
    if await asyncio.to_thread(app.state.store.spent) >= settings.neurons:
        return None, "ai_limit"
    return Llm(app.state.http, settings.model), ""


async def events_for(order: Order) -> AsyncIterator[dict]:
    store: Store = app.state.store
    try:
        login = login_from(order.login)
    except UnknownAccount:
        yield {"type": "problem", "code": "unknown_account"}
        return
    mark = mark_of(login, order.offer, order.language)
    kept = await asyncio.to_thread(store.report, mark)
    if kept:
        for event in kept:
            yield event
        return
    llm, note = await model_for_today()
    if note:
        yield {"type": "note", "code": note}
    analysis = Analysis(login, order.offer, order.language, llm, shelf_for)
    told = []
    try:
        async for event in analysis.events():
            if event["type"] != "step":
                told.append(event)
            yield event
    finally:
        if llm and llm.neurons:
            asyncio.get_running_loop().run_in_executor(None, store.spend, llm.neurons)
    if analysis.whole and told and told[-1]["type"] == "done":
        await asyncio.to_thread(store.keep_report, mark, login, told)


async def lines_for(order: Order) -> AsyncIterator[str]:
    try:
        async for event in events_for(order):
            yield json.dumps(event, ensure_ascii=False) + "\n"
    except Exception:
        log.exception("The answer broke off")
        yield json.dumps({"type": "problem", "code": "failed"}) + "\n"


@app.post("/api/analyses")
async def analyse(order: Order) -> StreamingResponse:
    headers = {"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
    return StreamingResponse(lines_for(order), media_type="application/x-ndjson", headers=headers)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(PAGE / "index.html")


app.mount("/", StaticFiles(directory=PAGE), name="page")
