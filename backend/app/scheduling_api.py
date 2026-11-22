"""HTTP input models for validation and scheduling."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator

from .curriculum_config import curriculum_for_period, load_weekly_sessions
from .rules import CurriculumLoad, Period, Plan, Role, Session, Subject, Teacher


class CurriculumEntry(BaseModel):
    group: str
    subject: Subject
    sessions_required: Annotated[int, Field(strict=True, ge=0)]
    weekly_minutes_required: Annotated[int, Field(strict=True, ge=0)] | None = None


class TeacherAssignment(BaseModel):
    group: str
    subject: Subject
    teachers: frozenset[str]


class PlanRequest(BaseModel):
    require_teacher_coverage: bool = False
    prefer_group_tutors: bool = False
    period: Period | Literal["octmay", "sepjun"]
    teachers: dict[str, Teacher] = Field(default_factory=dict)
    tutors: dict[str, str] = Field(default_factory=dict)
    curriculum: list[CurriculumEntry] | None = None
    assigned_teachers: list[TeacherAssignment] = Field(default_factory=list)
    roles: dict[str, Role] = Field(default_factory=dict)
    sessions: tuple[Session, ...] = ()
    locked_sessions: tuple[Session, ...] = ()

    @model_validator(mode="after")
    def check_unique_relations(self):
        for entries in (self.curriculum or [], self.assigned_teachers):
            keys = {(entry.group, entry.subject) for entry in entries}
            if len(keys) != len(entries):
                raise ValueError("Cada relación grupo-asignatura solo puede declararse una vez por lista")
        return self

    def to_plan(self) -> Plan:
        period = Period({"octmay": Period.OCTOBER_MAY, "sepjun": Period.SEPTEMBER_JUNE}.get(
            self.period, self.period
        ))
        curriculum = (
            curriculum_for_period(load_weekly_sessions(), period)
            if self.curriculum is None else {
                (entry.group, entry.subject): (
                    entry.sessions_required if entry.weekly_minutes_required is None else
                    CurriculumLoad(entry.weekly_minutes_required, entry.sessions_required)
                )
                for entry in self.curriculum
            }
        )
        return Plan(
            period, teachers=self.teachers, tutors=self.tutors, curriculum=curriculum,
            assigned_teachers={(entry.group, entry.subject): entry.teachers for entry in self.assigned_teachers},
            roles=self.roles, sessions=self.sessions, locked_sessions=self.locked_sessions,
        )


class SolveRequest(PlanRequest):
    time_limit_seconds: Annotated[float, Field(ge=0, le=120, allow_inf_nan=False)] = 10
    workers: Annotated[int, Field(strict=True, ge=1, le=8)] = 4
    optimize: bool = True
