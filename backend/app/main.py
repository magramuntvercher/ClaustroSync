import mimetypes
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .centre_config import school_logo_path
from .frontend_config import editor_configuration
from .scheduling_api import PlanRequest, SolveRequest
from .solver import SolveResult, SolveStatus, solve_plan, validate_for_solver
from .teacher_allocation import (
    AllocationResult, complete_teacher_allocation, coverage_issues, permitted_locks, validate_allocation,
)
from .timetable_pdf import PdfRequest, export_pdf
from .timetable_review import ReviewRequest, review
from .validation import Issue


@dataclass(frozen=True)
class ValidationResult:
    valid: bool
    diagnostics: tuple[Issue, ...]


app = FastAPI(title="ClaustroSync")


@app.get("/health")
def health() -> dict[str, Literal["ok"]]:
    return {"status": "ok"}


@app.post("/validate")
def validate(request: PlanRequest) -> ValidationResult:
    plan = request.to_plan()
    issues = tuple(validate_allocation(plan) if request.require_teacher_coverage else validate_for_solver(plan))
    return ValidationResult(valid=not issues, diagnostics=issues)


@app.post("/teacher-options")
def teacher_options(request: PlanRequest):
    return permitted_locks(request.to_plan())


@app.post("/assign-teachers")
def assign_teachers(request: PlanRequest) -> AllocationResult:
    return complete_teacher_allocation(request.to_plan(), prefer_tutors=request.prefer_group_tutors)


@app.post("/teacher-proposal")
def teacher_proposal(request: PlanRequest):
    plan = request.to_plan()
    result = complete_teacher_allocation(plan, prefer_tutors=True)
    return {"allocation": result, "candidates": permitted_locks(plan)}


@app.post("/solve")
def solve(request: SolveRequest) -> SolveResult:
    plan = request.to_plan()
    if request.require_teacher_coverage and (issues := coverage_issues(plan)):
        return SolveResult(SolveStatus.INFEASIBLE, 0, requested_sessions=sum(
            load.sessions_required for key in plan.curriculum if (load := plan.curriculum_load(key)) is not None
        ), diagnostics=tuple(issues))
    return solve_plan(
        plan, time_limit_seconds=request.time_limit_seconds,
        workers=request.workers, optimize=request.optimize,
    )


@app.post("/review")
def review_schedule(request: ReviewRequest):
    return review(request)


@app.post("/export-pdf")
def export_schedule(request: PdfRequest) -> Response:
    try:
        content = export_pdf(request)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return Response(content, media_type="application/pdf", headers={
        "Content-Disposition": "attachment; filename=claustrosync-horarios.pdf",
    })


# Windows can supply a different association for ES modules through its registry.
mimetypes.add_type("text/javascript", ".mjs")
FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
app.mount("/assets", StaticFiles(directory=FRONTEND), name="frontend")


@app.get("/", include_in_schema=False)
def editor() -> FileResponse:
    return FileResponse(FRONTEND / "index.html")


@app.get("/configuration")
def configuration():
    return editor_configuration()


@app.get("/school-logo", include_in_schema=False)
def school_logo() -> FileResponse:
    path = school_logo_path()
    if path is None:
        raise HTTPException(status_code=404, detail="El centro aún no ha incorporado su logotipo")
    return FileResponse(path, media_type="image/png")
