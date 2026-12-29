from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
ROOT = PACKAGE.parent
DATA = ROOT / "data"
BASE_MODEL = DATA / "granite"
OPEN_CODE = DATA / "github-code"
PROJECTS = DATA / "projects"
BUILD = ROOT / "build"
MODEL = PACKAGE / "model"
