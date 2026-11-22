"""Complete the teacher allocation with the hard constraints of the timetable."""

from collections import defaultdict
from dataclasses import dataclass, replace
from time import monotonic
from typing import Literal

from ortools.sat.python import cp_model

from .allocation_witness import greedy_witness, occupied_slots
from .rules import GROUPS, SPECIALIST_SUBJECTS, CurriculumKey, Plan, Subject, teacher_can_teach
from .solver import SolveStatus, solve_plan, validate_for_solver
from .solver.model import TimetableModel, with_locked_teachers
from .validation import Issue, prepare_plan


@dataclass(frozen=True)
class TeacherChoice:
    group: str
    subject: Subject
    teacher: str


@dataclass(frozen=True)
class AllocationResult:
    assignments: tuple[TeacherChoice, ...] = ()
    uncovered: tuple[Issue, ...] = ()
    diagnostics: tuple[Issue, ...] = ()
    complete: bool = False
    optimal: bool = False
    equivalent: tuple[TeacherChoice, ...] = ()
    status: Literal["complete", "partial", "infeasible", "unproven"] = "infeasible"
    timed_out: bool = False


def positive_relations(plan: Plan) -> set[CurriculumKey]:
    return {
        key for key in plan.curriculum
        if (load := plan.curriculum_load(key)) is not None and load.sessions_required > 0
    }


def permitted_locks(plan: Plan):
    return {
        name: [
            {"group": group, "subject": subject}
            for group, subject in sorted(positive_relations(plan))
            if teacher_can_teach(plan, name, group, subject)
        ]
        for name in plan.teachers
    }


def committed_issues(plan: Plan) -> list[Issue]:
    active = positive_relations(plan)
    result = []
    for key, teachers in plan.assigned_teachers.items():
        group, subject = key
        if key not in active:
            result.append(Issue("inactive_teacher_assignment", f"{group} · {subject}: no tiene sesiones configuradas"))
        if len(teachers) != 1:
            result.append(Issue("ambiguous_teacher_assignment", f"{group} · {subject}: selecciona un solo docente"))
    return result


def coverage_issues(plan: Plan) -> list[Issue]:
    plan = with_locked_teachers(plan)
    missing = positive_relations(plan) - plan.assigned_teachers.keys()
    return committed_issues(plan) + [
        Issue("uncovered_relation", f"{group} · {subject}: falta asignar el docente")
        for group, subject in sorted(missing)
    ]


def validate_allocation(plan: Plan) -> list[Issue]:
    issues = coverage_issues(plan) + validate_for_solver(plan)
    if issues:
        return issues
    result = solve_plan(plan, optimize=False, time_limit_seconds=10)
    return list(result.diagnostics) if result.status != SolveStatus.FEASIBLE else []


def complete_teacher_allocation(plan: Plan, *, seconds: float = 15, prefer_tutors: bool = False) -> AllocationResult:
    started = monotonic()
    plan = with_locked_teachers(plan)
    unresolved = positive_relations(plan) - plan.assigned_teachers.keys()
    # An absent relation may lack candidates. Validate fixed obligations separately,
    # then allow the model to leave that relation uncovered.
    mandatory = replace(plan, curriculum={
        key: load for key, load in plan.curriculum.items() if key not in unresolved
    })
    problems = committed_issues(plan) + validate_for_solver(mandatory)
    prepared = prepare_plan(plan, defer_role_slots=True)
    problems.extend(
        issue for issue in prepared.issues
        if issue.code in {"invalid_curriculum", "invalid_curriculum_minutes", "curriculum_group_capacity"}
        and issue not in problems
    )
    if problems:
        return AllocationResult(diagnostics=tuple(problems))
    if not unresolved and not prefer_tutors:
        issues = validate_allocation(plan)
        timed_out = any(issue.code == "feasibility_unproven" for issue in issues)
        return AllocationResult(diagnostics=tuple(issues), complete=not issues, optimal=not issues,
                                status="unproven" if timed_out else "infeasible" if issues else "complete",
                                timed_out=timed_out)

    # Fixed or explicit classes must remain fixed. In the allocation editor the
    # only activities without a curriculum relationship are reservations.
    for session in prepared.sessions:
        if session.activity in Subject and (session.group, session.activity) in unresolved:
            return AllocationResult(diagnostics=(Issue(
                "explicit_class_without_teacher",
                f"{session.group} · {session.activity}: fija el docente de la sesión antes de completar el reparto",
            ),))

    model_plan = plan
    if prefer_tutors:
        restrictions = {
            (group, subject): frozenset({plan.tutors[group]})
            for group, subject in unresolved
            if group in plan.tutors and subject in {Subject.LENGUA, Subject.MATEMATICAS}
        }
        model_plan = replace(plan, assigned_teachers={**plan.assigned_teachers, **restrictions})
    timetable = TimetableModel(model_plan, prepared, optional_relations=unresolved)
    model = timetable.model
    by_teacher = defaultdict(list)
    for placement in timetable.placements:
        relation = placement.session.group, placement.session.activity
        if relation in unresolved:
            by_teacher[relation, placement.teacher].append(placement)

    choices = defaultdict(list)
    specialist_choices = []
    restricted_choices = []
    for (relation, teacher), placements in by_teacher.items():
        group, subject = relation
        selected = model.new_bool_var("")
        count = plan.curriculum_load(relation).sessions_required
        model.add(sum(placement.selected for placement in placements) == count * selected)
        if prefer_tutors and subject in {Subject.LENGUA, Subject.MATEMATICAS} and teacher != plan.tutors.get(group):
            model.add(selected == 0)
            restricted_choices.append(selected)
            continue
        choices[relation].append((teacher, selected))
        if subject in SPECIALIST_SUBJECTS and subject in plan.teachers[teacher].specialties:
            specialist_choices.append(selected)
    for relation, demand in timetable.optional_demands.items():
        model.add(sum(selected for _, selected in choices[relation]) == demand)

    peak = model.new_int_var(0, len(timetable.slots), "peak_teacher_load")
    busy = defaultdict(list)
    for (teacher, _), terms in timetable.teacher_at.items():
        busy[teacher].extend(terms)
    for terms in busy.values():
        model.add(sum(terms) <= peak)

    # Coverage outranks specialty, which outranks the highest occupied load.
    # Bounds ensure an improvement at one level exceeds all lower gains.
    specialty_scale = len(timetable.slots) + 1
    coverage_scale = (len(unresolved) + 1) * specialty_scale
    model.maximize(
        coverage_scale * sum(timetable.optional_demands.values())
        + specialty_scale * sum(specialist_choices) - peak
    )
    incumbent, assigned = greedy_witness(plan, timetable, prepared, choices, unresolved)
    remaining = seconds - (monotonic() - started)
    if incumbent is None and unresolved and remaining > 0:
        # If greedy could not place the fixed load, search only for that load
        # before spending the rest of the budget on the full objective.
        fixed_model = model.clone()
        fixed_model.clear_objective()
        for demand in timetable.optional_demands.values():
            fixed_model.add(demand == 0)
        baseline = cp_model.CpSolver()
        baseline.parameters.max_time_in_seconds = remaining / 3
        baseline.parameters.num_search_workers = 4
        if baseline.solve(fixed_model) in {cp_model.FEASIBLE, cp_model.OPTIMAL}:
            incumbent, assigned = greedy_witness(plan, timetable, prepared, choices, unresolved, baseline)

    def rank(witness, allocation):
        busy_slots = occupied_slots(timetable, witness)
        specialists = sum(
            subject in SPECIALIST_SUBJECTS and subject in plan.teachers[teacher].specialties
            for (_, subject), teacher in allocation.items()
        )
        highest_load = max(map(len, busy_slots.values()), default=0)
        return len(allocation), specialists, -highest_load

    if incumbent is not None:
        for variable in timetable.variables:
            model.add_hint(variable, incumbent.value(variable))
        for relation, options in choices.items():
            for teacher, selected in options:
                model.add_hint(selected, int(assigned.get(relation) == teacher))
        for selected in restricted_choices:
            model.add_hint(selected, 0)
        optional = {literal.index: relation for relation, literal in timetable.optional_demands.items()}
        for index, (literal, _) in timetable.requirements.items():
            model.add_hint(literal, int(index not in optional or optional[index] in assigned))
        model.add_hint(peak, -rank(incumbent, assigned)[2])

    solver = cp_model.CpSolver()
    remaining = seconds - (monotonic() - started)
    status = cp_model.UNKNOWN
    if remaining > 0:
        solver.parameters.max_time_in_seconds = remaining
        solver.parameters.num_search_workers = 4
        status = solver.solve(model)
    if status in {cp_model.FEASIBLE, cp_model.OPTIMAL}:
        candidate = {
            relation: teacher for relation, options in choices.items()
            for teacher, selected in options if solver.value(selected)
        }
        if incumbent is None or rank(solver, candidate) >= rank(incumbent, assigned):
            incumbent, assigned = solver, candidate

    timed_out = status in {cp_model.UNKNOWN, cp_model.FEASIBLE}
    uncovered = explain_uncovered(plan, unresolved - assigned.keys(), by_teacher,
                                  occupied_slots(timetable, incumbent), len(timetable.slots),
                                  prefer_tutors, timed_out)
    if incumbent is None:
        infeasible = status == cp_model.INFEASIBLE
        core = solver.sufficient_assumptions_for_infeasibility() if infeasible else []
        issues = tuple(timetable.requirements[i][1] for i in core if i in timetable.requirements)
        return AllocationResult(
            uncovered=uncovered, status="infeasible" if infeasible else "unproven", timed_out=timed_out,
            diagnostics=issues or (Issue(
                "allocation_infeasible" if infeasible else "allocation_unproven",
                "Las obligaciones fijadas son incompatibles"
                if infeasible else "No se pudo comprobar un reparto válido en el tiempo disponible",
            ),),
        )

    equivalent = equivalent_choices(timetable, incumbent, choices, assigned) if prefer_tutors else ()
    return AllocationResult(
        assignments=tuple(TeacherChoice(group, subject, teacher) for (group, subject), teacher in sorted(assigned.items())),
        uncovered=uncovered, complete=not uncovered, optimal=status == cp_model.OPTIMAL, equivalent=equivalent,
        status=("unproven" if timed_out and not assigned else "partial") if uncovered else "complete",
        timed_out=timed_out,
    )


def explain_uncovered(plan, missing, placements, occupied, capacity, prefer_tutors, timed_out):
    issues = []
    enabled = {teacher for teacher, spec in plan.teachers.items() if spec.enabled}
    for group, subject in sorted(missing):
        relation = group, subject
        tutor_required = subject == Subject.TUTORIA or (
            prefer_tutors and subject in {Subject.LENGUA, Subject.MATEMATICAS}
        )
        compatible = {
            teacher for teacher in enabled if teacher_can_teach(plan, teacher, group, subject)
            and (not tutor_required or teacher == plan.tutors.get(group))
        }
        count = plan.curriculum_load(relation).sessions_required
        if not enabled:
            code, reason = "no_enabled_teacher", "no hay profesores habilitados"
        elif tutor_required and plan.tutors.get(group) not in enabled:
            code, reason = "missing_allocation_tutor", "falta un tutor habilitado para el grupo"
        elif not compatible and not any(GROUPS[group] in plan.teachers[t].courses for t in enabled):
            code, reason = "no_teacher_for_course", "ningún profesor habilitado permite ese curso"
        elif not compatible:
            code, reason = "no_teacher_for_subject", "ningún profesor permite impartir esta materia en el grupo"
        elif all(len({p.slot for p in placements.get((relation, t), ())}) < count for t in compatible):
            code, reason = "allocation_fixed_conflict", "no hay franjas suficientes por bloqueos, cargos o sesiones fijas"
        elif all(len(occupied[t]) + count > capacity for t in compatible):
            code, reason = "allocation_overload", "la carga disponible del profesorado compatible es insuficiente"
        elif timed_out:
            code, reason = "allocation_timeout", "se agotó el tiempo antes de comprobar una asignación compatible"
        else:
            code, reason = "uncovered_relation", "sin hueco conjunto con las obligaciones y el reparto actual"
        issues.append(Issue(code, f"{group} · {subject}: {reason}"))
    return tuple(issues)


def equivalent_choices(timetable, solver, choices, assigned):
    """Show only alternatives that can replace the teacher in the same witness."""
    available = defaultdict(set)
    occupied = defaultdict(set)
    chosen = defaultdict(set)
    for placement in timetable.placements:
        row = placement.session
        relation = row.group, row.activity
        if placement.generated and relation in assigned:
            available[relation, placement.teacher].add(placement.slot)
        if solver.value(placement.selected):
            occupied[placement.teacher].add(placement.slot)
            if placement.generated and relation in assigned:
                chosen[relation].add(placement.slot)
    maximum = max((len(occupied[teacher]) for teacher in timetable.enabled), default=0)
    result = []
    teachers = timetable.plan.teachers
    for relation, selected in sorted(assigned.items()):
        group, subject = relation
        slots = chosen[relation]
        for alternative, _ in choices[relation]:
            if alternative == selected or not slots <= available[relation, alternative]:
                continue
            if occupied[alternative] & slots or len(occupied[alternative]) + len(slots) > maximum:
                continue
            if subject in SPECIALIST_SUBJECTS and (
                (subject in teachers[selected].specialties) != (subject in teachers[alternative].specialties)
            ):
                continue
            if max(
                (len(occupied[t]) + (len(slots) if t == alternative else -len(slots) if t == selected else 0)
                 for t in timetable.enabled), default=0,
            ) == maximum:
                result.append(TeacherChoice(group, subject, alternative))
    return tuple(result)
