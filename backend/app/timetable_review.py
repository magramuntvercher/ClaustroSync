"""Validate edits and report timetable quality without running the solver."""

from collections import Counter, defaultdict
from dataclasses import asdict, replace
from typing import Literal

from pydantic import BaseModel, Field

from .optimization_preferences import Preference, load_optimization_preferences
from .rules import GROUPS, Duty, Plan, Session, Slot, Subject, curriculum_progress, teaching_slots
from .scheduling_api import PlanRequest
from .solver.model import requirement_key, with_locked_teachers
from .solver.objectives import quality_metrics
from .validation import Issue, prepare_plan


class ManualRelation(BaseModel):
    group: str
    subject: Subject


class ReviewRequest(BaseModel):
    plan: PlanRequest
    assignments: tuple[Session, ...]
    manual_relations: tuple[ManualRelation, ...] = ()
    action: Literal["inspect", "move", "swap", "pending", "suggest"] = "inspect"
    session_id: str | None = None
    target: Slot | None = None
    other_id: str | None = None


LABELS = {
    Preference.OFFICIAL_MINUTES: "Desviación respecto a los minutos oficiales",
    Preference.PARALLEL_GAP: "Máxima diferencia entre paralelos",
    Preference.SAME_DAY_REPEATS: "Repeticiones el mismo día",
    Preference.AFTERNOON_ONLY: "Materias que solo se imparten de tarde",
    Preference.MORNING_AFTERNOON: "Desequilibrio mañana y tarde",
    Preference.LANGUAGE_DOUBLES: "Dobles de Lengua o Valenciano",
    Preference.MATH_DOUBLES: "Dobles de Matemáticas",
    Preference.PE_AFTER_RECESS: "EF tras el patio desde 3.º",
    Preference.SUBSTITUTE_COVERAGE: "Franjas sin sustituto",
    Preference.SPECIALIST_ASSIGNMENT: "Asignaciones a no especialistas",
    Preference.TUTOR_HOUR: "Tutores sin una franja de 60 minutos para sus tareas",
}


def fixed_ids(plan: Plan, sessions: tuple[Session, ...], manual_relations=()) -> set[str]:
    fixed = {s.id for s in (*plan.sessions, *plan.locked_sessions) if s.slot is not None}
    relations = {(r.group, r.subject) for r in manual_relations}
    for session in sessions:
        role = plan.roles.get(session.role) if session.activity == Duty.ROLE else None
        if (
            session.activity in {Duty.DICTAMEN, Duty.BLOCK, Duty.MEETING}
            or (role and session.slot in role.fixed_slots)
            or (session.group, session.activity) in relations
        ):
            fixed.add(session.id)
    return fixed


def availability(plan: Plan, sessions: tuple[Session, ...]):
    enabled = {teacher for teacher, config in plan.teachers.items() if config.enabled}
    occupied = defaultdict(set)
    support = defaultdict(set)
    for session in sessions:
        if session.slot is not None and session.teacher in enabled:
            occupied[session.slot].add(session.teacher)
            if session.activity == Duty.SUBSTITUTE:
                support[session.slot].add(session.teacher)
    return [
        {"slot": slot, "free": sorted(enabled - occupied[slot]), "support": sorted(support[slot])}
        for slot in teaching_slots(plan.period)
    ]


def integrity_issues(plan: Plan, assignments: tuple[Session, ...], manual_relations=()) -> list[Issue]:
    by_id = {row.id: row for row in assignments}
    issues = [
        Issue("changed_lock", original.id)
        for original in (*plan.sessions, *plan.locked_sessions)
        if original.slot is not None and (
            (current := by_id.get(original.id)) is None
            or current != replace(original, teacher=original.teacher or current.teacher)
        )
    ]
    fixed = fixed_ids(plan, assignments, manual_relations)
    for row in assignments:
        if row.slot is None and row.id in fixed:
            issues.append(Issue("fixed_session", row.id))
        if row.teacher is None and row.activity not in {Duty.MEETING, Duty.BLOCK}:
            issues.append(Issue("unavailable_teacher", row.id))

    candidate = replace(plan, sessions=assignments)
    complete = all(row.slot is not None for row in assignments)
    prepared = prepare_plan(candidate, complete=complete, defer_role_slots=True, check_pending=False)
    issues.extend(prepared.issues)
    if not complete:
        declared = Counter(map(requirement_key, assignments))
        for relation, count in (prepared.required - declared).items():
            identity, activity, teacher = relation
            issues.append(Issue("missing_required_sessions", f"{identity or teacher} · {activity}: faltan {count}"))
        for role_id, role in plan.roles.items():
            present = {row.slot for row in assignments if row.role == role_id and row.activity == Duty.ROLE}
            if not set(role.fixed_slots) <= present:
                issues.append(Issue("missing_fixed_role", role_id))
    return issues


def progress_rows(plan, sessions):
    return curriculum_progress(replace(plan, sessions=sessions))


def quality(plan, sessions, preferences):
    placed = tuple(row for row in sessions if row.slot is not None)
    metrics = quality_metrics(plan, placed, preferences)
    return metrics, preferences.score(metrics)


def quality_warnings(plan, before, after, old_metrics, new_metrics):
    values = defaultdict(lambda: [[], []])
    for index, schedule in enumerate((before, after)):
        for (group, subject), progress in progress_rows(plan, schedule).items():
            values[GROUPS[group], subject][index].append(progress.scheduled_minutes)
    issues = []
    for (grade, subject), (old, new) in values.items():
        if len(old) < 2 or len(new) < 2:
            continue
        old_gap, new_gap = max(old) - min(old), max(new) - min(new)
        if new_gap > old_gap:
            issues.append(Issue("parallel_gap_increased",
                f"La diferencia de {subject} entre {grade}.º A/B/C pasa de {old_gap} a {new_gap} minutos."))
    for preference, label in LABELS.items():
        if preference is Preference.PARALLEL_GAP:
            continue
        old, new = getattr(old_metrics, preference.value), getattr(new_metrics, preference.value)
        if new > old:
            issues.append(Issue("quality_decreased", f"{label}: de {old} a {new}."))
    return issues


def review(request: ReviewRequest):
    plan = with_locked_teachers(request.plan.to_plan())
    before = request.assignments
    fixed = fixed_ids(plan, before, request.manual_relations)
    result = {"issues": integrity_issues(plan, before, request.manual_relations)}
    if result["issues"]:
        return result
    preferences = load_optimization_preferences()
    old_metrics, _ = quality(plan, before, preferences)
    after = before
    if request.action != "inspect":
        rows = {row.id: row for row in before}
        row = rows.get(request.session_id)
        if row is None:
            return {"issues": [Issue("missing_session", "La sesión seleccionada ya no existe")]}
        if row.id in fixed:
            return {"issues": [Issue("fixed_session", "La sesión está fijada en la configuración")]}
        if request.action == "suggest":
            suggestions = []
            for slot in teaching_slots(plan.period):
                if slot != row.slot:
                    candidate = tuple(replace(item, slot=slot) if item.id == row.id else item for item in before)
                    if not integrity_issues(plan, candidate, request.manual_relations):
                        metrics, score = quality(plan, candidate, preferences)
                        suggestions.append({"slot": slot, "score": score,
                                            "warnings": quality_warnings(plan, before, candidate, old_metrics, metrics)})
            return {"issues": [], "suggestions": sorted(suggestions, key=lambda item: item["score"])}
        if request.action == "swap":
            partner = rows.get(request.other_id)
            if partner is None or partner.id == row.id or partner.slot is None or row.slot is None:
                return {"issues": [Issue("invalid_swap", "Selecciona dos sesiones distintas que estén colocadas")]}
            if partner.id in fixed:
                return {"issues": [Issue("fixed_session", "La otra sesión está fijada en la configuración")]}
            changed = {row.id: partner.slot, partner.id: row.slot}
        elif request.action == "pending":
            changed = {row.id: None}
        else:
            if request.target not in teaching_slots(plan.period):
                return {"issues": [Issue("invalid_slot", "Selecciona una franja lectiva del periodo")]}
            changed = {row.id: request.target}
        after = tuple(replace(item, slot=changed[item.id]) if item.id in changed else item for item in before)
        if issues := integrity_issues(plan, after, request.manual_relations):
            return {"issues": issues}

    metrics, score = quality(plan, after, preferences)
    return {
        "issues": [],
        "assignments": after,
        "fixed_ids": sorted(fixed_ids(plan, after, request.manual_relations)),
        "metrics": metrics,
        "score": score,
        "warnings": quality_warnings(plan, before, after, old_metrics, metrics),
        "coverage": availability(plan, after),
        "curriculum_minutes": [
            {"group": group, "subject": subject, **asdict(progress), "difference_minutes": progress.difference_minutes}
            for (group, subject), progress in progress_rows(plan, after).items()
        ],
    }
