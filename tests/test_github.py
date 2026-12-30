import asyncio
import io
import zipfile

import httpx
import pytest

from requisight import github
from requisight.github import LimitReached, UnknownAccount, login_from, own_files, read_account

REPO = {"fork": False, "default_branch": "main"}
SMALL, LARGE = b"5" * 40, "1a" * 20


def zipped(files, comment=SMALL):
    memory = io.BytesIO()
    with zipfile.ZipFile(memory, "w") as pack:
        for path, text in files.items():
            pack.writestr(f"small-main/{path}", text)
        pack.comment = comment
    return memory.getvalue()


def answer(request):
    address = f"{request.url.host}{request.url.path}"
    if address == "api.github.com/users/someone/repos":
        return httpx.Response(
            200,
            json=[
                REPO | {"name": "small", "full_name": "someone/small", "size": 10, "description": " Prices\nof  toys "},
                REPO | {"name": "large", "full_name": "someone/large", "size": 90_000},
                REPO | {"name": "copy", "full_name": "someone/copy", "size": 10, "fork": True},
                REPO | {"name": "empty", "full_name": "someone/empty", "size": 0},
            ],
        )
    if address == "api.github.com/users/busy/repos":
        return httpx.Response(403)
    if address == "codeload.github.com/someone/small/zip/refs/heads/main":
        return httpx.Response(
            200, content=zipped({"app.py": "print(1)\n", "node_modules/a.js": "a()\n", "photo.png": "x"})
        )
    if address == "api.github.com/repos/someone/large/git/ref/heads/main":
        return httpx.Response(200, json={"object": {"sha": LARGE}})
    if address == f"api.github.com/repos/someone/large/git/trees/{LARGE}":
        tree = [
            {"type": "blob", "path": "src/index.ts", "size": 40, "sha": "1"},
            {"type": "blob", "path": "src/lost.ts", "size": 40, "sha": "1"},
            {"type": "tree", "path": "src"},
        ]
        return httpx.Response(200, json={"tree": tree})
    if address == f"raw.githubusercontent.com/someone/large/{LARGE}/src/index.ts":
        return httpx.Response(200, text="export const answer = 42;\n")
    return httpx.Response(404)


@pytest.fixture
def offline(monkeypatch):
    monkeypatch.setattr(
        github,
        "client",
        lambda token=None: httpx.AsyncClient(transport=httpx.MockTransport(answer), follow_redirects=True),
    )


@pytest.mark.parametrize("text", ["someone", " @someone ", "https://github.com/someone", "github.com/someone/small"])
def test_login_is_read_from_what_people_paste(text):
    assert login_from(text) == "someone"


@pytest.mark.parametrize("text", ["", "not a login", "-x", "a" * 60, "../../etc"])
def test_wrong_login_is_refused(text):
    with pytest.raises(UnknownAccount):
        login_from(text)


def test_account_is_read_without_forks_and_borrowed_files(offline):
    account = asyncio.run(read_account("someone"))
    files = {(source.repo, source.path, source.version) for source in account.sources}
    assert files == {("small", "app.py", SMALL.decode()), ("large", "src/index.ts", LARGE)}
    assert account.about == {"small": "Prices of toys", "large": ""}


def test_refused_token_does_not_stop_the_reading(monkeypatch):
    seen = []

    def strict(request):
        seen.append("Authorization" in request.headers)
        return httpx.Response(401) if seen[-1] else answer(request)

    ordinary = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **how: ordinary(transport=httpx.MockTransport(strict), **how))
    account = asyncio.run(read_account("someone", "expired"))
    assert {source.repo for source in account.sources} == {"small", "large"}
    assert seen[0] and not any(seen[1:])


def test_archive_without_a_commit_is_linked_by_its_branch():
    sources = github.unpack(zipped({"app.py": "print(1)\n"}, b"made by hand"), REPO | {"name": "small"})
    assert [source.version for source in sources] == ["main"]


def test_missing_account_and_limit_are_told_apart(offline):
    with pytest.raises(UnknownAccount):
        asyncio.run(read_account("nobody"))
    with pytest.raises(LimitReached):
        asyncio.run(read_account("busy"))


def test_folders_with_their_own_licence_are_somebody_elses():
    paths = ["src/app.py", "LICENSE", "libs/tool/LICENSE", "libs/tool/tool.py", "libs/mine/LICENSE", "libs/mine/a.py"]
    marks = {"LICENSE": "mit", "libs/tool/LICENSE": "bsd", "libs/mine/LICENSE": "mit"}
    assert sorted(own_files(dict.fromkeys(paths, 10), marks)) == ["libs/mine/a.py", "src/app.py"]


def test_large_repository_is_read_evenly():
    sizes = {f"big/file_{number}.py": 10 for number in range(900)} | {"small/only.py": 10}
    chosen = own_files(sizes, {})
    assert len(chosen) == github.MOST_FILES_IN_REPO
    assert "small/only.py" in chosen
