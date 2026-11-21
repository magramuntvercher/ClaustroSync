from pathlib import Path

import pytest

from backend.app.curriculum_config import (
    DEFAULT_WEEKLY_SESSIONS_PATH,
    curriculum_for_period,
    load_weekly_sessions,
)
from backend.app.rules import CurriculumLoad, Period, Plan, Subject
from backend.app.validation import validate_plan, validate_weekly_sessions


SUBJECTS = (
    Subject.LENGUA, Subject.MATEMATICAS, Subject.VALENCIANO, Subject.MEDIO, Subject.INGLES,
    Subject.EF, Subject.MUSICA, Subject.PLASTICA, Subject.RELIGION, Subject.TUTORIA, Subject.VALORES,
)


@pytest.mark.parametrize(
    ("period", "total", "rows"),
    [
        (
            Period.OCTOBER_MAY,
            30,
            [(5, 5, 5, 3, 3, 3, 2, 1, 2, 1, 0)] * 3 + [
                (5, 5, 5, 4, 3, 3, 2, 1, 1, 1, 0),
                (4, 4, 5, 4, 3, 3, 2, 1, 2, 1, 1),
                (4, 5, 5, 4, 3, 3, 2, 1, 1, 1, 1),
            ],
        ),
        (
            Period.SEPTEMBER_JUNE,
            20,
            [(4, 3, 3, 2, 2, 2, 1, 1, 1, 1, 0)] * 4
            + [(3, 3, 3, 2, 2, 2, 1, 1, 1, 1, 1)] * 2,
        ),
    ],
)
@pytest.mark.parametrize("grade", range(1, 7))
def test_initial_configuration_matches_timetable_and_all_parallels(period, total, rows, grade):
    config = load_weekly_sessions()
    assert set(config[period]) == set(range(1, 7))
    counts = config[period][grade]
    assert counts == dict(zip(SUBJECTS, rows[grade - 1], strict=True))
    assert sum(counts.values()) == total

    curriculum = curriculum_for_period(config, period)
    for letter in "ABC":
        loads = {subject: load for (group, subject), load in curriculum.items()
                 if group == f"{grade}.º{letter}"}
        assert {subject: load.sessions_required for subject, load in loads.items()} == {
            subject: count for subject, count in counts.items()
            if subject != Subject.VALORES or grade in (5, 6)
        }


def test_edits_to_a_course_apply_to_its_parallels_and_preserve_official_minutes(tmp_path):
    path = tmp_path / "sessions.toml"
    initial = DEFAULT_WEEKLY_SESSIONS_PATH.read_text(encoding="utf-8")
    path.write_text(initial.replace("LENGUA = 5", "LENGUA = 4", 1), encoding="utf-8")

    curriculum = curriculum_for_period(load_weekly_sessions(path), Period.OCTOBER_MAY)
    for letter in "ABC":
        assert curriculum[f"1.º{letter}", Subject.LENGUA] == CurriculumLoad(225, 4)
        assert curriculum[f"2.º{letter}", Subject.LENGUA] == CurriculumLoad(225, 5)
    assert curriculum["1.ºA", Subject.MATEMATICAS] == CurriculumLoad(225, 5)
    assert curriculum["4.ºB", Subject.LENGUA] == CurriculumLoad(180, 5)


def test_september_june_can_set_independent_session_counts(tmp_path):
    path = tmp_path / "sessions.toml"
    initial = DEFAULT_WEEKLY_SESSIONS_PATH.read_text(encoding="utf-8")
    path.write_text(
        initial.replace('[sepjun."1"]\nLENGUA = 4', '[sepjun."1"]\nLENGUA = 3', 1),
        encoding="utf-8",
    )
    config = load_weekly_sessions(path)

    key = "1.ºA", Subject.LENGUA
    assert curriculum_for_period(load_weekly_sessions(), Period.SEPTEMBER_JUNE)[key] == CurriculumLoad(225, 4)
    assert curriculum_for_period(config, Period.SEPTEMBER_JUNE)[key] == CurriculumLoad(225, 3)
    assert curriculum_for_period(config, Period.SEPTEMBER_JUNE)["2.ºA", Subject.LENGUA] == CurriculumLoad(225, 4)
    assert curriculum_for_period(config, Period.OCTOBER_MAY)[key] == CurriculumLoad(225, 5)


@pytest.mark.parametrize(
    ("contents", "location"),
    [
        ('[unknown."1"]\nLENGUA = 5', "unknown"),
        ('[octmay."7"]\nLENGUA = 5', "octmay.7"),
        ('[octmay."1"]\nLECTURA = 2', "octmay.1.LECTURA"),
        ('[octmay."1"]\nUNKNOWN = 2', "octmay.1.UNKNOWN"),
        ('[octmay."1"]\nLENGUA = -1', "octmay.1.LENGUA"),
        ('[octmay."1"]\nLENGUA = true', "octmay.1.LENGUA"),
        ('[octmay."1"]\nLENGUA = 2.5', "octmay.1.LENGUA"),
    ],
)
def test_invalid_configuration_identifies_the_entry(tmp_path: Path, contents, location):
    path = tmp_path / "sessions.toml"
    path.write_text(contents, encoding="utf-8")

    with pytest.raises(ValueError) as error:
        load_weekly_sessions(path)
    assert location in str(error.value)


def test_initial_configuration_fits_capacity_in_both_periods():
    config = load_weekly_sessions()
    assert validate_weekly_sessions(config) == []
    for period in Period:
        plan = Plan(period=period, curriculum=curriculum_for_period(config, period))
        assert "curriculum_group_capacity" not in {issue.code for issue in validate_plan(plan)}


@pytest.mark.parametrize(
    ("grade", "extras"),
    [
        (3, {Subject.LECTURA: CurriculumLoad(90, 2)}),
        (4, {Subject.LECTURA: CurriculumLoad(90, 2)}),
        (5, {Subject.LIBRE_DISPOSICION: CurriculumLoad(45, 1)}),
        (6, {Subject.LIBRE_DISPOSICION: CurriculumLoad(45, 1)}),
    ],
)
def test_september_june_upper_grades_can_redistribute_their_sessions(tmp_path, grade, extras):
    period = Period.SEPTEMBER_JUNE
    path = tmp_path / "sessions.toml"
    before, course = DEFAULT_WEEKLY_SESSIONS_PATH.read_text(encoding="utf-8").split(
        f'[sepjun."{grade}"]\n', 1
    )
    additions = "".join(f"{subject.name} = {load.sessions_required}\n" for subject, load in extras.items())
    reduction = sum(load.sessions_required for load in extras.values())
    initial_language = 4 if grade in (3, 4) else 3
    new_language = initial_language - reduction
    path.write_text(
        before + f'[sepjun."{grade}"]\n' + additions + course.replace(f"LENGUA = {initial_language}", f"LENGUA = {new_language}", 1),
        encoding="utf-8",
    )

    config = load_weekly_sessions(path)
    assert sum(config[period][grade].values()) == 20
    assert validate_weekly_sessions({period: config[period]}) == []
    curriculum = curriculum_for_period(config, period)
    for letter in "ABC":
        group = f"{grade}.º{letter}"
        assert curriculum[group, Subject.LENGUA] == CurriculumLoad(180, new_language)
        for subject, load in extras.items():
            assert curriculum[group, subject] == load


def test_september_june_reports_weekly_capacity_by_course_and_group(tmp_path):
    path = tmp_path / "sessions.toml"
    path.write_text('[sepjun."4"]\nLENGUA = 20\nLECTURA = 2\n', encoding="utf-8")
    config = load_weekly_sessions(path)
    issues = validate_weekly_sessions(config)
    assert [(issue.code, issue.detail) for issue in issues] == [
        ("curriculum_course_capacity", "Septiembre/Junio, 4.º: 22 sesiones para 20 franjas semanales (exceso de 2)")
    ]
    period = Period.SEPTEMBER_JUNE
    plan = Plan(period=period, curriculum=curriculum_for_period(config, period))
    assert sum(issue.code == "curriculum_group_capacity" for issue in validate_plan(plan)) == 3
