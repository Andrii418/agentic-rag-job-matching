import pytest

from requisight.code import Source
from requisight.evidence import Claim, Unconfirmed, confirm
from requisight.search import Shelf


def test_right_line_is_confirmed(shelf):
    proof = confirm(shelf, Claim(file="shop/shop/client.py", line=7, code="return httpx.get(address)"))
    assert (proof.line, proof.sure) == (6, True)
    assert proof.url.endswith("/someone/shop/blob/main/shop/client.py#L7")
    assert proof.code[proof.line - proof.start].strip() == "return httpx.get(address)"


def test_wrong_number_is_corrected(shelf):
    assert confirm(shelf, Claim(file="shop/shop/client.py", line=1, code="  again(attempt)")).line == 8
    assert confirm(shelf, Claim(file="shop/shop/client.py", line=900, code="return httpx.get(address)")).line == 6


def test_end_of_the_path_is_enough_when_it_is_the_only_one(shelf):
    assert confirm(shelf, Claim(file="queries.py", line=4, code="JOIN users u ON u.id = o.user_id")).line == 3


@pytest.mark.parametrize(
    ("file", "code"),
    [
        ("shop/shop/client.py", "requests.post(address)"),
        ("shop/shop/nothing.py", "return httpx.get(address)"),
        ("shop/shop/client.py", ""),
        ("shop/shop/client.py", ")"),
    ],
)
def test_invented_proofs_are_refused(shelf, file, code):
    with pytest.raises(Unconfirmed):
        confirm(shelf, Claim(file=file, line=7, code=code))


def test_comments_and_package_lists_are_not_proofs():
    texts = {"app.py": "# sends messages to Kafka\nstart()\n", "requirements.txt": "confluent-kafka\n"}
    shelf = Shelf.build("someone", [Source("site", path, text) for path, text in texts.items()], Nothing())
    with pytest.raises(Unconfirmed):
        confirm(shelf, Claim(file="site/app.py", line=1, code="# sends messages to Kafka"))
    assert not confirm(shelf, Claim(file="site/requirements.txt", line=1, code="confluent-kafka")).sure


def test_texts_of_a_page_are_not_proofs():
    page = """<meta name="description" content="Monitoring of the infrastructure in real time">
<div class="title">Real-time monitoring</div>
<form id="login" action="/enter">
The platform watches every machine
<img src="faces.png" alt="Detection of faces (Haar)">
<script>
fetch("/api/machines").then(show);
"""
    view = (
        "export const Card = () => (\n  <p>Real-time monitoring of machines</p>\n);\nlet all: Array<string> = names;\n"
    )
    shelf = Shelf.build("someone", [Source("site", "index.html", page), Source("site", "card.tsx", view)], Nothing())
    lines = page.split("\n")
    for number in (0, 1, 2, 3, 4):
        with pytest.raises(Unconfirmed, match="text of a page"):
            confirm(shelf, Claim(file="site/index.html", line=number + 1, code=lines[number]))
    with pytest.raises(Unconfirmed, match="text of a page"):
        confirm(shelf, Claim(file="site/card.tsx", line=2, code="<p>Real-time monitoring of machines</p>"))
    assert confirm(shelf, Claim(file="site/index.html", line=3, code=lines[2]), {"frontend"}).sure
    assert confirm(shelf, Claim(file="site/index.html", line=7, code=lines[6])).sure
    assert confirm(shelf, Claim(file="site/card.tsx", line=4, code="let all: Array<string> = names;")).sure


@pytest.mark.parametrize(
    ("path", "text", "borrowed", "line"),
    [
        ("a.py", "import httpx\n\nhttpx = httpx\nhttpx.get(place)\n", 1, 4),
        ("a.py", "from tool import Kind, press as push\n\n# push(it)\npress = 1\npush(it, Kind.small)\n", 1, 5),
        ("a.py", "from tool import (\n    Kind,\n    press,\n)\n\npress(it)\n", 1, 6),
        ("a.py", "import torch.nn as nn\n\nlayer = nn.Linear(3, 4)\n", 1, 3),
        ("a.ts", 'import { Client, open as start } from "tool";\n\nlet a: Client;\nstart(a);\n', 1, 4),
        ("a.ts", 'import {\n  Client,\n  start,\n} from "tool";\n\nstart();\n', 1, 6),
        ("a.js", 'const express = require("express");\n\nconst app = express();\n', 1, 3),
        ("A.java", "import java.util.List;\n\nclass A {\n  List<String> names;\n}\n", 1, 4),
    ],
)
def test_import_leads_to_the_line_that_uses_it(path, text, borrowed, line):
    shelf = Shelf.build("someone", [Source("site", path, text)], Nothing())
    proof = confirm(shelf, Claim(file=f"site/{path}", line=borrowed, code=text.split("\n")[borrowed - 1]))
    assert (proof.line + 1, proof.sure) == (line, True)


def test_import_that_nobody_uses_is_a_weak_proof():
    shelf = Shelf.build("someone", [Source("site", "a.py", "import httpx\n\nprint('nothing')\n")], Nothing())
    proof = confirm(shelf, Claim(file="site/a.py", line=1, code="import httpx"))
    assert (proof.line, proof.sure) == (0, False)


class Nothing:
    @staticmethod
    def encode(texts):
        return [[0.0]] * len(texts)
