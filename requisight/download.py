import json
import shutil
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from requisight.paths import BASE_MODEL, OPEN_CODE, PROJECTS

HUB = "https://huggingface.co"
MODEL = "ibm-granite/granite-embedding-small-english-r2"
MODEL_FILES = ("config.json", "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json", "model.safetensors")
CODE = "codeparrot/github-code"
CODE_PARTS = 3
OPEN_PROJECTS = (
    "docker/awesome-compose",
    "fastapi/full-stack-fastapi-template",
    "huggingface/peft",
    "langchain-ai/langgraph",
    "modelcontextprotocol/python-sdk",
    "openai/openai-agents-python",
    "pgvector/pgvector-python",
    "pydantic/pydantic-ai",
    "qdrant/qdrant-client",
    "redis/redis-py",
)


def save(address: str, target: Path) -> Path:
    if target.exists():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    request = urllib.request.Request(address, headers={"User-Agent": "python-client"})
    with urllib.request.urlopen(request, timeout=60) as answer, part.open("wb") as file:
        shutil.copyfileobj(answer, file, 1 << 20)
    return part.rename(target)


def wanted() -> list[tuple[str, Path]]:
    model = [(f"{HUB}/{MODEL}/resolve/main/{name}", BASE_MODEL / name) for name in MODEL_FILES]
    names = [f"train-{part:05}-of-01126.parquet" for part in range(CODE_PARTS)]
    code = [(f"{HUB}/datasets/{CODE}/resolve/main/data/{name}", OPEN_CODE / name) for name in names]
    projects = [
        (f"https://codeload.github.com/{name}/zip/HEAD", PROJECTS / f"{name.replace('/', '__')}.zip")
        for name in OPEN_PROJECTS
    ]
    return model + projects + code


def main() -> None:
    with ThreadPoolExecutor(6) as pool:
        files = list(pool.map(lambda job: save(*job), wanted()))
    print(json.dumps({file.name: file.stat().st_size for file in files}, indent=1))


if __name__ == "__main__":
    main()
