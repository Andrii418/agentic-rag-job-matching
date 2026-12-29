import os
from dataclasses import dataclass
from pathlib import Path

from requisight.paths import ROOT

ENV_FILE = ROOT / ".env"
MODEL_NAME = "@cf/google/gemma-4-26b-a4b-it"
DAILY_NEURONS = 9_500
OFFERS_A_DAY = 3


def from_file(file: Path) -> dict[str, str]:
    if not file.is_file():
        return {}
    lines = file.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    pairs = (line.partition("=") for line in lines if "=" in line and not line.lstrip().startswith("#"))
    return {name.strip(): value.strip().strip("\"'") for name, _, value in pairs}


@dataclass(frozen=True)
class Settings:
    account: str = ""
    token: str = ""
    model: str = MODEL_NAME
    neurons: float = DAILY_NEURONS
    database: str = ""
    github: str = ""
    offers: int = OFFERS_A_DAY
    blocked: frozenset[str] = frozenset()
    cleaning: str = ""

    @classmethod
    def read(cls, file: Path | None = None) -> "Settings":
        values = {**from_file(file or ENV_FILE), **os.environ}
        return cls(
            account=values.get("CLOUDFLARE_ACCOUNT_ID", ""),
            token=values.get("CLOUDFLARE_API_TOKEN", ""),
            model=values.get("LLM_MODEL") or MODEL_NAME,
            neurons=float(values.get("DAILY_NEURONS") or DAILY_NEURONS),
            database=values.get("DATABASE_URL", ""),
            github=values.get("GITHUB_TOKEN", ""),
            offers=int(values.get("OFFERS_A_DAY") or OFFERS_A_DAY),
            blocked=frozenset(values.get("BLOCKED_LOGINS", "").lower().replace(",", " ").split()),
            cleaning=values.get("CRON_SECRET", ""),
        )
