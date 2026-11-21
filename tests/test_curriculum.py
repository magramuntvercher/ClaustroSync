from dataclasses import replace

import pytest

from backend.app.rules import (
    CurriculumLoad,
    CurriculumProgress,
    Day,
    Duty,
    Period,
    Plan,
    Session,
    Slot,
    Subject,
    Teacher,
    curriculum_progress,
    official_weekly_minutes,
)
from backend.app.validation import validate_plan

GROUP = "1.ºA"
KEY = GROUP, Subject.MEDIO
TEACHER = Teacher(courses=frozenset({1}), subjects=frozenset({Subject.MEDIO}))


@pytest.mark.parametrize(
    ("grade", "minutes"),
    [
        (1, (135, 90, 45, 135, 225, 225, 135, 225, 90, 45, None, None, None)),
        (2, (135, 90, 45, 135, 225, 225, 135, 225, 90, 45, None, None, None)),
        (3, (135, 90, 45, 135, 180, 180, 135, 225, 90, 45, 90, None, None)),
        (4, (180, 90, 45, 135, 180, 180, 135, 225, 45, 45, 90, None, None)),
        (5, (135, 90, 45, 135, 180, 180, 135, 225, 90, 45, None, 45, 45)),
        (6, (180, 90, 45, 135, 180, 180, 135, 225, 45, 45, None, 45, 45)),
    ],
)
def test_official_curriculum_by_grade(grade, minutes):
    subjects = (
        Subject.MEDIO, Subject.MUSICA, Subject.PLASTICA, Subject.EF,
        Subject.VALENCIANO, Subject.LENGUA, Subject.INGLES, Subject.MATEMATICAS,
        Subject.RELIGION, Subject.TUTORIA, Subject.LECTURA, Subject.VALORES,
        Subject.LIBRE_DISPOSICION,
    )
    assert set(subjects) == set(Subject)
    assert tuple(official_weekly_minutes(grade, subject) for subject in subjects) == minutes


def make_plan(period, load=CurriculumLoad(135, 3), sessions=()):
    return Plan(period, teachers={"ana": TEACHER}, curriculum={KEY: load}, sessions=sessions)


@pytest.mark.parametrize(
    ("period", "expected_minutes"),
    [(Period.OCTOBER_MAY, 135), (Period.SEPTEMBER_JUNE, 180)],
)
def test_same_number_of_sessions_can_yield_different_minutes(period, expected_minutes):
    sessions = tuple(
        Session(day.name, Subject.MEDIO, GROUP, "ana", Slot(day, 3))
        for day in (Day.MONDAY, Day.TUESDAY, Day.WEDNESDAY)
    )
    plan = make_plan(period, sessions=sessions)

    progress = curriculum_progress(plan)[KEY]
    assert progress == CurriculumProgress(135, 3, expected_minutes)
    assert progress.difference_minutes == expected_minutes - 135
    assert validate_plan(plan, complete=True) == []


def test_session_count_is_explicit_and_independent_between_periods():
    first = make_plan(Period.SEPTEMBER_JUNE, CurriculumLoad(135, 2))
    second = make_plan(Period.OCTOBER_MAY, CurriculumLoad(135, 4))

    assert validate_plan(first) == validate_plan(second) == []
    assert curriculum_progress(first)[KEY] == CurriculumProgress(135, 2, 0)
    assert curriculum_progress(second)[KEY] == CurriculumProgress(135, 4, 0)
    assert curriculum_progress(first)[KEY].difference_minutes == -135
    assert curriculum_progress(Plan(period=first.period)) == {}


def test_report_uses_real_slots_and_counts_locks_once_per_group_and_subject():
    lock = Session("lock", Subject.MEDIO, GROUP, "ana", Slot(Day.MONDAY, 4))
    different_group = Session("other", Subject.MEDIO, "1.ºB", slot=Slot(Day.MONDAY, 1))
    sessions = (
        lock,
        different_group,
        Session("forty", Subject.MEDIO, GROUP, slot=Slot(Day.THURSDAY, 5)),
        Session("pending", Subject.MEDIO, GROUP),
        Session("meeting", Duty.MEETING, teacher="ana", slot=Slot(Day.TUESDAY, 4)),
        Session("invalid", Subject.MEDIO, GROUP, slot=Slot(Day.FRIDAY, 7)),
        Session("different-subject", Subject.EF, GROUP, slot=Slot(Day.TUESDAY, 3)),
    )
    plan = replace(
        make_plan(Period.OCTOBER_MAY, sessions=sessions),
        curriculum={KEY: CurriculumLoad(135, 3), ("1.ºB", Subject.MEDIO): CurriculumLoad(135, 2)},
        locked_sessions=(lock,),
    )

    report = curriculum_progress(plan)
    assert report[KEY] == CurriculumProgress(135, 3, 100)
    assert report["1.ºB", Subject.MEDIO] == CurriculumProgress(135, 2, 45)
    assert report[KEY].difference_minutes == -35


@pytest.mark.parametrize(
    ("load", "error"),
    [
        (CurriculumLoad(135, -1), "invalid_curriculum"),
        (CurriculumLoad(135, True), "invalid_curriculum"),
        (CurriculumLoad(135, 2.5), "invalid_curriculum"),
        (CurriculumLoad(135.0, 3), "invalid_curriculum"),
        (CurriculumLoad(-135, 3), "invalid_curriculum_minutes"),
        (CurriculumLoad(180, 3), "invalid_curriculum_minutes"),
    ],
)
def test_incoherent_curriculum(load, error):
    assert error in {issue.code for issue in validate_plan(make_plan(Period.OCTOBER_MAY, load))}


@pytest.mark.parametrize("key", [("7.ºA", Subject.MEDIO), (GROUP, Subject.LECTURA)])
def test_curriculum_entry_must_match_an_official_grade_and_subject(key):
    plan = replace(make_plan(Period.OCTOBER_MAY), curriculum={key: CurriculumLoad(90, 2)})
    assert "invalid_curriculum" in {issue.code for issue in validate_plan(plan)}


def test_configured_session_count_is_validated_separately_from_official_minutes():
    session = Session("one", Subject.MEDIO, GROUP, "ana", Slot(Day.MONDAY, 1))
    plan = make_plan(Period.OCTOBER_MAY, sessions=(session,))
    assert {issue.code for issue in validate_plan(plan, complete=True)} == {"missing_required_sessions"}
    extra = replace(session, id="two", slot=Slot(Day.TUESDAY, 1))
    plan = replace(plan, sessions=(session, extra), curriculum={KEY: CurriculumLoad(135, 1)})
    assert {issue.code for issue in validate_plan(plan)} == {"excess_curriculum_sessions"}


def test_legacy_session_only_entry_uses_official_minutes_without_changing_count():
    plan = make_plan(Period.OCTOBER_MAY, 4)
    assert validate_plan(plan) == []
    assert curriculum_progress(plan)[KEY] == CurriculumProgress(135, 4, 0)


@pytest.mark.parametrize("subject", [Subject.LENGUA, Subject.VALENCIANO, Subject.MATEMATICAS])
def test_consecutive_doubles_are_valid_before_optimization(subject):
    sessions = (
        Session("first", subject, GROUP, "ana", Slot(Day.MONDAY, 1)),
        Session("second", subject, GROUP, "ana", Slot(Day.MONDAY, 2)),
    )
    plan = Plan(
        Period.OCTOBER_MAY,
        teachers={"ana": replace(TEACHER, subjects=frozenset({subject}))},
        curriculum={(GROUP, subject): CurriculumLoad(225, 2)},
        sessions=sessions,
    )
    assert validate_plan(plan, complete=True) == []
