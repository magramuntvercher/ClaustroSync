"""Construct a quick, independently validated incumbent for teacher allocation."""

from collections import Counter, defaultdict
from dataclasses import dataclass, replace

from .rules import SPECIALIST_SUBJECTS, Subject
from .solver.model import requirement_key
from .validation import validate_plan


@dataclass(frozen=True)
class Witness:
    selected: set[int]

    def value(self, variable):
        return variable if isinstance(variable, int) else int(variable.index in self.selected)


def greedy_witness(plan, timetable, prepared, choices, unresolved, baseline=None):
    required = prepared.required - Counter(map(requirement_key, prepared.sessions))
    grouped = defaultdict(lambda: defaultdict(list))
    teachers_busy = defaultdict(set)
    groups_busy = defaultdict(set)
    daily = Counter()
    selected = set()

    def add(placement):
        row, teacher, slot = placement.session, placement.teacher, placement.slot
        if teacher is not None:
            teachers_busy[teacher].add(slot)
        if row.group is not None:
            groups_busy[row.group].add(slot)
        if row.activity in Subject:
            daily[row.group, row.activity, slot.day] += 1
        if not isinstance(placement.selected, int):
            selected.add(placement.selected.index)

    for placement in timetable.placements:
        if isinstance(placement.selected, int):
            add(placement)
        else:
            relation = placement.session.group, placement.session.activity
            if baseline is not None and not (placement.generated and relation in unresolved):
                if baseline.value(placement.selected):
                    add(placement)
                continue
            grouped[placement.session, placement.generated][placement.teacher].append(placement)

    permitted = {relation: {teacher for teacher, _ in options} for relation, options in choices.items()}

    def demand_order(item):
        (row, generated), options = item
        relation = row.group, row.activity
        optional = generated and relation in unresolved
        count = required[requirement_key(row)] if generated else 1
        priority = (
            0 if row.activity in SPECIALIST_SUBJECTS else
            1 if row.activity in {Subject.TUTORIA, Subject.LENGUA, Subject.MATEMATICAS} else 2
        )
        return optional, priority if optional else 0, sum(map(len, options.values())) / count, -count, row.id

    assignments = {}
    for (row, generated), options in sorted(grouped.items(), key=demand_order):
        relation = row.group, row.activity
        optional = generated and relation in unresolved
        count = required[requirement_key(row)] if generated else 1
        role = plan.roles.get(row.role)
        candidates = sorted(options, key=lambda teacher: (
            row.activity in SPECIALIST_SUBJECTS and row.activity not in plan.teachers[teacher].specialties,
            len(teachers_busy[teacher]), teacher,
        ))
        for teacher in candidates:
            if optional and teacher not in permitted.get(relation, ()):
                continue
            local = Counter()
            chosen = []
            for placement in sorted(options[teacher], key=lambda item: (
                role is None or item.slot not in role.fixed_slots, item.slot.day, item.slot.number,
            )):
                slot = placement.slot
                if slot in teachers_busy[teacher] or slot in groups_busy[row.group]:
                    continue
                if row.activity in Subject and daily[row.group, row.activity, slot.day] + local[slot.day] >= 2:
                    continue
                chosen.append(placement)
                local[slot.day] += 1
                if len(chosen) == count:
                    break
            if len(chosen) == count:
                for placement in chosen:
                    add(placement)
                if optional:
                    assignments[relation] = teacher
                break
        else:
            if not optional:
                return None, {}

    witness = Witness(selected)
    covered = replace(
        plan, curriculum={key: load for key, load in plan.curriculum.items()
                          if key not in unresolved or key in assignments},
        sessions=timetable.decode(witness),
    )
    return (witness, assignments) if not validate_plan(covered, complete=True) else (None, {})


def occupied_slots(timetable, witness):
    busy = defaultdict(set)
    if witness is not None:
        for placement in timetable.placements:
            if placement.teacher is not None and witness.value(placement.selected):
                busy[placement.teacher].add(placement.slot)
    return busy
