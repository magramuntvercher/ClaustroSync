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


@pytest.mark.parametrize("subject", [Subject.TUTORIA, Subject.LENGUA, Subject.MATEMATICAS])
def test_proposal_assigns_core_subjects_to_the_group_tutor(subject):
    base = replace(plan(), tutors={A: "a"}, curriculum={(A, subject): 1},
                   teachers={"a": GENERALIST, "b": replace(GENERALIST, subjects=frozenset({subject}))})
    result = complete_teacher_allocation(base, prefer_tutors=True)
    assert [(row.subject, row.teacher) for row in result.assignments] == [(subject, "a")]
    assert result.equivalent == ()
    assert not validate_allocation(committed(base, result))


@pytest.mark.parametrize("subject", [Subject.LENGUA, Subject.MATEMATICAS])
def test_proposal_respects_explicit_core_subject_lock_and_leaves_missing_tutor_unassigned(subject):
    base = replace(plan(), tutors={A: "a"}, curriculum={(A, subject): 1},
                   teachers={"a": replace(GENERALIST, enabled=False),
                             "b": replace(GENERALIST, subjects=frozenset({subject}))})
    missing = complete_teacher_allocation(base, prefer_tutors=True)
    assert not missing.assignments
    assert len(missing.uncovered) == 1
    asserted = replace(base, assigned_teachers={(A, subject): frozenset({"b"})})
    locked = complete_teacher_allocation(asserted, prefer_tutors=True)
    assert locked.complete and not locked.assignments and not locked.diagnostics


def test_equivalent_options_are_only_reported_at_the_same_preference_and_load():
    base = replace(plan((A,)), teachers={"a": SPECIALIST, "b": SPECIALIST,
                                       "general": GENERALIST,
                                       "disabled": replace(SPECIALIST, enabled=False),
                                       "other_course": replace(SPECIALIST, courses=frozenset({2}))})
    result = complete_teacher_allocation(base, prefer_tutors=True)
    assert result.complete and result.optimal
    [selected] = result.assignments
    [other] = result.equivalent
    assert {selected.teacher, other.teacher} == {"a", "b"}
    assert set(permitted_locks(base)["other_course"]) == set()


def test_partial_cover_of_real_curriculum_survives_an_exhausted_search_budget():
    from backend.app.curriculum_config import curriculum_for_period, load_weekly_sessions
    from backend.app.rules import GROUPS
    from backend.app.teacher_allocation import positive_relations
    from backend.app.validation import validate_plan

    period = Period.OCTOBER_MAY
    curriculum = curriculum_for_period(load_weekly_sessions(), period)
    staff = {
        "ana": Teacher(courses=frozenset({1}), specialties=frozenset({EF})),
        "bea": Teacher(courses=frozenset({1, 2}), specialties=frozenset({Subject.INGLES})),
        "carla": Teacher(courses=frozenset({2}), specialties=frozenset({EF, Subject.MUSICA})),
        "tutor": Teacher(courses=frozenset({1}), subjects=frozenset({Subject.MEDIO})),
    }
    manual = {(A, EF): frozenset({"ana"}), (B, Subject.INGLES): frozenset({"bea"})}
    original = Plan(period, teachers=staff, tutors={A: "tutor"}, curriculum=curriculum,
                    assigned_teachers=manual)
    pending = positive_relations(original) - manual.keys()
    assert len(GROUPS) == 18 and len(positive_relations(original)) == 186
    result = complete_teacher_allocation(original, seconds=0, prefer_tutors=True)
    assert result.status == "partial" and result.timed_out
    assert result.assignments and not result.diagnostics
    assert len(result.uncovered) == len(pending) - len(result.assignments)
    assert all((row.group, row.subject) in pending for row in result.assignments)
    allocation = committed(original, result)
    assert all(allocation.assigned_teachers[key] == teacher for key, teacher in manual.items())
    covered = replace(allocation, curriculum={
        key: original.curriculum[key] for key in allocation.assigned_teachers
    })
    solved = solve_plan(covered, optimize=False)
    assert solved.status == SolveStatus.FEASIBLE
    assert not validate_plan(replace(covered, sessions=solved.assignments), complete=True)


@pytest.mark.parametrize(
    ("teachers", "subject", "options", "expected"),
    [
        ({"a": replace(GENERALIST, enabled=False)}, EF, {}, "no_enabled_teacher"),
        ({"a": replace(SPECIALIST, courses=frozenset({2}))}, EF, {}, "no_teacher_for_course"),
        ({"a": Teacher(courses=frozenset({1}))}, EF, {}, "no_teacher_for_subject"),
        ({"a": GENERALIST}, Subject.TUTORIA, {}, "missing_allocation_tutor"),
        (
            {"a": GENERALIST}, EF,
            {"sessions": tuple(Session(str(slot), Duty.BLOCK, teacher="a", slot=slot)
                               for slot in teaching_slots(Period.SEPTEMBER_JUNE))},
            "allocation_fixed_conflict",
        ),
    ],
)
def test_uncovered_diagnostics_are_specific(teachers, subject, options, expected):
    base = Plan(Period.SEPTEMBER_JUNE, teachers=teachers, curriculum={(A, subject): 1}, **options)
    result = complete_teacher_allocation(base, seconds=0)
    assert [issue.code for issue in result.uncovered] == [expected]


def test_uncovered_relation_explains_load_exhaustion():
    base = replace(plan(), teachers={"a": SPECIALIST}, curriculum={(A, EF): 2, (B, EF): 2})
    free = {Slot(Day.MONDAY, 1), Slot(Day.MONDAY, 2), Slot(Day.TUESDAY, 1)}
    blocks = tuple(Session(str(slot), Duty.BLOCK, teacher="a", slot=slot)
                   for slot in teaching_slots(base.period) if slot not in free)
    outcome = complete_teacher_allocation(replace(base, sessions=blocks), seconds=0)
    assert len(outcome.assignments) == 1
    assert [issue.code for issue in outcome.uncovered] == ["allocation_overload"]
