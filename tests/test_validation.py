from dataclasses import replace
from datetime import time

import pytest

from backend.app.rules import (
    GROUPS,
    Day,
    Duty,
    Period,
    Plan,
    Role,
    Session,
    Slot,
    Subject,
    Teacher,
    teaching_slots,
)
from backend.app.validation import validate_plan

A, B = "1.ºA", "1.ºB"
S1, S2, S3, S4, S5 = (Slot(Day.MONDAY, number) for number in range(1, 6))
EXPERT = Teacher(
    courses=frozenset({1}),
    subjects=frozenset(Subject),
    specialties=frozenset({Subject.INGLES}),
)


def lesson(id="class", *, subject=Subject.LENGUA, group=A, teacher="ana", slot=S1, **kwargs):
    return Session(id, subject, group, teacher, slot, **kwargs)


def duty(id, activity, *, teacher="ana", slot=S1, **kwargs):
    return Session(id, activity, teacher=teacher, slot=slot, **kwargs)


def school(*sessions, **kwargs):
    return Plan(
        Period.OCTOBER_MAY,
        teachers={"ana": EXPERT, "bea": EXPERT, "absent": Teacher(enabled=False)},
        sessions=sessions,
        **kwargs,
    )


def with_dictamen(plan, teacher="ana"):
    return replace(plan, teachers={
        **plan.teachers, teacher: replace(plan.teachers[teacher], tiene_dictamen=True)
    })


def codes(plan, *, complete=False):
    return {issue.code for issue in validate_plan(plan, complete=complete)}


def test_groups_subjects_and_period_calendars():
    assert len(GROUPS) == 18
    assert set(GROUPS) == {f"{grade}.º{letter}" for grade in range(1, 7) for letter in "ABC"}
    assert len(Subject) == 13
    short = teaching_slots(Period.SEPTEMBER_JUNE)
    long = teaching_slots(Period.OCTOBER_MAY)
    assert [sum(slot.day == day for slot in short) for day in Day] == [4] * 5
    assert [sum(slot.day == day for slot in long) for day in Day] == [6, 6, 6, 7, 5]
    assert [short[slot].minutes for slot in (S1, S2, S3, S4)] == [45, 45, 60, 60]
    assert [long[slot].minutes for slot in (S1, S2, S3, S4, S5)] == [45, 45, 45, 60, 60]
    assert long[Slot(Day.THURSDAY, 7)].minutes == 40
    assert long[Slot(Day.FRIDAY, 5)].end == time(13, 15)
    assert long[S2].end == time(10, 15)
    assert long[S3].start == time(10, 45)


@pytest.mark.parametrize(
    ("other", "error"),
    [
        (lesson("other", group=B), "teacher_overlap"),
        (lesson("other", teacher="bea"), "group_overlap"),
    ],
)
def test_resource_overlap(other, error):
    assert error in codes(school(lesson(), other))
    assert not codes(school(lesson(), replace(other, slot=S2)))


@pytest.mark.parametrize("activity", [Subject.LENGUA, Duty.SUBSTITUTE, Duty.MEETING])
def test_disabled_teacher_cannot_participate(activity):
    session = Session("activity", activity, A if activity in Subject else None, "absent", S1)
    assert "unavailable_teacher" in codes(school(session))
    assert not codes(school(replace(session, teacher="ana")))


def test_disabled_teacher_is_excluded_from_auto_assignment():
    curriculum = {(A, Subject.LENGUA): 1}
    plan = replace(school(curriculum=curriculum), teachers={"ana": replace(EXPERT, enabled=False)})
    assert "no_available_placement" in codes(plan)
    assert not codes(replace(plan, teachers={"ana": EXPERT}))


def test_locked_assignments_are_reserved_and_must_be_preserved():
    lock = lesson()
    plan = school(locked_sessions=(lock,))
    assert not codes(plan)
    assert "missing_lock" in codes(plan, complete=True)
    assert not codes(replace(plan, sessions=(lock,)), complete=True)
    assert "changed_lock" in codes(replace(plan, sessions=(replace(lock, slot=S2),)))
    assert "teacher_overlap" in codes(replace(plan, sessions=(lesson("other", group=B),)))
    assert "unavailable_teacher" in codes(replace(plan, locked_sessions=(replace(lock, teacher="absent"),)))


def test_tutoria_requires_own_tutor_or_explicit_manual_exception():
    session = lesson(subject=Subject.TUTORIA, teacher="bea")
    plan = school(session, tutors={A: "ana"})
    assert "ineligible_teacher" in codes(plan)
    assert not codes(replace(plan, sessions=(replace(session, teacher="ana"),)))
    assert not codes(replace(plan, sessions=(replace(session, manual_exception=True),)))


@pytest.mark.parametrize("subject", [Subject.LENGUA, Subject.MATEMATICAS])
def test_tutor_can_teach_own_group_but_needs_exception_for_other_groups(subject):
    session = lesson(subject=subject)
    plan = school(session, tutors={A: "ana"})
    assert not codes(plan)
    other = replace(session, group=B)
    assert "ineligible_teacher" in codes(replace(plan, sessions=(other,)))
    assert not codes(replace(plan, sessions=(replace(other, manual_exception=True),)))


def test_no_three_consecutive_sessions_of_the_same_subject():
    day = Day.THURSDAY
    sessions = tuple(lesson(str(i), slot=Slot(day, i)) for i in (5, 6, 7))
    assert "three_consecutive" in codes(school(*sessions))
    assert not codes(school(*sessions[:2]))
    assert not codes(school(*sessions[:2], replace(sessions[2], activity=Subject.VALENCIANO)))


def test_required_curriculum_is_checked_per_group_and_subject():
    plan = school(lesson(), curriculum={(A, Subject.LENGUA): 2})
    assert not codes(plan)
    assert "missing_required_sessions" in codes(plan, complete=True)
    assert not codes(replace(plan, sessions=(lesson(), lesson("second", slot=S2))), complete=True)
    assert "missing_required_sessions" in codes(
        replace(plan, sessions=(lesson(), lesson("wrong-group", group=B, slot=S2))), complete=True
    )


def test_impossible_curriculum_is_detected_before_scheduling():
    assert {"group_capacity", "teacher_capacity"} <= codes(school(
        curriculum={(A, Subject.LENGUA): 32},
        assigned_teachers={(A, Subject.LENGUA): frozenset({"ana"})},
    ))


@pytest.mark.parametrize("activity", [Duty.MEETING, Duty.BLOCK])
def test_fixed_reservations_are_checked(activity):
    reservation = duty("fixed", activity)
    assert "teacher_overlap" in codes(school(lesson(), reservation))
    assert not codes(school(lesson(), replace(reservation, slot=S2)))
    assert "invalid_reservation" in codes(school(replace(reservation, slot=None)))


def test_fixed_group_block_and_preselected_slot_with_teacher_pending():
    session = lesson(teacher=None)
    assert not codes(school(session))
    assert "incomplete_session" in codes(school(session), complete=True)
    block = Session("blocked", Duty.BLOCK, group=A, slot=S1)
    assert "group_overlap" in codes(school(session, block))


@pytest.mark.parametrize("slot", [S3, Slot(Day.THURSDAY, 5), Slot(Day.FRIDAY, 5)])
def test_60_minute_activity_requires_exact_duration(slot):
    assert "duration" in codes(school(lesson(slot=slot, requires_60_minutes=True)))
    assert not codes(school(lesson(slot=S4, requires_60_minutes=True)))


def test_period_specific_slots_and_duration():
    session = lesson(slot=S3, requires_60_minutes=True)
    assert not codes(replace(school(session), period=Period.SEPTEMBER_JUNE))
    assert "invalid_slot" in codes(replace(school(lesson(slot=S5)), period=Period.SEPTEMBER_JUNE))


def test_tutor_has_material_and_parent_attention():
    material = duty("material", Duty.MATERIAL)
    parents = duty("parents", Duty.PARENTS, slot=S2)
    plan = school(material, parents, tutors={A: "ana"})
    assert not codes(plan, complete=True)
    assert "missing_required_sessions" in codes(replace(plan, sessions=(material,)), complete=True)
    assert "excess_duty_sessions" in codes(replace(
        plan, sessions=(material, parents, replace(material, id="extra", slot=S3))
    ))


def test_dictamen_is_required_and_lasts_60_minutes():
    session = duty("dictamen", Duty.DICTAMEN, slot=S4)
    plan = with_dictamen(school(session))
    assert not codes(plan, complete=True)
    assert "missing_required_sessions" in codes(replace(plan, sessions=()), complete=True)
    assert "duration" in codes(replace(plan, sessions=(replace(session, slot=S3),)))


def test_specialist_material_is_individually_configurable():
    session = duty("material", Duty.MATERIAL)
    plan = school(session)
    assert "unconfigured_duty" in codes(plan)
    configured = replace(plan, teachers={"ana": replace(EXPERT, specialist_material=True)})
    assert not codes(configured, complete=True)
    assert "missing_required_sessions" in codes(replace(configured, sessions=()), complete=True)


def test_role_total_fixed_slots_and_teacher_are_configurable_by_period():
    fixed = duty("role-1", Duty.ROLE, slot=S4, role="coordination")
    flexible = replace(fixed, id="role-2", slot=S5)
    plan = school(fixed, flexible, roles={"coordination": Role("ana", 2, (S4,))})
    assert not codes(plan, complete=True)
    assert "missing_fixed_role" in codes(replace(plan, sessions=(flexible,)), complete=True)
    assert "invalid_role" in codes(replace(plan, roles={"coordination": Role("ana", 0, (S4,))}))
    assert "unconfigured_duty" in codes(replace(
        plan, sessions=(fixed, replace(flexible, teacher="bea"))
    ))
    assert "teacher_overlap" in codes(replace(plan, sessions=(lesson(slot=S4),)))
    assert not codes(replace(plan, sessions=(replace(fixed, slot=None), flexible)))
    short = replace(
        plan, period=Period.SEPTEMBER_JUNE, sessions=(fixed,),
        roles={"coordination": Role("ana", 1, (S4,))},
    )
    assert not codes(short, complete=True)


def test_specialist_subject_requires_specialty_authorization_or_exception():
    session = lesson(subject=Subject.INGLES)
    plan = school(session)
    assert not codes(plan)
    unconfigured = replace(plan, teachers={"ana": Teacher(courses=frozenset({1}))})
    assert "ineligible_teacher" in codes(unconfigured)
    authorized = replace(unconfigured, teachers={
        "ana": Teacher(courses=frozenset({1}), subjects=frozenset({Subject.INGLES}))
    })
    assert not codes(authorized)
    assert not codes(replace(unconfigured, sessions=(replace(session, manual_exception=True),)))


def test_preassigned_unique_teacher_stays_assigned():
    session = lesson()
    plan = school(session, assigned_teachers={(A, Subject.LENGUA): frozenset({"bea"})})
    assert "ineligible_teacher" in codes(plan)
    assert not codes(replace(plan, sessions=(replace(session, teacher="bea"),)))


def test_manual_exception_cannot_enable_disabled_teacher():
    session = lesson(teacher="absent", manual_exception=True)
    assert "unavailable_teacher" in codes(school(session))


def test_pending_session_cannot_exceed_the_daily_limit():
    day = Day.THURSDAY
    five, six, seven = (Slot(day, number) for number in (5, 6, 7))
    first, second = lesson("first", slot=five), lesson("second", slot=six)
    pending = lesson("pending", slot=None)
    blocks = tuple(
        Session(f"block-{slot}", Duty.BLOCK, group=A, slot=slot)
        for slot in teaching_slots(Period.OCTOBER_MAY) if slot not in {five, six, seven}
    )
    assert "no_available_placement" in codes(school(first, second, pending, *blocks))
    assert not codes(school(first, replace(second, activity=Subject.VALENCIANO), pending, *blocks))


def test_unplaced_dictamen_needs_an_available_60_minute_slot():
    blocks = tuple(
        duty(str(slot), Duty.BLOCK, slot=slot)
        for slot, interval in teaching_slots(Period.OCTOBER_MAY).items() if interval.minutes == 60
    )
    assert "no_available_placement" in codes(with_dictamen(school(*blocks)))
    assert not codes(with_dictamen(school(*blocks[1:])))


def test_tutor_and_specialist_has_exactly_one_material_even_if_option_is_enabled():
    material = duty("material", Duty.MATERIAL)
    parents = duty("parents", Duty.PARENTS, slot=S2)
    plan = replace(
        school(material, parents, tutors={A: "ana"}),
        teachers={"ana": replace(EXPERT, specialist_material=True)},
    )
    assert not codes(plan, complete=True)
    extra_material = replace(material, id="specialist-material", slot=S3)
    assert "excess_duty_sessions" in codes(
        replace(plan, sessions=(*plan.sessions, extra_material)), complete=True
    )


def test_patios_and_lunch_break_consecutive_runs_but_not_the_daily_limit():
    plan = school(lesson("before-patio", slot=S2), lesson("after-patio", slot=S3))
    assert not codes(plan)

    plan = school(lesson("morning", slot=S4), lesson("afternoon", slot=S5))
    assert not codes(plan)

    for slots in ((S1, S2, S3), (S3, S4, S5)):
        sessions = tuple(lesson(f"lesson-{i}", slot=slot) for i, slot in enumerate(slots))
        assert codes(school(*sessions)) == {"daily_subject_limit"}


def test_daily_limit_is_independent_by_day_group_and_subject():
    plan = school(
        lesson("first"),
        lesson("second", slot=S3),
        lesson("different-day", slot=Slot(Day.TUESDAY, 1)),
        lesson("different-group", group=B, slot=S4),
        lesson("different-subject", subject=Subject.MATEMATICAS, slot=S5),
    )
    assert not codes(plan)


@pytest.mark.parametrize("count", [10, 11])
def test_daily_limit_also_bounds_unplaced_curriculum(count):
    errors = codes(school(curriculum={(A, Subject.LENGUA): count}))
    assert ("daily_subject_capacity" in errors) == (count == 11)


def test_teacher_can_tutor_at_most_one_group():
    assert not codes(school(tutors={A: "ana", B: "bea"}))
    assert "multiple_tutor_groups" in codes(school(tutors={A: "ana", B: "ana"}))


def test_dictamen_is_individual_and_distinct_from_tutor_duties():
    material = duty("material", Duty.MATERIAL)
    parents = duty("parents", Duty.PARENTS, slot=S2)
    dictamen = duty("dictamen", Duty.DICTAMEN, slot=S4)
    plan = school(material, parents, dictamen, tutors={A: "ana"})
    assert "unconfigured_duty" in codes(plan, complete=True)
    configured = with_dictamen(plan)
    assert not codes(configured, complete=True)
    duplicate = replace(dictamen, id="extra-dictamen", slot=S5)
    assert "excess_duty_sessions" in codes(
        replace(configured, sessions=(*configured.sessions, duplicate)), complete=True
    )
    assert not codes(with_dictamen(school(), "absent"), complete=True)


def test_disabled_locked_teacher_has_actionable_error_and_keeps_lock():
    lock = lesson(teacher="absent")
    plan = school(locked_sessions=(lock,))
    issues = {issue.code: issue.detail for issue in validate_plan(plan)}
    assert all(part in issues["disabled_locked_teacher"] for part in (lock.id, "absent", "Quita"))
    assert plan.locked_sessions == (lock,)
    assert not codes(replace(plan, locked_sessions=(replace(lock, teacher="ana"),)))


@pytest.mark.parametrize(
    ("teacher", "expected"),
    [("absent", "unavailable_preassigned_teacher"), ("bea", "ineligible_preassigned_teacher")],
)
def test_invalid_unique_preassignment_is_reported_without_any_sessions(teacher, expected):
    relation = A, Subject.TUTORIA
    plan = school(tutors={A: "ana"}, assigned_teachers={relation: frozenset({teacher})})
    assert expected in codes(plan)
    assert not codes(replace(plan, assigned_teachers={relation: frozenset({"ana"})}))


def test_pending_session_cannot_switch_from_unique_preassigned_teacher():
    meeting = duty("meeting", Duty.MEETING)
    session = lesson(teacher=None)
    plan = school(
        meeting, session, assigned_teachers={(A, Subject.LENGUA): frozenset({"ana"})}
    )
    assert "no_available_placement" in codes(plan)
    assert not codes(replace(plan, sessions=(meeting, replace(session, slot=S2))))


def test_manual_exception_cannot_override_a_different_unique_preassignment():
    relation = A, Subject.LENGUA
    session = lesson(teacher="bea", manual_exception=True)
    plan = school(session, assigned_teachers={relation: frozenset({"ana"})})
    assert "ineligible_teacher" in codes(plan)
    assert not codes(replace(plan, sessions=(replace(session, teacher="ana"),)))
