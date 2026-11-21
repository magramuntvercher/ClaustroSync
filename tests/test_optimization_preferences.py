from dataclasses import replace

import pytest

from backend.app.optimization_preferences import (
    DEFAULT_PREFERENCES_PATH,
    QualityMetrics,
    assignment_preference_metrics,
    load_optimization_preferences,
)
from backend.app.rules import Day, Duty, Period, Plan, Session, Slot, Subject, Teacher
from backend.app.validation import validate_plan


ORDER = (
    "official_minutes_deviation",
    "max_parallel_gap_minutes",
    "same_day_repeats",
    "afternoon_only_subjects",
    "morning_afternoon_imbalance",
    "language_doubles",
    "math_doubles",
    "pe_after_recess",
    "slots_without_substitute",
    "non_specialist_assignments",
    "tutors_without_hour",
)
IDEAL = QualityMetrics(**dict.fromkeys(ORDER, 0))


@pytest.mark.parametrize(("higher", "lower"), tuple(zip(ORDER, ORDER[1:])))
def test_higher_priority_wins_regardless_of_lower_penalty(higher, lower):
    preferences = load_optimization_preferences()
    higher_value = preferences.parallel_target_minutes + 1 if higher == "max_parallel_gap_minutes" else 1
    worse_at_higher = replace(IDEAL, **{higher: higher_value})
    worse_at_lower = replace(IDEAL, **{lower: 1_000_000})
    assert preferences.score(worse_at_lower) < preferences.score(worse_at_higher)


def test_parallel_gap_penalizes_excess_only_and_retains_raw_metric():
    preferences = load_optimization_preferences()
    assert preferences.parallel_target_minutes == 15
    within_target = replace(IDEAL, max_parallel_gap_minutes=15)
    outside_target = replace(IDEAL, max_parallel_gap_minutes=40)
    assert preferences.score(within_target) == preferences.score(IDEAL)
    assert outside_target.max_parallel_gap_minutes == 40
    assert preferences.score(outside_target) == (0, 25, 0, 0, 0, 0, 0, 0, 0, 0, 0)


def test_editable_weights_scale_each_level_without_changing_precedence(tmp_path):
    path = tmp_path / "preferences.toml"
    original = DEFAULT_PREFERENCES_PATH.read_text(encoding="utf-8")
    path.write_text(
        original.replace("language_doubles = 10", "language_doubles = 25")
        .replace("balance_three_plus_multiplier = 2", "balance_three_plus_multiplier = 3"),
        encoding="utf-8",
    )
    preferences = load_optimization_preferences(path)
    metrics = replace(IDEAL, language_doubles=1, math_doubles=1)
    assert preferences.balance_three_plus_multiplier == 3
    assert preferences.score(metrics) == (0, 0, 0, 0, 0, 25, 1, 0, 0, 0, 0)
    assert preferences.score(replace(IDEAL, math_doubles=1000)) < preferences.score(metrics)


@pytest.mark.parametrize(
    ("existing", "modified", "error"),
    [
        ("slots_without_substitute = 1", "", "preferencias configurables"),
        ("pe_after_recess = 1", "pe_after_recess = true", "entero positivo"),
        ("math_doubles = 1", "math_doubles = 10", "Matemáticas debe ser menor"),
        ("parallel_target_minutes = 15", "parallel_target_minutes = -1", "entero no negativo"),
        ("balance_three_plus_multiplier = 2", "balance_three_plus_multiplier = 1", "mayor o igual a 2"),
    ],
)
def test_invalid_configuration_is_rejected(tmp_path, existing, modified, error):
    path = tmp_path / "preferences.toml"
    original = DEFAULT_PREFERENCES_PATH.read_text(encoding="utf-8")
    path.write_text(original.replace(existing, modified), encoding="utf-8")
    with pytest.raises(ValueError, match=error):
        load_optimization_preferences(path)


GROUP = "1.ºA"
S1, S2, S3, S4, S5 = (Slot(Day.MONDAY, number) for number in range(1, 6))


def specialist_plan(subject):
    return Plan(Period.OCTOBER_MAY, teachers={
        "specialist": Teacher(courses=frozenset({1}), specialties=frozenset({subject})),
        "authorized": Teacher(courses=frozenset({1}), subjects=frozenset({subject})),
        "unauthorized": Teacher(courses=frozenset({1})),
    })


@pytest.mark.parametrize("subject", [Subject.INGLES, Subject.PLASTICA, Subject.EF, Subject.MUSICA])
def test_compatible_specialist_is_preferred_and_generalist_requires_authorization(subject):
    plan = specialist_plan(subject)
    lesson = Session("class", subject, GROUP, "authorized", S1)
    specialist_lesson = replace(lesson, teacher="specialist")
    assert not validate_plan(replace(plan, sessions=(lesson,)), complete=True)
    assert not validate_plan(replace(plan, sessions=(specialist_lesson,)), complete=True)
    unauthorized = replace(lesson, teacher="unauthorized")
    assert "ineligible_teacher" in {
        issue.code for issue in validate_plan(replace(plan, sessions=(unauthorized,)), complete=True)
    }
    assert assignment_preference_metrics(plan, (lesson,)).non_specialist_assignments == 1
    assert assignment_preference_metrics(plan, (specialist_lesson,)).non_specialist_assignments == 0
    disabled = replace(plan.teachers["specialist"], enabled=False)
    unavailable = replace(plan, teachers={**plan.teachers, "specialist": disabled})
    assert assignment_preference_metrics(unavailable, (lesson,)).non_specialist_assignments == 0


@pytest.mark.parametrize("source", ["lock", "manual_exception", "preassigned", "fixed_teacher"])
def test_valid_fixed_generalist_assignment_is_preserved_and_unpenalized(source):
    subject = Subject.INGLES
    plan = specialist_plan(subject)
    lesson = Session("class", subject, GROUP, "authorized", S1)
    if source == "lock":
        lesson = replace(lesson, teacher="unauthorized", manual_exception=True)
        plan = replace(plan, locked_sessions=(lesson,))
    elif source == "manual_exception":
        lesson = replace(lesson, teacher="unauthorized", manual_exception=True)
    elif source == "preassigned":
        plan = replace(plan, assigned_teachers={(GROUP, subject): frozenset({"authorized"})})
    else:
        plan = replace(plan, sessions=(lesson,))
    assert not validate_plan(replace(plan, sessions=(lesson,)), complete=True)
    assert assignment_preference_metrics(plan, (lesson,)).non_specialist_assignments == 0


@pytest.mark.parametrize(("material_slot", "parents_slot", "penalty"), [
    (S1, S2, 1),
    (S4, S2, 0),
    (S1, S4, 0),
])
def test_tutor_hour_is_a_preference_and_dictamen_is_separate(material_slot, parents_slot, penalty):
    plan = Plan(Period.OCTOBER_MAY, tutors={GROUP: "tutor"}, teachers={
        "tutor": Teacher(tiene_dictamen=True),
    })
    sessions = (
        Session("material", Duty.MATERIAL, teacher="tutor", slot=material_slot),
        Session("parents", Duty.PARENTS, teacher="tutor", slot=parents_slot),
        Session("dictamen", Duty.DICTAMEN, teacher="tutor", slot=S5),
    )
    assert assignment_preference_metrics(plan, sessions).tutors_without_hour == penalty
    assert not validate_plan(replace(plan, sessions=sessions), complete=True)
    shortened = (*sessions[:2], replace(sessions[2], slot=S3))
    assert "duration" in {
        issue.code for issue in validate_plan(replace(plan, sessions=shortened), complete=True)
    }


def test_non_tutor_specialist_only_requires_material_when_enabled():
    plan = specialist_plan(Subject.MUSICA)
    material = Session("material", Duty.MATERIAL, teacher="specialist", slot=S1)
    assert not validate_plan(plan, complete=True)
    assert "unconfigured_duty" in {
        issue.code for issue in validate_plan(replace(plan, sessions=(material,)), complete=True)
    }
    specialist = replace(plan.teachers["specialist"], specialist_material=True)
    opted_in = replace(plan, teachers={**plan.teachers, "specialist": specialist})
    assert "missing_required_sessions" in {
        issue.code for issue in validate_plan(opted_in, complete=True)
    }
    assert not validate_plan(replace(opted_in, sessions=(material,)), complete=True)
    assert assignment_preference_metrics(opted_in, (material,)).tutors_without_hour == 0
