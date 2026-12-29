import json
import tomllib

from requisight.app import app
from requisight.paths import ROOT

HOSTING = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))


def test_the_time_limit_belongs_to_the_entry_point():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    module, _, name = project["tool"]["vercel"]["entrypoint"].partition(":")
    assert name == "app"
    assert list(HOSTING["functions"]) == [f"{module.replace('.', '/')}.py"]
    assert (ROOT / f"{module.replace('.', '/')}.py").is_file()


def test_every_job_calls_an_existing_address_once_a_day():
    addresses = {route.path for route in app.routes if "GET" in getattr(route, "methods", None) or ()}
    hours = []
    for job in HOSTING["crons"]:
        assert job["path"] in addresses
        minute, hour, *days = job["schedule"].split()
        assert minute.isdigit() and hour.isdigit() and days == ["*", "*", "*"]
        hours.append(int(hour))
    assert hours[0] == 0
    assert all(later - earlier <= 6 for earlier, later in zip(hours, [*hours[1:], 24], strict=True))
