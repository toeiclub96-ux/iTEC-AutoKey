import json
from pathlib import Path

VERSION = json.loads((Path(__file__).parents[1] / "version.json").read_text(encoding="utf-8"))["version"]
