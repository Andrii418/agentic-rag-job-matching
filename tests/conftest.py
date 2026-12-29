import json
import re

import httpx
import numpy as np
import pytest

from requisight import settings
from requisight.code import Source
from requisight.llm import Llm, connection
from requisight.search import Shelf

SETTINGS = (
    "BLOCKED_LOGINS",
    "CLOUDFLARE_ACCOUNT_ID",
    "CLOUDFLARE_API_TOKEN",
    "CRON_SECRET",
    "DAILY_NEURONS",
    "DATABASE_URL",
    "GITHUB_TOKEN",
    "LLM_MODEL",
    "OFFERS_A_DAY",
)
TOPICS = ("retry|attempt|fails|again", "distance|haversine|coordinates|points", "theme|dark|light", "select|join|sql")
FILES = {
    "shop/client.py": "import httpx\n\n\ndef load(address):\n    for attempt in range(3):\n        try:\n"
    "            return httpx.get(address)\n        except httpx.HTTPError:\n            again(attempt)\n",
    "shop/map.py": "def distance(a, b):\n    return haversine(a, b)\n",
    "shop/queries.py": 'ORDERS = """\n    SELECT o.id\n    FROM orders o\n    JOIN users u ON u.id = o.user_id\n"""\n',
    "tests/test_map.py": "from shop.map import distance\n\n\ndef test_distance():\n"
    "    assert distance((0, 0), (0, 0)) == 0\n",
    "requirements.txt": "httpx\npsycopg\n",
}


class Topics:
    @staticmethod
    def encode(texts):
        counts = [[len(re.findall(topic, text, re.IGNORECASE)) for topic in TOPICS] for text in texts]
        vectors = np.array(counts, dtype=np.float32).reshape(-1, len(TOPICS))
        return vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-9)

    def ask(self, question):
        return self.encode([question])[0]


class Script:
    def __init__(self, answer):
        self.answer = answer
        self.asked = []

    def __call__(self, request):
        body = json.loads(request.content)
        self.asked.append(body)
        answer = self.answer(body, len(self.asked))
        return answer if isinstance(answer, httpx.Response) else httpx.Response(200, json=answer)


def says(*calls, text=""):
    calls = [
        {"id": f"c{number}", "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}
        for number, (name, arguments) in enumerate(calls)
    ]
    message = {"role": "assistant", "content": text, "tool_calls": calls}
    return {"choices": [{"message": message}], "usage": {"prompt_tokens": 1000, "completion_tokens": 100}}


def last_answer(body):
    return body["messages"][-1]["content"]


def refuses(status, code, text):
    return httpx.Response(status, json={"success": False, "errors": [{"code": code, "message": text}]})


@pytest.fixture(autouse=True)
def nothing_from_outside(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "ENV_FILE", tmp_path / "none")
    for name in SETTINGS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("requisight.llm.WAITS", (0, 0, 0))


@pytest.fixture
def shelf():
    return Shelf.build("someone", [Source("shop", path, text) for path, text in FILES.items()], Topics(), 0.6)


@pytest.fixture
def scripted():
    def make(answer):
        script = Script(answer)
        llm = Llm(connection("account", "key", httpx.MockTransport(script)), "@cf/google/gemma-4-26b-a4b-it")
        llm.script = script
        return llm

    return make
