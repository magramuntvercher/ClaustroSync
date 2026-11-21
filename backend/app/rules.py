"""School scheduling data and teacher eligibility, independent of the solver."""

from collections import Counter
from dataclasses import dataclass, field
from datetime import time
from enum import IntEnum, StrEnum


GROUPS = {f"{grade}.º{letter}": grade for grade in range(1, 7) for letter in "ABC"}


class Subject(StrEnum):
    LENGUA = "Lengua"
    VALENCIANO = "Valenciano"
    MATEMATICAS = "Matemáticas"
    TUTORIA = "Tutoría"
    MEDIO = "Conocimiento del Medio"
    INGLES = "Inglés"
    EF = "EF"
    PLASTICA = "Plástica"
    MUSICA = "Música"
    RELIGION = "Religión"
    LECTURA = "Lectura"
    VALORES = "Valores Cívicos y Éticos"
    LIBRE_DISPOSICION = "Libre disposición"


# Columns correspond to grades 1 through 6. None means there is no official entry.
_OFFICIAL_MINUTES = {
    Subject.MEDIO: (135, 135, 135, 180, 135, 180),
    Subject.MUSICA: (90, 90, 90, 90, 90, 90),
    Subject.PLASTICA: (45, 45, 45, 45, 45, 45),
    Subject.EF: (135, 135, 135, 135, 135, 135),
    Subject.VALENCIANO: (225, 225, 180, 180, 180, 180),
    Subject.LENGUA: (225, 225, 180, 180, 180, 180),
    Subject.INGLES: (135, 135, 135, 135, 135, 135),
    Subject.MATEMATICAS: (225, 225, 225, 225, 225, 225),
    Subject.RELIGION: (90, 90, 90, 45, 90, 45),
    Subject.TUTORIA: (45, 45, 45, 45, 45, 45),
    Subject.LECTURA: (None, None, 90, 90, None, None),
    Subject.VALORES: (None, None, None, None, 45, 45),
    Subject.LIBRE_DISPOSICION: (None, None, None, None, 45, 45),
}


def official_weekly_minutes(grade: int, subject: Subject) -> int | None:
    minutes = _OFFICIAL_MINUTES.get(subject)
    if minutes is None or type(grade) is not int or not 1 <= grade <= 6:
        return None
    return minutes[grade - 1]


SPECIALIST_SUBJECTS = frozenset(
    {Subject.INGLES, Subject.PLASTICA, Subject.EF, Subject.MUSICA}
)


class Duty(StrEnum):
    MATERIAL = "MATERIAL"
    PARENTS = "ATENCIÓN PADRES"
    DICTAMEN = "Dictamen"
    ROLE = "Cargo o coordinación"
    MEETING = "Reunión"
    BLOCK = "Bloqueo"
    SUBSTITUTE = "Sustitución"


class Period(StrEnum):
    SEPTEMBER_JUNE = "Septiembre/Junio"
    OCTOBER_MAY = "Octubre/Mayo"


class Day(IntEnum):
    MONDAY = 1
    TUESDAY = 2
    WEDNESDAY = 3
    THURSDAY = 4
    FRIDAY = 5


@dataclass(frozen=True)
class Slot:
    day: Day
    number: int


@dataclass(frozen=True)
class TimeRange:
    start: time
    end: time

    @property
    def minutes(self) -> int:
        return (self.end.hour - self.start.hour) * 60 + self.end.minute - self.start.minute


def teaching_slots(period: Period) -> dict[Slot, TimeRange]:
    morning = ("08:45", "09:30"), ("09:30", "10:15")
    slots = {}
    for day in Day:
        if period == Period.SEPTEMBER_JUNE:
            times = morning + (("10:45", "11:45"), ("11:45", "12:45"))
        else:
            times = morning + (("10:45", "11:30"), ("11:30", "12:30"))
            if day == Day.THURSDAY:
                times += (("14:45", "15:25"), ("15:25", "16:05"), ("16:05", "16:45"))
            elif day == Day.FRIDAY:
                times += (("12:30", "13:15"),)
            else:
                times += (("14:45", "15:45"), ("15:45", "16:45"))
        for number, (start, end) in enumerate(times, start=1):
            slots[Slot(day, number)] = TimeRange(time.fromisoformat(start), time.fromisoformat(end))
    return slots


type CurriculumKey = tuple[str, Subject]


@dataclass(frozen=True)
class CurriculumLoad:
    weekly_minutes_required: int
    sessions_required: int


@dataclass(frozen=True)
class CurriculumProgress:
    weekly_minutes_required: int
    sessions_required: int
    scheduled_minutes: int

    @property
    def difference_minutes(self) -> int:
        return self.scheduled_minutes - self.weekly_minutes_required


@dataclass(frozen=True)
class Teacher:
    enabled: bool = True
    courses: frozenset[int] = frozenset()
    subjects: frozenset[Subject] = frozenset()
    specialties: frozenset[Subject] = frozenset()
    specialist_material: bool = False
    priorities: frozenset[CurriculumKey] = frozenset()
    tiene_dictamen: bool = False


@dataclass(frozen=True)
class Session:
    id: str
    activity: Subject | Duty
    group: str | None = None
    teacher: str | None = None
    slot: Slot | None = None
    manual_exception: bool = False
    requires_60_minutes: bool = False
    role: str | None = None


@dataclass(frozen=True)
class Role:
    teacher: str
    total_sessions: int
    fixed_slots: tuple[Slot, ...] = ()


@dataclass(frozen=True)
class Plan:
    period: Period
    teachers: dict[str, Teacher] = field(default_factory=dict)
    tutors: dict[str, str] = field(default_factory=dict)
    curriculum: dict[CurriculumKey, CurriculumLoad | int] = field(default_factory=dict)
    assigned_teachers: dict[CurriculumKey, frozenset[str]] = field(default_factory=dict)
    roles: dict[str, Role] = field(default_factory=dict)
    sessions: tuple[Session, ...] = ()
    locked_sessions: tuple[Session, ...] = ()

    def curriculum_load(self, key: CurriculumKey) -> CurriculumLoad | None:
        """Read the explicit load or attach official minutes to a legacy session count."""
        group, subject = key
        minutes = official_weekly_minutes(GROUPS.get(group, 0), subject)
        value = self.curriculum.get(key)
        if minutes is None:
            return None
        if isinstance(value, CurriculumLoad):
            return value
        if type(value) is int:
            return CurriculumLoad(weekly_minutes_required=minutes, sessions_required=value)
        return None


def curriculum_progress(plan: Plan) -> dict[CurriculumKey, CurriculumProgress]:
    """Summarize configured curriculum, including slots with a teacher still pending."""
    slots = teaching_slots(plan.period)
    scheduled_minutes: Counter[CurriculumKey] = Counter()
    # A lock is authoritative and may also appear in the scheduled sessions.
    sessions = {session.id: session for session in (*plan.sessions, *plan.locked_sessions)}
    for session in sessions.values():
        slot = slots.get(session.slot)
        if slot is not None and session.group in GROUPS and session.activity in Subject:
            scheduled_minutes[session.group, session.activity] += slot.minutes

    return {
        key: CurriculumProgress(
            weekly_minutes_required=load.weekly_minutes_required,
            sessions_required=load.sessions_required,
            scheduled_minutes=scheduled_minutes[key],
        )
        for key in plan.curriculum
        if (load := plan.curriculum_load(key)) is not None
    }


def teacher_can_teach(
    plan: Plan, teacher_id: str, group: str, subject: Subject, *, manual_exception: bool = False
) -> bool:
    teacher = plan.teachers.get(teacher_id)
    if teacher is None or not teacher.enabled or group not in GROUPS:
        return False
    if manual_exception:
        return True

    tutor = plan.tutors.get(group)
    if subject == Subject.TUTORIA:
        return teacher_id == tutor
    if subject in {Subject.LENGUA, Subject.MATEMATICAS}:
        if teacher_id == tutor:
            return True
        if teacher_id in plan.tutors.values():
            return False

    return GROUPS[group] in teacher.courses and subject in (teacher.subjects | teacher.specialties)
