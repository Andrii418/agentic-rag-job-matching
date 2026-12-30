import asyncio
import io
import logging
import re
import zipfile
from dataclasses import dataclass
from itertools import chain, zip_longest
from pathlib import PurePosixPath

import httpx

from requisight.code import Source, handwritten, readable

API = "https://api.github.com"
RAW = "https://raw.githubusercontent.com"
ZIPS = "https://codeload.github.com"
LOGIN = re.compile(r"[A-Za-z\d](?:[A-Za-z\d-]{0,37}[A-Za-z\d])?")
SMALL_REPO = 20_000
MOST_REPOS = 40
MOST_FILES = 2_500
MOST_FILES_IN_REPO = 300
COMMIT = re.compile(r"[\da-f]{40}")
LICENCE = re.compile(r"(?i)(?:licen[cs]e|copying)[!\w.-]*$")

log = logging.getLogger("requisight")


@dataclass(frozen=True)
class Account:
    sources: list[Source]
    about: dict[str, str]


class GitHubError(Exception):
    pass


class UnknownAccount(GitHubError):
    pass


class LimitReached(GitHubError):
    pass


def login_from(text: str) -> str:
    name = re.sub(r"^(?:https?://)?(?:www\.)?github\.com/", "", text.strip()).lstrip("@").split("/")[0]
    if not LOGIN.fullmatch(name):
        raise UnknownAccount(name)
    return name


def client(token: str = "") -> httpx.AsyncClient:
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return httpx.AsyncClient(headers=headers, timeout=30, follow_redirects=True)


async def ask(http: httpx.AsyncClient, address: str, **query: str | int) -> httpx.Response:
    answer = await http.get(address, params=query or None)
    if answer.status_code == 401:
        log.warning("GitHub refused the token, the reading goes on without it")
        http.headers.pop("Authorization", None)
        answer = await http.get(address, params=query or None)
    if answer.status_code == 404:
        raise UnknownAccount(address)
    if answer.status_code in (403, 429):
        raise LimitReached(address)
    answer.raise_for_status()
    return answer


async def repositories(http: httpx.AsyncClient, login: str) -> list[dict]:
    answer = await ask(http, f"{API}/users/{login}/repos", per_page=100, sort="pushed", type="owner")
    own = [repo for repo in answer.json() if not repo["fork"] and repo["size"] > 0]
    return own[:MOST_REPOS]


def own_files(sizes: dict[str, int], marks: dict[str, str | int]) -> list[str]:
    licences = {path: marks.get(path) for path in sizes if LICENCE.search(path)}
    own = {mark for path, mark in licences.items() if "/" not in path}
    borrowed = tuple(
        f"{PurePosixPath(path).parent}/" for path, mark in licences.items() if path.count("/") > 1 and mark not in own
    )
    folders: dict[str, list[str]] = {}
    for path, size in sorted(sizes.items()):
        if readable(path, size) and not path.startswith(borrowed):
            folders.setdefault(str(PurePosixPath(path).parent), []).append(path)
    in_turns = chain.from_iterable(zip_longest(*folders.values()))
    return [path for path in in_turns if path][:MOST_FILES_IN_REPO]


def unpack(archive: bytes, repo: dict) -> list[Source]:
    with zipfile.ZipFile(io.BytesIO(archive)) as pack:
        commit = pack.comment.decode("ascii", "replace")
        version = commit if COMMIT.fullmatch(commit) else repo["default_branch"]
        items = {item.filename.partition("/")[2]: item for item in pack.infolist() if not item.is_dir()}
        return [
            Source(repo["name"], path, pack.read(items[path]).decode("utf-8", "replace"), version)
            for path in own_files(
                {path: item.file_size for path, item in items.items()}, {path: item.CRC for path, item in items.items()}
            )
        ]


async def from_tree(http: httpx.AsyncClient, repo: dict, gate: asyncio.Semaphore) -> list[Source]:
    name = repo["full_name"]
    head = await ask(http, f"{API}/repos/{name}/git/ref/heads/{repo['default_branch']}")
    version = head.json()["object"]["sha"]
    tree = (await ask(http, f"{API}/repos/{name}/git/trees/{version}", recursive=1)).json()["tree"]
    blobs = [item for item in tree if item["type"] == "blob"]
    paths = own_files({item["path"]: item["size"] for item in blobs}, {item["path"]: item["sha"] for item in blobs})

    async def read(path: str) -> Source:
        async with gate:
            answer = await http.get(f"{RAW}/{name}/{version}/{path}")
        return Source(repo["name"], path, answer.text if answer.is_success else "", version)

    return list(await asyncio.gather(*(read(path) for path in paths)))


async def read_repository(http: httpx.AsyncClient, repo: dict, gate: asyncio.Semaphore) -> list[Source]:
    if repo["size"] > SMALL_REPO:
        return await from_tree(http, repo, gate)
    async with gate:
        answer = await http.get(f"{ZIPS}/{repo['full_name']}/zip/refs/heads/{repo['default_branch']}")
    return await asyncio.to_thread(unpack, answer.content, repo) if answer.is_success else []


async def read_account(login: str, token: str = "") -> Account:
    gate = asyncio.Semaphore(12)
    async with client(token) as http:
        repos = await repositories(http, login_from(login))
        parts = await asyncio.gather(*(read_repository(http, repo, gate) for repo in repos))
    about = {repo["name"]: " ".join((repo.get("description") or "").replace("\0", "").split())[:300] for repo in repos}
    sources = [source for part in parts for source in part if handwritten(source.text)]
    return Account(sources[:MOST_FILES], about)
