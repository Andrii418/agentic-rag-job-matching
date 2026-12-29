import asyncio
import json
import re
from dataclasses import dataclass, field
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

ADDRESS = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1"
WAITS = (1, 3, 8)
USED_UP = re.compile(r"\b3036\b|daily free allocation")
QUIET = {"chat_template_kwargs": {"enable_thinking": False}}
BRIEF = {"reasoning_effort": "low"}


class ModelError(Exception):
    pass


class LimitUsedUp(ModelError):
    pass


class KeyRefused(ModelError):
    pass


@dataclass(frozen=True)
class Rate:
    read: float
    written: float
    options: dict[str, Any]


RATES = {
    "@cf/google/gemma-4-26b-a4b-it": Rate(9_091, 27_273, QUIET),
    "@cf/zai-org/glm-4.7-flash": Rate(5_500, 36_400, QUIET),
    "@cf/openai/gpt-oss-20b": Rate(18_182, 27_273, BRIEF),
    "@cf/openai/gpt-oss-120b": Rate(31_818, 68_182, BRIEF),
}


def flat(schema: dict) -> dict:
    shared = schema.get("$defs", {})

    def walk(part: Any) -> Any:
        if isinstance(part, list):
            return [walk(item) for item in part]
        if not isinstance(part, dict):
            return part
        if "$ref" in part:
            return walk(shared[part["$ref"].rpartition("/")[2]])
        named = part.get("properties")
        rest = {key: walk(value) for key, value in part.items() if key not in ("$defs", "title", "properties")}
        return rest | ({"properties": {key: walk(value) for key, value in named.items()}} if named else {})

    return walk(schema)


@dataclass(frozen=True)
class Tool:
    name: str
    about: str
    shape: type[BaseModel]

    @property
    def schema(self) -> dict:
        parameters = flat(self.shape.model_json_schema())
        return {
            "type": "function",
            "function": {"name": self.name, "description": self.about, "parameters": parameters},
        }


@dataclass(frozen=True)
class Call:
    id: str
    name: str
    arguments: Any


@dataclass(frozen=True)
class Reply:
    text: str
    calls: list[Call]
    message: dict = field(repr=False)


def json_in(text: str) -> Any:
    for start in (found.start() for found in re.finditer(r"[{\[]", text)):
        try:
            return json.JSONDecoder().raw_decode(text[start:])[0]
        except ValueError:
            continue
    return None


def calls_in(message: dict, tools: list[Tool]) -> list[Call]:
    calls = []
    for number, item in enumerate(message.get("tool_calls") or []):
        function = item.get("function") or item
        arguments = function.get("arguments")
        arguments = json_in(arguments) if isinstance(arguments, str) else arguments
        calls.append(Call(item.get("id") or f"call_{number}", function.get("name", ""), arguments))
    if calls or not tools:
        return calls
    written = json_in(message.get("content") or "")
    if not isinstance(written, dict):
        return []
    if written.get("name") in {tool.name for tool in tools}:
        return [Call("call_0", written["name"], written.get("arguments") or written.get("parameters") or {})]
    return [Call("call_0", tools[-1].name, written)]


def problems_in(error: ValidationError) -> str:
    return "; ".join(f"{'.'.join(map(str, item['loc']))}: {item['msg']}" for item in error.errors()[:5])


def connection(account: str, token: str, transport: httpx.AsyncBaseTransport | None = None) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=ADDRESS.format(account=account),
        headers={"Authorization": f"Bearer {token}"},
        timeout=30,
        transport=transport,
    )


class Llm:
    def __init__(self, http: httpx.AsyncClient, model: str) -> None:
        self.http = http
        self.model = model
        self.rate = RATES.get(model) or Rate(30_000, 90_000, {})
        self.neurons = 0.0

    async def send(self, body: dict, patience: float) -> dict:
        problem = ""
        for wait in (*WAITS, None):
            try:
                answer = await self.http.post("/chat/completions", json=body, timeout=patience)
            except httpx.TransportError as error:
                problem = type(error).__name__
            else:
                if answer.is_success:
                    return answer.json()
                problem = f"{answer.status_code} {answer.text[:300]}"
                if answer.status_code == 429 and USED_UP.search(answer.text):
                    raise LimitUsedUp(problem)
                if answer.status_code in (401, 403):
                    raise KeyRefused(problem)
                if answer.status_code < 500 and answer.status_code not in (408, 429):
                    break
            if wait is not None:
                await asyncio.sleep(wait)
        raise ModelError(problem)

    async def chat(self, messages: list[dict], tools: list[Tool], longest: int = 600) -> Reply:
        body = {
            "model": self.model,
            "messages": messages,
            "max_completion_tokens": longest,
            "temperature": 0.1,
            "tools": [tool.schema for tool in tools],
            "tool_choice": "required",
            **self.rate.options,
        }
        answer = await self.send(body, patience=15 + longest / 25)
        usage = answer.get("usage") or {}
        read, written = usage.get("prompt_tokens") or 0, usage.get("completion_tokens") or 0
        self.neurons += (read * self.rate.read + written * self.rate.written) / 1e6
        message = (answer.get("choices") or [{}])[0].get("message") or {}
        calls = calls_in(message, tools)
        text = message.get("content") or ""
        said = "\n".join(f"{call.name} {json.dumps(call.arguments, ensure_ascii=False)}" for call in calls)
        return Reply(text, calls, {"role": "assistant", "content": said or text or "…"})

    async def fill[Shape: BaseModel](
        self, messages: list[dict], tool: Tool, shape: type[Shape], longest: int = 2_000
    ) -> Shape:
        messages = list(messages)
        problem = "no answer"
        for _ in range(2):
            reply = await self.chat(messages, [tool], longest)
            if reply.calls:
                try:
                    return shape.model_validate(reply.calls[0].arguments)
                except ValidationError as error:
                    problem = problems_in(error)
                messages += [reply.message, answers([(reply.calls[0], f"Not accepted. {problem}. Send it again.")])]
            else:
                messages += [reply.message, {"role": "user", "content": f"Answer by calling {tool.name}."}]
        raise ModelError(f"{tool.name}: {problem}")


def answers(given: list[tuple[Call, str]]) -> dict:
    return {"role": "user", "content": "\n\n".join(f"Answer of {call.name}:\n{text}" for call, text in given)}
