from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
WORK = DATA / "work"
UPLOADS = DATA / "uploads"
ASSETS = DATA / "assets"
MODELS = DATA / "models"
OUTPUT_DEFAULT = ROOT / "output"
FONTS = ROOT / "fonts"
WEB = ROOT / "web"

for _p in (DATA, WORK, UPLOADS, ASSETS, MODELS, OUTPUT_DEFAULT, FONTS):
    _p.mkdir(parents=True, exist_ok=True)
