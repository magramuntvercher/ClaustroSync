"""Build the hard-constraint model and decode a feasible CP-SAT solution."""

from collections import Counter, defaultdict
from dataclasses import dataclass, replace

from ortools.sat.python import cp_model

from ..rules import Duty, Plan, Session, Slot, Subject, teaching_slots
from ..validation import Issue, PreparedPlan, eligible_teacher, requires_hour


def with_locked_teachers(plan: Plan) -> Plan:
    """A unique locked teacher fixes the remaining sessions of that relation."""
    locked = defaultdict(set)
    for session in plan.locked_sessions:
        if session.activity in Subject and session.group is not None and session.teacher is not None:
            locked[session.group, session.activity].add(session.teacher)
    assigned = plan.assigned_teachers.copy()
    for relation, teachers in locked.items():
        if len(teachers) == 1 and len(assigned.get(relation, ())) != 1:
            original = assigned.get(relation)
            if not original or teachers <= original:
                assigned[relation] = frozenset(teachers)
    return replace(plan, assigned_teachers=assigned)


def requirement_key(session: Session):
    if session.activity in Subject:
        return session.group, session.activity, None
    return session.role if session.activity == Duty.ROLE else None, session.activity, session.teacher


@dataclass(frozen=True)
class Placement:
    session: Session
    slot: Slot
    teacher: str | None
    selected: cp_model.IntVar | int
    generated: bool = False


class TimetableModel:
    def __init__(self, plan: Plan, prepared: PreparedPlan, *, optional_relations=frozenset()):
        self.plan = plan
        self.model = cp_model.CpModel()
        self.slots = teaching_slots(plan.period)
        self.enabled = sorted(name for name, teacher in plan.teachers.items() if teacher.enabled)
        self.placements: list[Placement] = []
        self.teacher_at = defaultdict(list)
        self.group_at = defaultdict(list)
        self.subject_at = defaultdict(list)
        self.role_at = defaultdict(list)
        self.requirements = {}
        self.optional_relations = optional_relations
        self.optional_demands = {}
        self.variables = []
        self.subject_counts = Counter()
        self.requested = 0
        self._build(prepared)

    def _record(self, placement: Placement) -> None:
        self.placements.append(placement)
        session, slot, teacher, selected = (
            placement.session, placement.slot, placement.teacher, placement.selected
        )
        if teacher is not None:
            self.teacher_at[teacher, slot].append(selected)
        if session.group is not None:
            self.group_at[session.group, slot].append(selected)
        if session.activity in Subject:
            self.subject_at[session.group, session.activity, slot].append(selected)
        if session.activity == Duty.ROLE:
            self.role_at[session.role, slot].append(selected)

    def _build(self, prepared: PreparedPlan) -> None:
        counts = Counter(map(requirement_key, prepared.sessions))
        self.subject_counts.update(
            {(group, subject): count for (group, subject, _), count in counts.items() if subject in Subject}
        )
        for (group, subject, _), count in prepared.required.items():
            if subject in Subject:
                self.subject_counts[group, subject] = count
        explicit = []
        for session in prepared.sessions:
            self.requested += 1
            if session.slot is not None and (
                session.teacher is not None or session.activity in {Duty.MEETING, Duty.BLOCK}
            ):
                self._record(Placement(session, session.slot, session.teacher, 1))
            else:
                explicit.append(session)

        fixed_teachers = set(self.teacher_at)
        fixed_groups = set(self.group_at)
        for session in explicit:
            self._demand(session, 1, fixed_teachers, fixed_groups)
        for (identity, activity, teacher), count in (prepared.required - counts).items():
            session = Session(
                f"{identity or teacher}: {activity}", activity,
                group=identity if activity in Subject else None,
                teacher=teacher, role=identity if activity == Duty.ROLE else None,
            )
            self.requested += count
            self._demand(session, count, fixed_teachers, fixed_groups, generated=True)

        for role_id, role in self.plan.roles.items():
            for slot in role.fixed_slots:
                terms = self.role_at[role_id, slot]
                if len(terms) != 1 or not isinstance(terms[0], int):
                    literal = self._assumption("fixed_role_conflict", f"{role_id}: {slot}")
                    self.model.add(sum(terms) == 1).only_enforce_if(literal)

        for occupancies in (self.teacher_at, self.group_at):
            for terms in occupancies.values():
                if len(terms) > 1:
                    self.model.add(sum(terms) <= 1)

        daily = defaultdict(list)
        for (group, subject, slot), terms in self.subject_at.items():
            daily[group, subject, slot.day].extend(terms)
        for terms in daily.values():
            if len(terms) > 2:
                # A daily maximum of two implies the consecutive maximum on that day.
                self.model.add(sum(terms) <= 2)

    def _assumption(self, code: str, detail: str, *, mandatory: bool = True) -> cp_model.IntVar:
        literal = self.model.new_bool_var(f"demand_{len(self.requirements)}")
        self.requirements[literal.index] = literal, Issue(code, detail)
        if mandatory:
            self.model.add_assumption(literal)
        return literal

    def _demand(self, session, count, fixed_teachers, fixed_groups, *, generated=False):
        relation = session.group, session.activity
        optional = generated and relation in self.optional_relations
        literal = self._assumption("conflicting_demand", f"{session.id} ({count})", mandatory=not optional)
        if optional:
            self.optional_demands[relation] = literal
        teachers = [session.teacher] if session.teacher is not None else self.enabled
        if session.activity in Subject:
            teachers = [teacher for teacher in teachers if eligible_teacher(self.plan, session, teacher)]
        options = []
        for slot, interval in self.slots.items():
            if session.slot is not None and session.slot != slot:
                continue
            if requires_hour(session) and interval.minutes != 60:
                continue
            if (session.group, slot) in fixed_groups:
                continue
            for teacher in teachers:
                if (teacher, slot) in fixed_teachers:
                    continue
                selected = self.model.new_bool_var(f"x{len(self.variables)}")
                self.variables.append(selected)
                options.append(selected)
                self._record(Placement(
                    session, slot, teacher, selected, generated,
                ))

        self.model.add(sum(options) == count).only_enforce_if(literal)
        self.model.add(sum(options) == 0).only_enforce_if(~literal)

    def decode(self, solver: cp_model.CpSolver) -> tuple[Session, ...]:
        used = {session.id for session in (*self.plan.sessions, *self.plan.locked_sessions)}
        used.update(p.session.id for p in self.placements if not p.generated)
        result = []
        for placement in self.placements:
            if not solver.value(placement.selected):
                continue
            session = placement.session
            name = session.id
            if placement.generated:
                name = f"@generated:{placement.selected.index}"
                while name in used:
                    name += "_"
                used.add(name)
            result.append(replace(session, id=name, slot=placement.slot, teacher=placement.teacher))
        return tuple(result)
