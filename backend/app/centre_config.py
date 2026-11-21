"""Editable school defaults and location of the optional official logo."""

import tomllib

from .activity_palette import CONFIG

CENTRE_FILE = CONFIG / "centre.toml"
LOGO_FILE = CONFIG / "school-logo.png"


def load_centre_defaults():
    with CENTRE_FILE.open("rb") as file:
        return tomllib.load(file)


def school_logo_path():
    return LOGO_FILE if LOGO_FILE.is_file() else None
