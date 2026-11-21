"""Editable weekly session counts, separate from the official minutes table."""

import tomllib
from pathlib import Path

from .rules import GROUPS, CurriculumKey, CurriculumLoad, Period, Subject, official_weekly_minutes


DEFAULT_WEEKLY_SESSIONS_PATH = Path(__file__).resolve().parents[1] / "config" / "weekly_sessions.toml"

_PERIODS = {"octmay": Period.OCTOBER_MAY, "sepjun": Period.SEPTEMBER_JUNE}

type WeeklySessions = dict[Period, dict[int, dict[Subject, int]]]


def load_weekly_sessions(path: Path = DEFAULT_WEEKLY_SESSIONS_PATH) -> WeeklySessions:
    with path.open("rb") as file:
        data = tomllib.load(file)

    config: WeeklySessions = {}
    for period_key, grades in data.items():
        if period_key not in _PERIODS or not isinstance(grades, dict):
            raise ValueError(f"Periodo inválido: {period_key}; se espera octmay o sepjun")
        config[_PERIODS[period_key]] = {}
        for grade_key, subjects in grades.items():
            location = f"{period_key}.{grade_key}"
            if grade_key not in {"1", "2", "3", "4", "5", "6"} or not isinstance(subjects, dict):
                raise ValueError(f"{location}: se espera una tabla para un curso de 1 a 6")
            grade = int(grade_key)
            counts: dict[Subject, int] = {}
            for subject_key, count in subjects.items():
                subject = Subject.__members__.get(subject_key)
                field = f"{location}.{subject_key}"
                if subject is None:
                    raise ValueError(f"{field}: asignatura curricular inválida para el curso")
                if type(count) is not int or count < 0:
                    raise ValueError(f"{field}: se espera un número entero de sesiones mayor o igual a 0")
                if count > 0 and official_weekly_minutes(grade, subject) is None:
                    raise ValueError(f"{field}: asignatura curricular inválida para el curso")
                counts[subject] = count
            config[_PERIODS[period_key]][grade] = counts
    return config


def curriculum_for_period(config: WeeklySessions, period: Period) -> dict[CurriculumKey, CurriculumLoad]:
    """Build the per-group loads expected by Plan from one period's course settings."""
    grades = config.get(period, {})
    curriculum = {}
    for group, grade in GROUPS.items():
        for subject, count in grades.get(grade, {}).items():
            minutes = official_weekly_minutes(grade, subject)
            if minutes is None:
                if count == 0:
                    continue
                raise ValueError(f"{period}, {grade}, {subject}: falta la carga oficial")
            curriculum[group, subject] = CurriculumLoad(
                weekly_minutes_required=minutes, sessions_required=count
            )
    return curriculum
