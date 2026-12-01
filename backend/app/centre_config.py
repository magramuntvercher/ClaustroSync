"""Editable school defaults and location of the optional official logo."""

import tomllib
from datetime import datetime
from zoneinfo import ZoneInfo

from .activity_palette import CONFIG

CENTRE_FILE = CONFIG / "centre.toml"
LOGO_FILE = CONFIG / "school-logo.png"


def load_centre_defaults():
    with CENTRE_FILE.open("rb") as file:
        return tomllib.load(file)


def school_logo_path():
    return LOGO_FILE if LOGO_FILE.is_file() else None


def current_school_year(today=None):
    today = today or datetime.now(ZoneInfo("Europe/Madrid")).date()
    start = today.year if today.month >= 9 else today.year - 1
    return f"{start}-{(start + 1) % 100:02d}"
