"""Feasibility first, then lexicographic optimization over a shared CP-SAT model."""

from collections import Counter
from dataclasses import dataclass, replace
from enum import StrEnum
from math import isfinite
from time import monotonic

from ortools.sat.python import cp_model

from ..optimization_preferences import (
    Preference, QualityMetrics, load_optimization_preferences,
)
from ..rules import Plan, Session
from ..validation import Issue, prepare_plan, validate_plan
from .model import TimetableModel, requirement_key, with_locked_teachers
from .objectives import add_objectives, quality_metrics


def validate_for_solver(plan: Plan) -> list[Issue]:
    return prepare_plan(with_locked_teachers(plan), defer_role_slots=True).issues


class SolveStatus(StrEnum):
    OPTIMAL = "OPTIMAL"
    FEASIBLE = "FEASIBLE"
    INFEASIBLE = "INFEASIBLE"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class SolveResult:
    status: SolveStatus
    elapsed_seconds: float
    requested_sessions: int
    placed_sessions: int = 0
    assignments: tuple[Session, ...] = ()
    metrics: QualityMetrics | None = None
    score: tuple[int, ...] | None = None
    diagnostics: tuple[Issue, ...] = ()
    warnings: tuple[Issue, ...] = ()
    optimized_levels: tuple[Preference, ...] = ()


def _run(model, seconds, workers):
    solver = cp_model.CpSolver()
    if seconds <= 0:
        return solver, cp_model.UNKNOWN
    solver.parameters.max_time_in_seconds = seconds
    solver.parameters.num_search_workers = workers
    return solver, solver.solve(model)


def solve_plan(
    plan: Plan, *, time_limit_seconds: float = 10, workers: int = 4, optimize: bool = True,
) -> SolveResult:
    if not isfinite(time_limit_seconds) or time_limit_seconds < 0 or workers < 1:
        raise ValueError("El tiempo debe ser finito y no negativo, y debe haber al menos un worker")
    started = monotonic()
    deadline = started + time_limit_seconds
    plan = with_locked_teachers(plan)
    prepared = prepare_plan(plan, defer_role_slots=True)
    if prepared.issues:
        counts = {session.id for session in prepared.sessions}
        return SolveResult(
            SolveStatus.INFEASIBLE, monotonic() - started,
            len(counts) + sum((prepared.required - Counter(map(requirement_key, prepared.sessions))).values()),
            diagnostics=tuple(prepared.issues),
        )

    timetable = TimetableModel(plan, prepared)
    model = timetable.model
    solver, status = _run(model, deadline - monotonic(), workers)
    if status == cp_model.INFEASIBLE:
        conflicts = solver.sufficient_assumptions_for_infeasibility()
        diagnostics = tuple(timetable.requirements[index][1] for index in conflicts if index in timetable.requirements)
        return SolveResult(
            SolveStatus.INFEASIBLE, monotonic() - started, timetable.requested,
            diagnostics=diagnostics or (Issue("hard_constraints_conflict", "Las actividades fijas no admiten un horario conjunto"),),
        )
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        code = "model_invalid" if status == cp_model.MODEL_INVALID else "feasibility_unproven"
        detail = model.validate() if code == "model_invalid" else "La búsqueda terminó sin demostrar viabilidad ni inviabilidad"
        return SolveResult(
            SolveStatus.UNKNOWN, monotonic() - started, timetable.requested,
            diagnostics=(Issue(code, detail),),
        )

    best = timetable.decode(solver)
    preferences = load_optimization_preferences()
    best_metrics = quality_metrics(plan, best, preferences)
    best_score = preferences.score(best_metrics)
    completed = []
    warnings = []
    if optimize:
        model.clear_assumptions()
        for literal, _ in timetable.requirements.values():
            model.add(literal == 1)
        objectives = add_objectives(timetable, preferences) if monotonic() < deadline else None
        for preference in Preference:
            if objectives is None or monotonic() >= deadline:
                warnings.append(Issue("optimization_timeout", preference.value))
                break
            objective = objectives[preference]
            if not isinstance(objective, int):
                model.minimize(objective)
                model.clear_hints()
                for variable in timetable.variables:
                    model.add_hint(variable, solver.value(variable))
                candidate, outcome = _run(model, deadline - monotonic(), workers)
                if outcome in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                    proposal = timetable.decode(candidate)
                    metrics = quality_metrics(plan, proposal, preferences)
                    score = preferences.score(metrics)
                    if score <= best_score:
                        solver, best, best_metrics, best_score = candidate, proposal, metrics, score
                if outcome != cp_model.OPTIMAL:
                    code = "optimization_timeout" if outcome in (cp_model.UNKNOWN, cp_model.FEASIBLE) else "optimization_solver_error"
                    warnings.append(Issue(code, f"{preference.value}: {candidate.status_name(outcome)}"))
                    break
                model.add(objective == candidate.value(objective))
            completed.append(preference)
    else:
        warnings.append(Issue("optimization_disabled", "Solo se buscó un horario válido"))

    issues = validate_plan(replace(plan, sessions=best), complete=True)
    if issues:
        return SolveResult(
            SolveStatus.UNKNOWN, monotonic() - started, timetable.requested,
            diagnostics=(Issue("invalid_solver_output", "El horario generado no supera la validación"), *issues),
        )
    return SolveResult(
        SolveStatus.OPTIMAL if len(completed) == len(Preference) else SolveStatus.FEASIBLE,
        monotonic() - started, timetable.requested, len(best), best, best_metrics,
        best_score, warnings=tuple(warnings), optimized_levels=tuple(completed),
    )
