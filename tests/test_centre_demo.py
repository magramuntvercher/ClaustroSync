"""Regression coverage for the full-size centre demonstration and its independent audit."""

from dataclasses import replace

import pytest

from backend.app.rules import GROUPS, SPECIALIST_SUBJECTS, Duty, Period
from backend.app.solver import SolveStatus, solve_plan
from examples.centre_demo import audit_timetable, demonstration_plan


@pytest.fixture(scope="module", params=list(Period))
def centre_timetable(request):
    plan = demonstration_plan(request.param)
    result = solve_plan(plan, time_limit_seconds=20, optimize=False)
    assert result.status == SolveStatus.FEASIBLE, (result.diagnostics, result.warnings)
    return plan, result


def test_full_centre_timetable_passes_independent_audit(centre_timetable):
    plan, result = centre_timetable
    expected_per_group = 20 if plan.period == Period.SEPTEMBER_JUNE else 30
    assert set(plan.tutors) == set(GROUPS)
    assert len(set(plan.tutors.values())) == 18
    assert sum(load.sessions_required for load in plan.curriculum.values()) == 18 * expected_per_group
    assert SPECIALIST_SUBJECTS <= set().union(*(teacher.specialties for teacher in plan.teachers.values()))
    assert sum(bool(plan.teachers[tutor].specialties) for tutor in plan.tutors.values()) >= 2
    assert len(plan.locked_sessions) >= 3
    assert sum(session.activity == Duty.BLOCK for session in plan.sessions) >= 3
    audit_timetable(plan, result)


def test_independent_audit_detects_a_disabled_teacher_in_the_output(centre_timetable):
    plan, result = centre_timetable
    first, *others = result.assignments
    corrupted = replace(result, assignments=(replace(first, teacher="baja"), *others))
    with pytest.raises(ValueError, match="docente no habilitado"):
        audit_timetable(plan, corrupted)


def test_independent_audit_detects_wrong_quality_metrics(centre_timetable):
    plan, result = centre_timetable
    corrupted_metrics = replace(
        result.metrics, official_minutes_deviation=result.metrics.official_minutes_deviation + 1,
    )
    with pytest.raises(ValueError, match="métricas discrepantes"):
        audit_timetable(plan, replace(result, metrics=corrupted_metrics))
