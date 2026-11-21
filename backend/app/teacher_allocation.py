"""Complete the teacher allocation with the hard constraints of the timetable."""

from collections import defaultdict
from dataclasses import dataclass, replace

from ortools.sat.python import cp_model

from .rules import SPECIALIST_SUBJECTS, CurriculumKey, Plan, Subject, teacher_can_teach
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


def complete_teacher_allocation(plan: Plan, *, seconds: float = 15) -> AllocationResult:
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
    if not unresolved:
        issues = validate_allocation(plan)
        return AllocationResult(diagnostics=tuple(issues), complete=not issues, optimal=not issues)

    # Fixed or explicit classes must remain fixed. In the allocation editor the
    # only activities without a curriculum relationship are reservations.
    for session in prepared.sessions:
        if session.activity in Subject and (session.group, session.activity) in unresolved:
            return AllocationResult(diagnostics=(Issue(
                "explicit_class_without_teacher",
                f"{session.group} · {session.activity}: fija el docente de la sesión antes de completar el reparto",
            ),))

    timetable = TimetableModel(plan, prepared, optional_relations=unresolved)
    model = timetable.model
    by_teacher = defaultdict(list)
    for placement in timetable.placements:
        relation = placement.session.group, placement.session.activity
        if relation in unresolved:
            by_teacher[relation, placement.teacher].append(placement.selected)

    choices = defaultdict(list)
    specialist_choices = []
    for (relation, teacher), placements in by_teacher.items():
        group, subject = relation
        selected = model.new_bool_var("")
        count = plan.curriculum_load(relation).sessions_required
        model.add(sum(placements) == count * selected)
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
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = seconds
    solver.parameters.num_search_workers = 4
    status = solver.solve(model)
    if status not in {cp_model.FEASIBLE, cp_model.OPTIMAL}:
        infeasible = status == cp_model.INFEASIBLE
        core = solver.sufficient_assumptions_for_infeasibility() if infeasible else []
        issues = tuple(timetable.requirements[i][1] for i in core if i in timetable.requirements)
        return AllocationResult(diagnostics=issues or (Issue(
            "allocation_infeasible" if infeasible else "allocation_unproven",
            "El reparto actual es incompatible con las restricciones"
            if infeasible else "No se pudo comprobar un reparto válido en el tiempo disponible",
        ),))

    assigned = {
        relation: teacher
        for relation, candidates in choices.items()
        for teacher, selected in candidates if solver.value(selected)
    }
    missing = unresolved - assigned.keys()
    uncovered = tuple(
        Issue("uncovered_relation", f"{group} · {subject}: " + (
            "sin docente autorizado o sin franjas compatibles" if not choices[group, subject]
            else "sin capacidad compatible en el reparto encontrado"
        ))
        for group, subject in sorted(missing)
    )
    return AllocationResult(
        assignments=tuple(TeacherChoice(group, subject, teacher) for (group, subject), teacher in sorted(assigned.items())),
        uncovered=uncovered, complete=not uncovered, optimal=status == cp_model.OPTIMAL,
    )
