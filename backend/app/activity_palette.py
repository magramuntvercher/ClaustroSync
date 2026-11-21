"""Palette shared by timetable review and PDF export."""

import json
from functools import cache
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[1] / "config"


@cache
def activity_palette():
    return json.loads((CONFIG / "activity_palette.json").read_text(encoding="utf-8"))
