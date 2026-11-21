from dataclasses import replace

import pytest

from backend.app.rules import Day, Duty, Period, Plan, Role, Session, Slot, Subject, Teacher, teaching_slots
from backend.app.solver import SolveStatus, solve_plan
from backend.app.teacher_allocation import complete_teacher_allocation, permitted_locks, validate_allocation

A, B, C = "1.ºA", "1.ºB", "1.ºC"
EF = Subject.EF
GENERALIST = Teacher(courses=frozenset({1}), subjects=frozenset({EF}))
SPECIALIST = Teacher(courses=frozenset({1}), specialties=frozenset({EF}))


def plan(groups=(A, B)):
    return Plan(
        Period.SEPTEMBER_JUNE,
        teachers={"a": GENERALIST, "b": SPECIALIST},
        curriculum={(group, EF): 2 for group in groups},
    )


def committed(base, result):
    return replace(base, assigned_teachers={
        **base.assigned_teachers,
        **{(row.group, row.subject): frozenset({row.teacher}) for row in result.assignments},
    })


def test_completion_preserves_manual_and_existing_allocation_and_prefers_specialists():
    base = replace(plan((A, B, C)), assigned_teachers={(A, EF): frozenset({"a"}), (B, EF): frozenset({"a"})})
    result = complete_teacher_allocation(base)
    assert result.complete and result.optimal
    assert [(row.group, row.teacher) for row in result.assignments] == [(C, "b")]
    full = committed(base, result)
    assert not validate_allocation(full)
    solved = solve_plan(full, optimize=False)
    assert solved.status == SolveStatus.FEASIBLE
    assert {row.teacher for row in solved.assignments if row.group == A} == {"a"}


@pytest.mark.parametrize(
    ("teacher", "code"),
    [
        (replace(GENERALIST, enabled=False), "unavailable_preassigned_teacher"),
        (replace(GENERALIST, courses=frozenset({2})), "ineligible_preassigned_teacher"),
    ],
)
def test_invalid_manual_locks_are_reported_without_reassigning(teacher, code):
    base = replace(plan(), teachers={"a": teacher, "b": SPECIALIST},
                   assigned_teachers={(A, EF): frozenset({"a"})})
    assert {issue.code for issue in validate_allocation(base)} >= {code}
    result = complete_teacher_allocation(base)
    assert not result.assignments
    assert {issue.code for issue in result.diagnostics} >= {code}
    assert permitted_locks(base)["a"] == []


def test_tutoria_is_completed_with_the_groups_tutor():
    base = replace(plan(), tutors={A: "a"}, curriculum={(A, Subject.TUTORIA): 1})
    result = complete_teacher_allocation(base)
    assert [(row.subject, row.teacher) for row in result.assignments] == [(Subject.TUTORIA, "a")]
    assert not validate_allocation(committed(base, result))


def test_no_candidate_is_left_uncovered_and_other_relations_are_kept():
    base = replace(plan(), teachers={"a": replace(GENERALIST, enabled=False), "b": SPECIALIST},
                   curriculum={(A, EF): 2, ("2.ºA", EF): 2})
    result = complete_teacher_allocation(base)
    assert [(row.group, row.teacher) for row in result.assignments] == [(A, "b")]
    assert not result.complete
    assert "2.ºA" in result.uncovered[0].detail


def test_duties_and_blocked_slots_keep_overload_unassigned():
    base = replace(
        plan(), teachers={"a": replace(SPECIALIST, tiene_dictamen=True)},
        roles={"cargo": Role("a", 1, (Slot(Day.MONDAY, 3),))},
    )
    free = {Slot(Day.MONDAY, n) for n in range(1, 5)}
    blocks = tuple(Session(str(slot), Duty.BLOCK, teacher="a", slot=slot)
                   for slot in teaching_slots(base.period) if slot not in free)
    base = replace(base, sessions=blocks)
    result = complete_teacher_allocation(base)
    assert len(result.assignments) == len(result.uncovered) == 1
    assert not result.complete
    assert solve_plan(committed(replace(base, curriculum={
        (result.assignments[0].group, EF): 2,
    }), result), optimize=False).status == SolveStatus.FEASIBLE


def test_manual_lock_blocked_for_whole_period_stops_completion():
    base = replace(plan(), assigned_teachers={(A, EF): frozenset({"a"})})
    blocks = tuple(Session(str(slot), Duty.BLOCK, teacher="a", slot=slot)
                   for slot in teaching_slots(base.period))
    base = replace(base, sessions=blocks)
    assert not complete_teacher_allocation(base).assignments
    assert "no_available_placement" in {issue.code for issue in validate_allocation(base)}
