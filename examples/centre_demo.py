"""Reproducible 18-group demonstration. Run with python -m examples.centre_demo."""

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import asdict, replace
from itertools import pairwise

from backend.app.curriculum_config import curriculum_for_period, load_weekly_sessions
from backend.app.optimization_preferences import Preference, load_optimization_preferences
from backend.app.rules import (
    GROUPS, SPECIALIST_SUBJECTS, Day, Duty, Period, Plan, Role, Session, Slot,
    Subject, teaching_slots, Teacher,
)
from backend.app.solver import SolveStatus, solve_plan


PERIODS = {"sepjun": Period.SEPTEMBER_JUNE, "octmay": Period.OCTOBER_MAY}


def demonstration_plan(period: Period) -> Plan:
    curriculum = curriculum_for_period(load_weekly_sessions(), period)
    tutors = {group: f"T-{group}" for group in GROUPS}
    combined = {"1.ºA": Subject.INGLES, "3.ºB": Subject.EF, "5.ºC": Subject.MUSICA}
    teachers = {
        tutor: Teacher(
            courses=frozenset({GROUPS[group]}),
            subjects=frozenset(set(Subject) - SPECIALIST_SUBJECTS),
            specialties=frozenset({combined[group]}) if group in combined else frozenset(),
            tiene_dictamen=group == "2.ºA",
            specialist_material=group == "3.ºB",
        )
        for group, tutor in tutors.items()
    }
    teachers["baja"] = Teacher(
        enabled=False, courses=frozenset(range(1, 7)), specialties=frozenset({Subject.INGLES}),
    )

    allowed_teachers = {}
    for group, subject in curriculum:
        grade = GROUPS[group]
        if group in combined and subject == Subject.MEDIO:
            teacher = f"Apoyo-Medio-{grade}"
            teachers[teacher] = Teacher(courses=frozenset({grade}), subjects=frozenset({subject}))
        elif subject not in SPECIALIST_SUBJECTS or combined.get(group) == subject:
            teacher = tutors[group]
        else:
            cycle = "1-3" if grade <= 3 else "4-6"
            teacher = f"{subject.name}-{cycle}"
            teachers[teacher] = Teacher(
                courses=frozenset(range(1, 4) if grade <= 3 else range(4, 7)),
                specialties=frozenset({subject}),
                specialist_material=subject == Subject.MUSICA and grade >= 4,
            )
        allowed_teachers[group, subject] = frozenset({teacher})

    # Leave one relationship open so the solver can choose an authorized generalist
    # or a specialist, depending on the higher-priority objectives.
    relation = "4.ºA", Subject.INGLES
    generalist = tutors["4.ºA"]
    teachers[generalist] = replace(
        teachers[generalist], subjects=teachers[generalist].subjects | {Subject.INGLES},
    )
    allowed_teachers[relation] |= {generalist}

    locks = (
        Session("manual-matematicas", Subject.MATEMATICAS, "1.ºA", tutors["1.ºA"], Slot(Day.MONDAY, 1)),
        Session("manual-ingles", Subject.INGLES, "4.ºB", "INGLES-4-6", Slot(Day.TUESDAY, 2)),
        Session("manual-musica", Subject.MUSICA, "6.ºC", "MUSICA-4-6", Slot(Day.WEDNESDAY, 3)),
        Session("manual-tutoria", Subject.TUTORIA, "2.ºC", tutors["2.ºB"], Slot(Day.THURSDAY, 2),
                manual_exception=True),
    )
    del allowed_teachers["2.ºC", Subject.TUTORIA]
    reservations = (
        Session("bloqueo-1", Duty.BLOCK, teacher=tutors["1.ºA"], slot=Slot(Day.TUESDAY, 1)),
        Session("bloqueo-2", Duty.BLOCK, teacher="INGLES-4-6", slot=Slot(Day.WEDNESDAY, 1)),
        Session("bloqueo-3", Duty.BLOCK, teacher="EF-1-3", slot=Slot(Day.FRIDAY, 1)),
        Session("reunion", Duty.MEETING, teacher=tutors["6.ºA"], slot=Slot(Day.THURSDAY, 3)),
    )
    roles = {
        "coordinacion": Role(tutors["1.ºA"], 2, (Slot(Day.MONDAY, 4),)),
        "ciclo": Role(tutors["5.ºC"], 1 if period == Period.SEPTEMBER_JUNE else 2, (Slot(Day.TUESDAY, 4),)),
    }
    return Plan(
        period, teachers=teachers, tutors=tutors, curriculum=curriculum,
        assigned_teachers=allowed_teachers, sessions=reservations, locked_sessions=locks, roles=roles,
    )


def require(condition, context):
    if not condition:
        raise ValueError(f"Auditoría del horario: {context}")


def audit_timetable(plan, result):
    """Check hard constraints and recompute quality without the solver or its validator."""
    slots = teaching_slots(plan.period)
    by_id = {}
    busy = defaultdict(set)
    group_slots = set()
    by_relation = defaultdict(set)
    duties = Counter()
    role_slots = defaultdict(set)
    tutors = set(plan.tutors.values())
    hourly_tutors = set()
    fallback = 0

    manual = {row.id for row in (*plan.sessions, *plan.locked_sessions) if row.manual_exception}
    for row in result.assignments:
        require(row.manual_exception == (row.id in manual), f"excepción manual no prevista {row.id}")
        require(row.id not in by_id, f"ID duplicado {row.id}")
        by_id[row.id] = row
        require(row.slot in slots, f"franja inválida {row.id}")
        minutes = slots[row.slot].minutes
        if row.requires_60_minutes or row.activity == Duty.DICTAMEN:
            require(minutes == 60, f"{row.id} requiere 60 minutos")
        if row.teacher is not None:
            require(row.teacher in plan.teachers and plan.teachers[row.teacher].enabled, f"docente no habilitado {row.id}")
            require(row.teacher not in busy[row.slot], f"colisión docente {row.teacher} {row.slot}")
            busy[row.slot].add(row.teacher)
        if row.group is not None:
            require(row.group in GROUPS, f"grupo inválido {row.group}")
            require((row.group, row.slot) not in group_slots, f"colisión de grupo {row.group} {row.slot}")
            group_slots.add((row.group, row.slot))

        subject = row.activity
        if subject not in Subject:
            duties[row.teacher, subject] += 1
            if subject == Duty.ROLE:
                require(row.role in plan.roles and plan.roles[row.role].teacher == row.teacher, f"cargo inválido {row.id}")
                role_slots[row.role].add(row.slot)
            if subject in (Duty.MATERIAL, Duty.PARENTS) and minutes == 60:
                hourly_tutors.add(row.teacher)
            continue
        key = row.group, subject
        require(key in plan.curriculum, f"materia fuera del currículo {key}")
        require(row.teacher is not None, f"sesión sin docente {row.id}")
        allowed = plan.assigned_teachers.get(key)
        if allowed:
            require(row.teacher in allowed, f"docente distinto del reparto {row.id}")
        teacher = plan.teachers[row.teacher]
        if not row.manual_exception:
            tutor = plan.tutors.get(row.group)
            if subject == Subject.TUTORIA:
                require(row.teacher == tutor, f"tutoría impartida por otro docente {row.id}")
            elif subject in {Subject.LENGUA, Subject.MATEMATICAS} and row.teacher in tutors:
                require(row.teacher == tutor, f"materia troncal fuera del grupo del tutor {row.id}")
            else:
                require(GROUPS[row.group] in teacher.courses and
                        subject in (teacher.subjects | teacher.specialties), f"docente incompatible {row.id}")
        by_relation[key].add(row.slot)
        if subject in SPECIALIST_SUBJECTS and subject not in teacher.specialties and len(allowed or ()) != 1:
            if not row.manual_exception and any(
                candidate.enabled and GROUPS[row.group] in candidate.courses and subject in candidate.specialties
                for candidate in plan.teachers.values()
            ):
                fallback += 1

    for fixed in (*plan.sessions, *plan.locked_sessions):
        require(by_id.get(fixed.id) == fixed, f"asignación fija modificada {fixed.id}")
    expected = sum(load.sessions_required for load in plan.curriculum.values())
    for teacher_id, teacher in plan.teachers.items():
        is_tutor = teacher_id in tutors
        demands = {
            Duty.MATERIAL: int(teacher.enabled and (is_tutor or teacher.specialist_material)),
            Duty.PARENTS: int(teacher.enabled and is_tutor),
            Duty.DICTAMEN: int(teacher.enabled and teacher.tiene_dictamen),
        }
        for duty, count in demands.items():
            require(duties[teacher_id, duty] == count, f"{teacher_id}, {duty}: se esperaban {count}")
            expected += count
    for role_id, role in plan.roles.items():
        assigned = role_slots[role_id]
        require(len(assigned) == role.total_sessions and set(role.fixed_slots) <= assigned, f"cargo incompleto {role_id}")
        expected += role.total_sessions
    expected += len(plan.sessions)  # In this fixture these are additional non-curricular reservations.
    require(expected == result.requested_sessions == result.placed_sessions == len(by_id), "recuentos totales distintos")

    spread = defaultdict(list)
    deviations = repeats = whole_afternoon = imbalance = languages = maths = after_recess = 0
    pairs = [(a, b) for a, b in pairwise(slots) if a.day == b.day and slots[a].end == slots[b].start]
    preferences = load_optimization_preferences()
    for key, load in plan.curriculum.items():
        group, subject = key
        occupied = by_relation[key]
        require(len(occupied) == load.sessions_required, f"carga incompleta {key}")
        daily = Counter(slot.day for slot in occupied)
        require(all(count <= 2 for count in daily.values()), f"tres sesiones el mismo día: {key}")
        require(not any(a in occupied and b in occupied and c in occupied
                        for (a, b), (middle, c) in pairwise(pairs) if b == middle),
                f"tres sesiones consecutivas: {key}")
        total_minutes = sum(slots[slot].minutes for slot in occupied)
        deviations += abs(total_minutes - load.weekly_minutes_required)
        spread[GROUPS[group], subject].append(total_minutes)
        repeats += sum(count - 1 for count in daily.values())
        doubles = sum(a in occupied and b in occupied for a, b in pairs)
        if subject in {Subject.LENGUA, Subject.VALENCIANO}:
            languages += doubles
        elif subject == Subject.MATEMATICAS:
            maths += doubles
        elif subject == Subject.EF and GROUPS[group] >= 3:
            after_recess += sum(slots[slot].start.hour == 10 and slots[slot].start.minute == 45
                                for slot in occupied)
        if plan.period == Period.OCTOBER_MAY:
            afternoon = sum(slots[slot].start.hour >= 14 for slot in occupied)
            whole_afternoon += bool(occupied) and afternoon == len(occupied)
            weight = preferences.balance_three_plus_multiplier if len(occupied) >= 3 else 1
            imbalance += weight * abs(len(occupied) - 2 * afternoon)

    available = {name for name, teacher in plan.teachers.items() if teacher.enabled}
    metrics = {
        "official_minutes_deviation": deviations,
        "max_parallel_gap_minutes": max(max(values) - min(values) for values in spread.values()),
        "same_day_repeats": repeats,
        "afternoon_only_subjects": whole_afternoon,
        "morning_afternoon_imbalance": imbalance,
        "language_doubles": languages,
        "math_doubles": maths,
        "pe_after_recess": after_recess,
        "slots_without_substitute": sum(not (available - busy[slot]) for slot in slots),
        "non_specialist_assignments": fallback,
        "tutors_without_hour": len(tutors - hourly_tutors),
    }
    require(asdict(result.metrics) == metrics, f"métricas discrepantes: {result.metrics} / {metrics}")
    score = tuple(
        preferences.weights[level] * (
            max(0, metrics[level.value] - preferences.parallel_target_minutes)
            if level == Preference.PARALLEL_GAP else metrics[level.value]
        )
        for level in Preference
    )
    require(result.score == score, "score distinto del recuento independiente")
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("period", choices=PERIODS)
    parser.add_argument("--seconds", type=float, default=30)
    args = parser.parse_args()
    plan = demonstration_plan(PERIODS[args.period])
    result = solve_plan(plan, time_limit_seconds=args.seconds)
    report = asdict(result)
    del report["assignments"]
    report["period"] = args.period
    if result.status in {SolveStatus.OPTIMAL, SolveStatus.FEASIBLE}:
        audit_timetable(plan, result)
        report["independent_audit"] = "passed"
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("independent_audit") else 1


if __name__ == "__main__":
    raise SystemExit(main())
