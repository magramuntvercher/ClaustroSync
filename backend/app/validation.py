"""Validate input plans and concrete schedules without searching for a solution."""

from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, replace
from itertools import pairwise

from .curriculum_config import WeeklySessions
from .rules import (
    GROUPS,
    Day,
    Duty,
    Period,
    Plan,
    Session,
    Slot,
    Subject,
    TimeRange,
    official_weekly_minutes,
    teacher_can_teach,
    teaching_slots,
)


type Requirement = tuple[str | None, Subject | Duty, str | None]
type Report = Callable[[str, str], None]
type ScheduledSubjects = dict[tuple[str, Day], dict[int, set[Subject]]]


@dataclass(frozen=True)
class Issue:
    code: str
    detail: str


def validate_weekly_sessions(config: WeeklySessions) -> list[Issue]:
    """Report weekly capacity errors by course before expanding to individual groups."""
    issues = []
    for period, grades in config.items():
        available = len(teaching_slots(period))
        for grade, subjects in grades.items():
            requested = sum(subjects.values())
            if requested > available:
                issues.append(Issue(
                    "curriculum_course_capacity",
                    f"{period}, {grade}.º: {requested} sesiones para {available} franjas "
                    f"semanales (exceso de {requested - available})",
                ))
    return issues


def validate_observed_timetables(period: Period, sessions: tuple[Session, ...]) -> list[Issue]:
    """Compare the subject counts of the three parallel groups in each source timetable."""
    if period not in Period:
        return [Issue("invalid_period", str(period))]
    slots = teaching_slots(period)
    counts: dict[str, Counter[Subject]] = defaultdict(Counter)
    occupied: set[tuple[str, Slot]] = set()
    issues = []
    for session in sessions:
        if session.activity not in Subject:
            continue
        if session.group not in GROUPS or session.slot not in slots:
            issues.append(Issue("invalid_observed_session", f"{period}: {session.id}"))
            continue
        key = session.group, session.slot
        if key in occupied:
            issues.append(Issue("duplicate_observed_slot", f"{period}, {session.group}: {session.slot}"))
            continue
        occupied.add(key)
        counts[session.group][session.activity] += 1

    for group in GROUPS:
        if group not in counts:
            issues.append(Issue("missing_observed_group", f"{period}: falta el horario de {group}"))

    for grade in sorted(set(GROUPS.values())):
        groups = tuple(group for group, year in GROUPS.items() if year == grade)
        if any(group not in counts for group in groups):
            continue
        for subject in Subject:
            by_group = {group: counts[group][subject] for group in groups}
            if len(set(by_group.values())) > 1:
                detail = ", ".join(f"{group}={count}" for group, count in by_group.items())
                issues.append(Issue("parallel_session_mismatch", f"{period}, {subject}: {detail}"))
    return issues


@dataclass(frozen=True)
class PreparedPlan:
    issues: list[Issue]
    sessions: list[Session]
    required: Counter[Requirement]


def validate_plan(plan: Plan, *, complete: bool = False) -> list[Issue]:
    return prepare_plan(plan, complete=complete).issues


def prepare_plan(plan: Plan, *, complete: bool = False, defer_role_slots: bool = False, check_pending: bool = True) -> PreparedPlan:
    issues: list[Issue] = []

    def report(code: str, detail: str) -> None:
        issues.append(Issue(code, detail))

    if plan.period not in Period:
        return PreparedPlan([Issue("invalid_period", str(plan.period))], [], Counter())
    slots = teaching_slots(plan.period)
    enabled = {name for name, teacher in plan.teachers.items() if teacher.enabled}
    tutored_groups = Counter(plan.tutors.values())
    tutors = set(tutored_groups)
    required: Counter[Requirement] = Counter()

    for group, teacher in plan.tutors.items():
        if group not in GROUPS or teacher not in plan.teachers:
            report("invalid_tutor", f"{group}: {teacher}")

    for teacher, count in tutored_groups.items():
        if count > 1:
            report("multiple_tutor_groups", f"{teacher}: máximo un grupo de tutoría")

    curriculum_totals: Counter[str] = Counter()
    for key, value in plan.curriculum.items():
        group, subject = key
        load = plan.curriculum_load(key)
        if (
            load is None
            or type(load.weekly_minutes_required) is not int
            or type(load.sessions_required) is not int
            or load.sessions_required < 0
        ):
            report("invalid_curriculum", f"{group}, {subject}: {value}")
            continue
        official = official_weekly_minutes(GROUPS[group], subject)
        if load.weekly_minutes_required != official:
            report(
                "invalid_curriculum_minutes",
                f"{group}, {subject}: {load.weekly_minutes_required} min, carga oficial {official} min",
            )
        required[group, subject, None] = load.sessions_required
        curriculum_totals[group] += load.sessions_required

    for group, count in curriculum_totals.items():
        if count > len(slots):
            report(
                "curriculum_group_capacity",
                f"{group}: {count} sesiones curriculares para {len(slots)} franjas semanales",
            )

    sessions = _with_locks(plan, complete, report)
    _check_preassignments(plan, sessions, enabled, required, report)

    for teacher in tutors & enabled:
        required[None, Duty.MATERIAL, teacher] = 1
        required[None, Duty.PARENTS, teacher] = 1
    for teacher, config in plan.teachers.items():
        if config.specialist_material and not config.specialties:
            report("invalid_specialist_material", teacher)
        if teacher not in enabled:
            continue
        if teacher not in tutors and config.specialist_material and config.specialties:
            required[None, Duty.MATERIAL, teacher] = 1
        if config.tiene_dictamen:
            required[None, Duty.DICTAMEN, teacher] = 1

    for role_id, role in plan.roles.items():
        if (
            role.teacher not in enabled
            or not len(set(role.fixed_slots)) == len(role.fixed_slots) <= role.total_sessions
            or any(slot not in slots for slot in role.fixed_slots)
        ):
            report("invalid_role", role_id)
            continue
        required[role_id, Duty.ROLE, role.teacher] = role.total_sessions
        scheduled = {
            session.slot for session in sessions
            if session.activity == Duty.ROLE and session.role == role_id
            and session.teacher == role.teacher
        }
        unplaced = sorted(
            (
                session for session in sessions
                if session.activity == Duty.ROLE and session.role == role_id
                and session.teacher == role.teacher and session.slot is None
            ),
            key=lambda session: not requires_hour(session),
        )
        for slot in role.fixed_slots:
            if slot not in scheduled:
                if complete:
                    report("missing_fixed_role", f"{role_id}: {slot}")
                elif defer_role_slots and unplaced:
                    # The solver must match flexible role sessions to the required slots jointly.
                    if any(session.teacher == role.teacher and session.slot == slot for session in sessions):
                        report("fixed_role_conflict", f"{role_id}, {role.teacher}: {slot}")
                    continue
                else:
                    candidate = next(
                        (session for session in unplaced
                         if not requires_hour(session) or slots[slot].minutes == 60),
                        None,
                    )
                    if candidate is None:
                        sessions.append(Session(
                            f"{role_id} ({slot})", Duty.ROLE, teacher=role.teacher,
                            slot=slot, role=role_id,
                        ))
                    else:
                        unplaced.remove(candidate)
                        sessions[sessions.index(candidate)] = replace(candidate, slot=slot)

    teacher_busy: set[tuple[str, Slot]] = set()
    group_busy: set[tuple[str, Slot]] = set()
    placed: Counter[Requirement] = Counter()
    declared = placed.copy()
    pending: Counter[Session] = Counter()
    daily_subjects: Counter[tuple[str, Day, Subject]] = Counter()
    subjects_by_group_day: ScheduledSubjects = defaultdict(
        lambda: defaultdict(set)
    )

    for session in sessions:
        is_subject = session.activity in Subject
        is_fixed = session.activity in {Duty.MEETING, Duty.BLOCK}
        has_valid_slot = session.slot in slots
        if session.group is not None and session.group not in GROUPS:
            report("invalid_group", session.id)
        if session.teacher is not None and session.teacher not in enabled:
            report("unavailable_teacher", session.id)
        if session.slot is not None and not has_valid_slot:
            report("invalid_slot", session.id)
        if is_fixed and (not has_valid_slot or not (session.group or session.teacher)):
            report("invalid_reservation", session.id)
        if session.manual_exception and (not is_subject or session.teacher is None):
            report("invalid_exception", session.id)
        if has_valid_slot and requires_hour(session) and slots[session.slot].minutes != 60:
            report("duration", session.id)

        key = None
        if is_subject:
            if session.group is None:
                report("missing_group", session.id)
            key = (session.group, session.activity, None)
        elif session.activity in {Duty.MATERIAL, Duty.PARENTS, Duty.DICTAMEN, Duty.ROLE}:
            identity = session.role if session.activity == Duty.ROLE else None
            key = (identity, session.activity, session.teacher)
            if session.teacher is None or key not in required:
                report("unconfigured_duty", session.id)
        elif session.activity not in Duty:
            report("invalid_activity", session.id)

        assigned = session.teacher is not None or is_fixed
        if is_subject and session.teacher is not None and not eligible_teacher(plan, session, session.teacher):
            report("ineligible_teacher", session.id)
        if complete and (not has_valid_slot or not assigned):
            report("incomplete_session", session.id)

        if key is not None:
            declared[key] += 1
            if has_valid_slot and assigned:
                placed[key] += 1
        if not is_fixed and (session.slot is None or not assigned):
            pending[session] += 1

        if has_valid_slot:
            if session.teacher is not None:
                resource = (session.teacher, session.slot)
                if resource in teacher_busy:
                    report("teacher_overlap", session.id)
                teacher_busy.add(resource)
            if session.group is not None:
                resource = (session.group, session.slot)
                if resource in group_busy:
                    report("group_overlap", session.id)
                group_busy.add(resource)
                if is_subject:
                    daily_subjects[session.group, session.slot.day, session.activity] += 1
                    subjects_by_group_day[session.group, session.slot.day][session.slot.number].add(
                        session.activity
                    )

    for (group, day, subject), count in daily_subjects.items():
        if count > 2:
            report("daily_subject_limit", f"{group}, {day.name}: {subject}, {count} sesiones")

    consecutive = _consecutive_triples(slots)
    for (group, day), subjects in subjects_by_group_day.items():
        for first, middle, last in consecutive[day]:
            for subject in sorted(subjects[first] & subjects[middle] & subjects[last]):
                report("three_consecutive", f"{group}, {day.name}, S{first}: {subject}")

    for (identity, activity, teacher), count in required.items():
        key = (identity, activity, teacher)
        if complete and placed[key] < count:
            report("missing_required_sessions", f"{key}: {placed[key]}/{count}")
        if declared[key] > count:
            code = "excess_duty_sessions" if activity in Duty else "excess_curriculum_sessions"
            report(code, f"{key}: {declared[key]}/{count}")
        if not complete and declared[key] < count:
            missing = count - declared[key]
            session = Session(
                f"{identity or teacher}: {activity}", activity,
                group=identity if activity in Subject else None, teacher=teacher,
                role=identity if activity == Duty.ROLE else None,
            )
            pending[session] += missing

    if not complete and check_pending:
        _check_pending(
            plan, pending, enabled, slots, teacher_busy, group_busy,
            daily_subjects, report,
        )
    return PreparedPlan(issues, sessions, required)


def _with_locks(plan: Plan, complete: bool, report: Report) -> list[Session]:
    sessions = {}
    for session in plan.sessions:
        if session.id in sessions:
            report("duplicate_session", session.id)
        sessions[session.id] = session

    seen_locks = set()
    for lock in plan.locked_sessions:
        if lock.id in seen_locks:
            report("duplicate_lock", lock.id)
        seen_locks.add(lock.id)
        if lock.teacher is None or lock.slot is None:
            report("incomplete_lock", lock.id)
        teacher = plan.teachers.get(lock.teacher)
        if teacher is not None and not teacher.enabled:
            report(
                "disabled_locked_teacher",
                f"{lock.id}: {lock.teacher} está deshabilitado. Quita el bloqueo o cambia el profesor.",
            )
        supplied = sessions.get(lock.id)
        if supplied is None and complete:
            report("missing_lock", lock.id)
        if supplied is not None and supplied != lock:
            report("changed_lock", lock.id)
        sessions[lock.id] = lock
    return list(sessions.values())


def _check_preassignments(
    plan: Plan,
    sessions: list[Session],
    enabled: set[str],
    required: Counter[Requirement],
    report: Report,
) -> None:
    manual_exceptions = Counter(
        (session.group, session.activity, session.teacher)
        for session in sessions if session.manual_exception
    )
    for (group, subject), teachers in plan.assigned_teachers.items():
        if group not in GROUPS or subject not in Subject:
            report("invalid_assignment", f"{group}, {subject}: {sorted(teachers)}")
            continue
        if len(teachers) != 1:
            if not teachers <= enabled:
                report("invalid_assignment", f"{group}, {subject}: {sorted(teachers - enabled)}")
            continue
        teacher = next(iter(teachers))
        assignment = f"{group}, {subject}: {teacher}"
        if teacher not in enabled:
            report("unavailable_preassigned_teacher", f"{assignment} no está habilitado")
        elif not teacher_can_teach(plan, teacher, group, subject):
            count = max(1, required[group, subject, None])
            if manual_exceptions[group, subject, teacher] < count:
                report("ineligible_preassigned_teacher", f"{assignment} incumple las reglas de docencia")


def requires_hour(session: Session) -> bool:
    return session.requires_60_minutes or session.activity == Duty.DICTAMEN


def eligible_teacher(plan: Plan, session: Session, teacher: str) -> bool:
    assigned = plan.assigned_teachers.get((session.group, session.activity), frozenset())
    if assigned and teacher not in assigned and (len(assigned) == 1 or not session.manual_exception):
        return False
    return teacher_can_teach(
        plan, teacher, session.group, session.activity,
        manual_exception=session.manual_exception,
    )


def _consecutive_triples(slots: dict[Slot, TimeRange]) -> dict[Day, list[tuple[int, int, int]]]:
    triples = {}
    for day in Day:
        day_slots = [slot for slot in slots if slot.day == day]
        triples[day] = [
            (first.number, middle.number, last.number)
            for first, middle, last in zip(day_slots, day_slots[1:], day_slots[2:])
            if all(slots[a].end == slots[b].start for a, b in pairwise((first, middle, last)))
        ]
    return triples


def _check_pending(
    plan: Plan,
    pending: Counter[Session],
    enabled: set[str],
    slots: dict[Slot, TimeRange],
    teacher_busy: set[tuple[str, Slot]],
    group_busy: set[tuple[str, Slot]],
    daily_subjects: Counter[tuple[str, Day, Subject]],
    report: Report,
) -> None:
    teacher_demands = Counter()
    group_demands = Counter()
    subject_demands = Counter()
    subject_days = defaultdict(set)
    for session, quantity in pending.items():
        teachers = enabled if session.teacher is None else enabled & {session.teacher}
        if session.activity in Subject:
            teachers = {teacher for teacher in teachers if eligible_teacher(plan, session, teacher)}
        candidate_slots = {
            slot for slot, interval in slots.items()
            if (session.slot is None or slot == session.slot)
            and (not requires_hour(session) or interval.minutes == 60)
            and (session.slot is not None or (session.group, slot) not in group_busy)
            and (
                session.slot is not None
                or session.activity not in Subject
                or daily_subjects[session.group, slot.day, session.activity] < 2
            )
        }
        options = {
            (teacher, slot) for teacher in teachers for slot in candidate_slots
            if (teacher, slot) not in teacher_busy
        }
        if not options:
            if not teachers:
                detail = "sin docente habilitado y autorizado"
            elif requires_hour(session):
                detail = "sin franja disponible de 60 minutos"
            else:
                detail = "sin franja compatible con la disponibilidad del docente y del grupo"
            report("no_available_placement", f"{session.id}: {detail}")
            continue
        available_teachers = {teacher for teacher, _ in options}
        if len(available_teachers) == 1:
            teacher = next(iter(available_teachers))
            teacher_demands[teacher, frozenset(slot for _, slot in options)] += quantity
        if session.group is not None and session.slot is None:
            group_demands[session.group, frozenset(slot for _, slot in options)] += quantity
            if session.activity in Subject:
                key = (session.group, session.activity)
                subject_demands[key] += quantity
                subject_days[key].update(slot.day for _, slot in options)

    for (group, subject), count in subject_demands.items():
        capacity = sum(2 - daily_subjects[group, day, subject] for day in subject_days[group, subject])
        if count > capacity:
            report("daily_subject_capacity", f"{group}, {subject}: {count}/{capacity}")

    for resource_type, demands in (("teacher", teacher_demands), ("group", group_demands)):
        available_by_resource = defaultdict(set)
        for resource, options in demands:
            available_by_resource[resource].update(options)
        bounds = set(demands) | {
            (resource, frozenset(options)) for resource, options in available_by_resource.items()
        }
        failures = {}
        for resource, options in bounds:
            count = sum(
                total for (other, subset), total in demands.items()
                if other == resource and subset <= options
            )
            if count > len(options):
                failures.setdefault(resource, set()).add((count, len(options)))
        for resource, capacity in sorted(failures.items()):
            count, available = max(capacity, key=lambda limit: (limit[0] - limit[1], limit))
            report(f"{resource_type}_capacity", f"{resource}: {count}/{available}")
