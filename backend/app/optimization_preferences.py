"""Configuration and lexicographic scoring contract for feasible timetables."""

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

from .rules import (
    SPECIALIST_SUBJECTS,
    Duty,
    Plan,
    Session,
    teacher_can_teach,
    teaching_slots,
)


DEFAULT_PREFERENCES_PATH = Path(__file__).resolve().parents[1] / "config" / "optimization_preferences.toml"


class Preference(StrEnum):
    """Declaration order defines precedence, from highest to lowest."""

    OFFICIAL_MINUTES = "official_minutes_deviation"
    PARALLEL_GAP = "max_parallel_gap_minutes"
    SAME_DAY_REPEATS = "same_day_repeats"
    AFTERNOON_ONLY = "afternoon_only_subjects"
    MORNING_AFTERNOON = "morning_afternoon_imbalance"
    LANGUAGE_DOUBLES = "language_doubles"
    MATH_DOUBLES = "math_doubles"
    PE_AFTER_RECESS = "pe_after_recess"
    SUBSTITUTE_COVERAGE = "slots_without_substitute"
    SPECIALIST_ASSIGNMENT = "non_specialist_assignments"
    TUTOR_HOUR = "tutors_without_hour"


@dataclass(frozen=True)
class QualityMetrics:
    official_minutes_deviation: int
    max_parallel_gap_minutes: int
    same_day_repeats: int
    afternoon_only_subjects: int
    morning_afternoon_imbalance: int
    language_doubles: int
    math_doubles: int
    pe_after_recess: int
    slots_without_substitute: int
    non_specialist_assignments: int = 0
    tutors_without_hour: int = 0


@dataclass(frozen=True)
class OptimizationPreferences:
    parallel_target_minutes: int
    balance_three_plus_multiplier: int
    weights: Mapping[Preference, int]

    def score(self, metrics: QualityMetrics) -> tuple[int, ...]:
        """Return a global score whose smaller tuples rank higher."""
        penalties = []
        for preference in Preference:
            value = getattr(metrics, preference.value)
            if preference is Preference.PARALLEL_GAP:
                value = max(0, value - self.parallel_target_minutes)
            penalties.append(self.weights[preference] * value)
        return tuple(penalties)


@dataclass(frozen=True)
class AssignmentPreferenceMetrics:
    non_specialist_assignments: int
    tutors_without_hour: int


def assignment_preference_metrics(
    plan: Plan, scheduled_sessions: tuple[Session, ...]
) -> AssignmentPreferenceMetrics:
    """Measure the strong preferences on a feasible schedule against its input plan."""
    fixed_ids = {session.id for session in plan.locked_sessions}
    fixed_ids.update(session.id for session in plan.sessions if session.teacher is not None)
    slots = teaching_slots(plan.period)
    tutors_with_hour = set()
    non_specialist = 0

    for session in scheduled_sessions:
        if session.activity in {Duty.MATERIAL, Duty.PARENTS}:
            interval = slots.get(session.slot)
            if interval is not None and interval.minutes == 60:
                tutors_with_hour.add(session.teacher)
        if (
            session.activity not in SPECIALIST_SUBJECTS
            or session.id in fixed_ids
            or session.manual_exception
            or len(plan.assigned_teachers.get((session.group, session.activity), ())) == 1
            or session.teacher not in plan.teachers
            or session.activity in plan.teachers[session.teacher].specialties
        ):
            continue
        if any(
            session.activity in teacher.specialties
            and teacher_can_teach(plan, teacher_id, session.group, session.activity)
            for teacher_id, teacher in plan.teachers.items()
        ):
            non_specialist += 1

    enabled_tutors = {
        tutor for tutor in plan.tutors.values()
        if tutor in plan.teachers and plan.teachers[tutor].enabled
    }
    return AssignmentPreferenceMetrics(non_specialist, len(enabled_tutors - tutors_with_hour))


def load_optimization_preferences(path: Path = DEFAULT_PREFERENCES_PATH) -> OptimizationPreferences:
    with path.open("rb") as file:
        config = tomllib.load(file)

    target = config.get("parallel_target_minutes")
    if type(target) is not int or target < 0:
        raise ValueError("parallel_target_minutes debe ser un entero no negativo")
    multiplier = config.get("balance_three_plus_multiplier")
    if type(multiplier) is not int or multiplier < 2:
        raise ValueError("balance_three_plus_multiplier debe ser un entero mayor o igual a 2")

    configured_weights = config.get("weights")
    expected_keys = {preference.value for preference in Preference}
    if not isinstance(configured_weights, dict) or configured_weights.keys() != expected_keys:
        raise ValueError("weights debe incluir exactamente las preferencias configurables")
    weights = {}
    for preference in Preference:
        weight = configured_weights[preference.value]
        if type(weight) is not int or weight <= 0:
            raise ValueError(f"weights.{preference.value} debe ser un entero positivo")
        weights[preference] = weight
    if weights[Preference.MATH_DOUBLES] >= weights[Preference.LANGUAGE_DOUBLES]:
        raise ValueError("El peso de los dobles de Matemáticas debe ser menor que el de Lengua y Valenciano")

    return OptimizationPreferences(target, multiplier, MappingProxyType(weights))
