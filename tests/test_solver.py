from dataclasses import replace

import pytest
from ortools.sat.python import cp_model

import backend.app.solver as engine
from backend.app.rules import Day, Duty, Period, Plan, Role, Session, Slot, Subject, Teacher, teaching_slots
from backend.app.solver import SolveStatus, solve_plan
from backend.app.validation import validate_plan

A, B, C = "1.ºA", "1.ºB", "1.ºC"
S1, S2, S3, S4, S5 = (Slot(Day.MONDAY, n) for n in range(1, 6))
TEACHER = Teacher(courses=frozenset({1, 3}), subjects=frozenset(Subject))


def plan_for(subject=Subject.LENGUA, count=1, *, period=Period.OCTOBER_MAY):
    return Plan(period, teachers={"ana": TEACHER}, curriculum={(A, subject): count})


def lesson(name, subject=Subject.LENGUA, group=A, teacher="ana", slot=S1):
    return Session(name, subject, group, teacher, slot)


def solve_ok(plan, **kwargs):
    result = solve_plan(plan, workers=1, **kwargs)
    assert result.status in (SolveStatus.OPTIMAL, SolveStatus.FEASIBLE), result
    assert result.requested_sessions == result.placed_sessions == len(result.assignments)
    assert not validate_plan(replace(plan, sessions=result.assignments), complete=True)
    return result


@pytest.mark.parametrize("period", list(Period))
def test_minimal_timetable_uses_the_requested_calendar(period):
    plan = plan_for(period=period)
    result = solve_ok(plan)
    assert result.status == SolveStatus.OPTIMAL
    assert result.placed_sessions == 1
    assert result.assignments[0].teacher == "ana"
    assert teaching_slots(period)[result.assignments[0].slot].minutes == 60


@pytest.mark.parametrize(
    ("other", "diagnostic"),
    [(lesson("other", group=B), "teacher_overlap"), (lesson("other", teacher="bea"), "group_overlap")],
)
def test_fixed_conflict_is_rejected_before_cp_sat(monkeypatch, other, diagnostic):
    def unexpected(*args):
        pytest.fail("CP-SAT must not run for invalid input")

    monkeypatch.setattr(engine, "_run", unexpected)
    plan = replace(plan_for(), teachers={"ana": TEACHER, "bea": TEACHER}, sessions=(lesson("first"), other))
    result = solve_plan(plan)
    assert result.status == SolveStatus.INFEASIBLE
    assert diagnostic in {issue.code for issue in result.diagnostics}


def test_cp_sat_reports_conflicting_demands_for_a_joint_teacher_shortage():
    plan = Plan(
        Period.OCTOBER_MAY, teachers={"ana": TEACHER, "bea": TEACHER},
        sessions=tuple(lesson(group, group=group, teacher=None) for group in (A, B, C)),
    )
    result = solve_plan(plan, workers=1)
    assert result.status == SolveStatus.INFEASIBLE
    assert result.diagnostics and all(issue.code == "conflicting_demand" for issue in result.diagnostics)


def test_disabled_teacher_is_excluded_and_only_permitted_teachers_are_considered():
    plan = replace(plan_for(), teachers={"ana": replace(TEACHER, enabled=False), "bea": TEACHER, "c": TEACHER})
    allowed = replace(plan, assigned_teachers={(A, Subject.LENGUA): frozenset({"bea"})})
    assert solve_ok(allowed).assignments[0].teacher == "bea"
    disabled = replace(plan, assigned_teachers={(A, Subject.LENGUA): frozenset({"ana"})})
    assert "unavailable_preassigned_teacher" in {issue.code for issue in solve_plan(disabled).diagnostics}


def test_tutoria_uses_own_tutor_and_preserves_manual_exception():
    plan = replace(plan_for(Subject.TUTORIA), teachers={"ana": TEACHER, "bea": TEACHER}, tutors={A: "ana"})
    result = solve_ok(plan)
    assert next(session for session in result.assignments if session.activity == Subject.TUTORIA).teacher == "ana"
    assert {session.activity for session in result.assignments} == {Subject.TUTORIA, Duty.MATERIAL, Duty.PARENTS}
    assert result.metrics.tutors_without_hour == 0
    lock = replace(lesson("override", Subject.TUTORIA, teacher="bea"), manual_exception=True)
    assert lock in solve_ok(replace(plan, locked_sessions=(lock,))).assignments


@pytest.mark.parametrize("subject", [Subject.LENGUA, Subject.MATEMATICAS])
def test_tutor_cannot_teach_other_groups_without_explicit_exception(subject):
    plan = replace(plan_for(subject), tutors={B: "ana"})
    assert "no_available_placement" in {issue.code for issue in solve_plan(plan).diagnostics}
    session = replace(lesson("exception", subject), manual_exception=True)
    assert session in solve_ok(replace(plan, locked_sessions=(session,))).assignments


def test_specialist_is_selected_when_higher_levels_tie():
    subject = Subject.INGLES
    plan = replace(plan_for(subject), teachers={
        "ana": TEACHER,
        "bea": Teacher(courses=frozenset({1}), specialties=frozenset({subject})),
    })
    result = solve_ok(plan)
    assert result.assignments[0].teacher == "bea"
    assert result.metrics.non_specialist_assignments == 0


def test_unique_locked_teacher_is_reused_for_the_rest_of_the_relation():
    lock = lesson("manual")
    plan = replace(plan_for(count=3), teachers={"ana": TEACHER, "bea": TEACHER}, locked_sessions=(lock,))
    result = solve_ok(plan)
    assert lock in result.assignments
    assert {session.teacher for session in result.assignments} == {"ana"}


def test_dictamen_meeting_and_role_fixed_slots_are_respected():
    meeting = Session("meeting", Duty.MEETING, teacher="ana", slot=S1)
    duty = Session("role", Duty.ROLE, teacher="ana", role="coordination")
    plan = replace(
        plan_for(), teachers={"ana": replace(TEACHER, tiene_dictamen=True)},
        roles={"coordination": Role("ana", 2, (S4,))}, sessions=(meeting, duty),
    )
    result = solve_ok(plan)
    assert meeting in result.assignments
    role_slots = {session.slot for session in result.assignments if session.activity == Duty.ROLE}
    assert S4 in role_slots and len(role_slots) == 2
    dictamen = next(session for session in result.assignments if session.activity == Duty.DICTAMEN)
    assert teaching_slots(plan.period)[dictamen.slot].minutes == 60
    assert dictamen.slot not in {S1, *role_slots}


@pytest.mark.parametrize(
    ("numbers", "expected"),
    [((1, 3, 5), "daily_subject_limit"), ((5, 6, 7), "three_consecutive")],
)
def test_three_daily_or_consecutive_sessions_are_rejected(numbers, expected):
    sessions = tuple(lesson(str(number), slot=Slot(Day.THURSDAY, number)) for number in numbers)
    result = solve_plan(replace(plan_for(count=3), sessions=sessions))
    assert expected in {issue.code for issue in result.diagnostics}


def test_solver_distributes_days_and_balances_morning_afternoon():
    result = solve_ok(plan_for(count=4))
    assert len({session.slot.day for session in result.assignments}) == 4
    assert result.metrics.afternoon_only_subjects == 0
    assert result.metrics.morning_afternoon_imbalance == 0


def test_afternoon_concentration_is_avoided_before_general_balance():
    result = solve_ok(plan_for(count=2))
    assert result.metrics.afternoon_only_subjects == 0
    assert result.metrics.morning_afternoon_imbalance == 0
    assert sum(session.slot.day != Day.FRIDAY and session.slot.number >= 5 for session in result.assignments) == 1


def test_parallel_gap_uses_actual_minutes_and_honors_target():
    subject = Subject.INGLES
    fixed = lesson("a45", subject)
    plan = replace(plan_for(subject), teachers={"ana": TEACHER, "bea": TEACHER, "ce": TEACHER},
                   curriculum={(group, subject): 1 for group in (A, B, C)}, sessions=(fixed,))
    result = solve_ok(plan)
    assert result.metrics.max_parallel_gap_minutes == 15
    assert result.score[1] == 0


@pytest.mark.parametrize(
    ("subject", "metric"),
    [(Subject.LENGUA, "language_doubles"), (Subject.VALENCIANO, "language_doubles"),
     (Subject.MATEMATICAS, "math_doubles")],
)
def test_doubles_are_penalized_but_remain_feasible(subject, metric):
    plan = plan_for(subject, count=2)
    blocks = tuple(Session(str(slot), Duty.BLOCK, group=A, slot=slot)
                   for slot in teaching_slots(plan.period) if slot not in {S1, S2, S3})
    result = solve_ok(replace(plan, sessions=blocks))
    assert getattr(result.metrics, metric) == 0
    forced = (*blocks, lesson("a", subject), lesson("b", subject, slot=S2))
    result = solve_ok(replace(plan, sessions=forced))
    assert getattr(result.metrics, metric) == 1


def test_pe_after_recess_is_avoided_from_third_grade():
    plan = replace(plan_for(Subject.EF, period=Period.SEPTEMBER_JUNE), curriculum={("3.ºA", Subject.EF): 1})
    result = solve_ok(plan)
    assert result.metrics.pe_after_recess == 0
    assert result.assignments[0].slot.number == 4


def test_substitution_coverage_breaks_ties_without_dropping_curriculum():
    subject = Subject.LENGUA
    plan = replace(
        plan_for(subject, period=Period.SEPTEMBER_JUNE),
        teachers={"ana": TEACHER, "bea": TEACHER},
        curriculum={(A, subject): 1, (B, subject): 1},
        assigned_teachers={(A, subject): frozenset({"ana"}), (B, subject): frozenset({"bea"})},
    )
    assert solve_ok(plan).metrics.slots_without_substitute == 0


def test_optimization_timeout_returns_the_feasible_incumbent(monkeypatch):
    original = engine._run
    calls = 0

    def run(model, seconds, workers):
        nonlocal calls
        calls += 1
        if calls == 1:
            assert not model.has_objective()
            return original(model, seconds, workers)
        assert model.has_objective()
        return cp_model.CpSolver(), cp_model.UNKNOWN

    monkeypatch.setattr(engine, "_run", run)
    result = solve_ok(plan_for())
    assert calls == 2
    assert result.status == SolveStatus.FEASIBLE
    assert result.warnings[0].code == "optimization_timeout"
    assert result.placed_sessions == 1


def test_no_time_to_find_a_solution_is_unknown_not_infeasible():
    result = solve_plan(plan_for(), time_limit_seconds=0)
    assert result.status == SolveStatus.UNKNOWN
    assert not result.assignments
    assert [issue.code for issue in result.diagnostics] == ["feasibility_unproven"]


def test_official_minutes_precede_avoidance_of_afternoon_concentration():
    plan = plan_for(count=2)
    monday_afternoon, tuesday_afternoon = S5, Slot(Day.TUESDAY, 5)
    allowed = {S1, monday_afternoon, tuesday_afternoon}
    blocks = tuple(Session(str(slot), Duty.BLOCK, group=A, slot=slot)
                   for slot in teaching_slots(plan.period) if slot not in allowed)
    result = solve_ok(replace(plan, sessions=blocks))
    assert {session.slot for session in result.assignments if session.activity == Subject.LENGUA} == {
        monday_afternoon, tuesday_afternoon,
    }
    assert result.metrics.afternoon_only_subjects == 1
    assert result.metrics.official_minutes_deviation == 105


def test_fixed_role_collision_with_flexible_session_is_caught_before_search(monkeypatch):
    def unexpected(*args):
        pytest.fail("CP-SAT must not run for an incompatible fixed role")

    monkeypatch.setattr(engine, "_run", unexpected)
    plan = replace(
        plan_for(), roles={"coordination": Role("ana", 1, (S4,))},
        sessions=(
            Session("pending", Duty.ROLE, teacher="ana", role="coordination"),
            Session("meeting", Duty.MEETING, teacher="ana", slot=S4),
        ),
    )
    assert "fixed_role_conflict" in {issue.code for issue in solve_plan(plan).diagnostics}


def test_impossible_dictamen_reports_the_teacher_and_sixty_minute_requirement():
    period = Period.SEPTEMBER_JUNE
    sessions = tuple(Session(str(slot), Duty.BLOCK, teacher="ana", slot=slot)
                     for slot, interval in teaching_slots(period).items() if interval.minutes == 60)
    plan = Plan(period, teachers={"ana": Teacher(tiene_dictamen=True)}, sessions=sessions)
    result = solve_plan(plan)
    assert result.status == SolveStatus.INFEASIBLE
    assert any(
        issue.code == "no_available_placement"
        and all(text in issue.detail for text in ("ana", "Dictamen", "60 minutos"))
        for issue in result.diagnostics
    )


def test_course_restrictions_filter_teachers_without_excluding_an_eligible_one():
    plan = replace(plan_for(), teachers={
        "other_grade": replace(TEACHER, courses=frozenset({2})),
        "ana": TEACHER,
    })
    assert solve_ok(plan).assignments[0].teacher == "ana"
