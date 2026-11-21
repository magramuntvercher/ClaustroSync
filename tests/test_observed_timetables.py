from dataclasses import replace

from backend.app.rules import GROUPS, Day, Period, Session, Slot, Subject
from backend.app.validation import validate_observed_timetables


def source_sessions():
    return tuple(Session(group, Subject.LENGUA, group, slot=Slot(Day.MONDAY, 1)) for group in GROUPS)


def test_consistent_source_timetables_can_be_compared_in_both_periods():
    for period in Period:
        assert validate_observed_timetables(period, source_sessions()) == []


def test_parallel_mismatch_reports_each_group_and_period():
    extra = Session("extra", Subject.EF, "3.ºB", slot=Slot(Day.FRIDAY, 5))
    sessions = (*source_sessions(), extra)
    issues = validate_observed_timetables(Period.OCTOBER_MAY, sessions)
    assert [(issue.code, issue.detail) for issue in issues] == [
        ("parallel_session_mismatch", "Octubre/Mayo, EF: 3.ºA=0, 3.ºB=1, 3.ºC=0"),
    ]
    short_issues = validate_observed_timetables(Period.SEPTEMBER_JUNE, sessions)
    assert [issue.code for issue in short_issues] == ["invalid_observed_session"]


def test_missing_group_is_not_treated_as_zero_sessions():
    sessions = tuple(session for session in source_sessions() if session.group != "1.ºC")
    issues = validate_observed_timetables(Period.OCTOBER_MAY, sessions)
    assert [(issue.code, issue.detail) for issue in issues] == [
        ("missing_observed_group", "Octubre/Mayo: falta el horario de 1.ºC"),
    ]


def test_duplicate_slot_is_reported_without_inflating_counts():
    sessions = source_sessions()
    overlap = replace(sessions[0], id="duplicate", activity=Subject.EF)
    issues = validate_observed_timetables(Period.OCTOBER_MAY, (*sessions, overlap))
    assert [issue.code for issue in issues] == ["duplicate_observed_slot"]
