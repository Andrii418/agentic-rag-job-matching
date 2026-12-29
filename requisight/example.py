import argparse
import asyncio
import json

from requisight.analysis import Analysis
from requisight.github import read_account
from requisight.llm import Llm, connection
from requisight.paths import PACKAGE
from requisight.reader import reader
from requisight.search import Shelf
from requisight.settings import Settings

OFFERS = PACKAGE / "example"
PAGE = PACKAGE / "page"
ORDER = ("offer", "account", "step", "verdict", "advice", "done")


def in_order(events: list[dict]) -> list[dict]:
    return sorted(events, key=lambda event: (ORDER.index(event["type"]), event.get("id", 0)))


async def record(login: str, languages: list[str]) -> None:
    settings = Settings.read()
    account = await read_account(login, settings.github)
    shelf = await asyncio.to_thread(Shelf.build, login, account.sources, reader(), about=account.about)

    async def shelf_for(_: str) -> Shelf:
        return shelf

    async with connection(settings.account, settings.token) as http:
        for language in languages:
            offer = (OFFERS / f"offer-{language}.txt").read_text(encoding="utf-8")
            llm = Llm(http, settings.model)
            analysis = Analysis(login, offer, language, llm, shelf_for)
            events = [event async for event in analysis.events()]
            if not analysis.whole or events[-1]["type"] != "done":
                print(f"{language}: the language model did not finish, the example stays as it was")
                continue
            file = PAGE / f"example-{language}.json"
            file.write_text(json.dumps(in_order(events), ensure_ascii=False), encoding="utf-8", newline="\n")
            print(f"{language}: {file.name}, {file.stat().st_size // 1024} KB, {round(llm.neurons)} neurons")


def main() -> None:
    parser = argparse.ArgumentParser(description="Records the example shown on the page")
    parser.add_argument("login")
    parser.add_argument("--language", choices=("pl", "en"), action="append")
    asked = parser.parse_args()
    asyncio.run(record(asked.login, asked.language or ["pl", "en"]))


if __name__ == "__main__":
    main()
