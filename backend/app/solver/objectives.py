"""Lexicographic objectives and metrics for the same timetable."""

from collections import Counter, defaultdict
from dataclasses import asdict
from itertools import pairwise

from ..optimization_preferences import Preference, QualityMetrics, assignment_preference_metrics
from ..rules import GROUPS, SPECIALIST_SUBJECTS, Day, Duty, Period, Subject, teacher_can_teach, teaching_slots


def afternoon(slot):
    return slot.day != Day.FRIDAY and slot.number >= 5


def consecutive(slots):
    return [(first, second) for first, second in pairwise(slots)
            if first.day == second.day and slots[first].end == slots[second].start]


def parallel_buckets(minutes):
    parallels = defaultdict(list)
    for (group, subject), total in minutes.items():
        parallels[GROUPS[group], subject].append(total)
    return parallels.values()


def quality_metrics(plan, sessions, preferences):
    slots = teaching_slots(plan.period)
    minutes = {key: 0 for key in plan.curriculum}
    subject_slots = defaultdict(set)
    occupied = Counter()
    for session in sessions:
        if session.teacher is not None and session.activity != Duty.SUBSTITUTE:
            occupied[session.slot] += 1
        if session.activity in Subject:
            key = session.group, session.activity
            subject_slots[key].add(session.slot)
            if key in minutes:
                minutes[key] += slots[session.slot].minutes
    daily_repeats = afternoon_only = imbalance = languages = math = pe = 0
    pairs = consecutive(slots)
    for (group, subject), assigned in subject_slots.items():
        daily_repeats += len(assigned) - len({slot.day for slot in assigned})
        if plan.period == Period.OCTOBER_MAY:
            later = sum(afternoon(slot) for slot in assigned)
            afternoon_only += later == len(assigned)
            factor = preferences.balance_three_plus_multiplier if len(assigned) >= 3 else 1
            imbalance += abs(len(assigned) - 2 * later) * factor
        if subject in {Subject.LENGUA, Subject.VALENCIANO, Subject.MATEMATICAS}:
            doubles = sum(first in assigned and second in assigned for first, second in pairs)
            if subject == Subject.MATEMATICAS:
                math += doubles
            else:
                languages += doubles
        if subject == Subject.EF and GROUPS[group] >= 3:
            pe += sum(slot.number == 3 for slot in assigned)

    enabled = sum(teacher.enabled for teacher in plan.teachers.values())
    return QualityMetrics(
        official_minutes_deviation=sum(
            abs(value - plan.curriculum_load(key).weekly_minutes_required)
            for key, value in minutes.items()
        ),
        max_parallel_gap_minutes=max((max(group) - min(group) for group in parallel_buckets(minutes)), default=0),
        same_day_repeats=daily_repeats,
        afternoon_only_subjects=afternoon_only,
        morning_afternoon_imbalance=imbalance,
        language_doubles=languages,
        math_doubles=math,
        pe_after_recess=pe,
        slots_without_substitute=sum(occupied[slot] == enabled for slot in slots),
        **asdict(assignment_preference_metrics(plan, sessions)),
    )


def add_objectives(timetable, preferences):
    """Add exact integer expressions for the eleven metrics after feasibility."""
    plan, model, slots = timetable.plan, timetable.model, timetable.slots
    week_minutes = sum(interval.minutes for interval in slots.values())
    terms = defaultdict(list)

    def max_of(expressions, upper):
        result = model.new_int_var(0, upper, "")
        model.add_max_equality(result, expressions)
        return result

    def absolute(expression, upper, lower=0):
        result = model.new_int_var(lower, upper, "")
        model.add_abs_equality(result, expression)
        return result

    def above(expression, limit):
        result = model.new_bool_var("")
        model.add(expression >= limit).only_enforce_if(result)
        model.add(expression < limit).only_enforce_if(~result)
        return result

    by_relation = defaultdict(dict)
    for (group, subject, slot), placement in timetable.subject_at.items():
        by_relation[group, subject][slot] = sum(placement)

    minutes = {}
    by_group_cost = defaultdict(list)
    for key in plan.curriculum:
        duration = sum(value * slots[slot].minutes for slot, value in by_relation[key].items())
        minutes[key] = model.new_int_var(0, week_minutes, "")
        model.add(minutes[key] == duration)
        official = plan.curriculum_load(key).weekly_minutes_required
        # A relaxed subset sum still gives a lower bound on the best possible deviation.
        count = timetable.subject_counts[key]
        totals = [set() for _ in range(count + 1)]
        totals[0].add(0)
        for slot in by_relation[key]:
            for quantity in range(count, 0, -1):
                totals[quantity].update(value + slots[slot].minutes for value in totals[quantity - 1])
        lower = min((abs(value - official) for value in totals[count]), default=0)
        cost = absolute(minutes[key] - official, max(week_minutes, official), lower)
        terms[Preference.OFFICIAL_MINUTES].append(cost)
        by_group_cost[key[0]].append((cost, official, count))

    for costs in by_group_cost.values():
        if sum(count for _, _, count in costs) == len(slots):
            # A fully occupied group spends exactly the sum of the week's slot lengths.
            model.add(sum(cost for cost, _, _ in costs) >= abs(
                week_minutes - sum(official for _, official, _ in costs)
            ))

    gaps = []
    for parallels in parallel_buckets(minutes):
        if len(parallels) >= 2:
            maximum = max_of(parallels, week_minutes)
            minimum = model.new_int_var(0, week_minutes, "")
            model.add_min_equality(minimum, parallels)
            gaps.append(maximum - minimum - preferences.parallel_target_minutes)
    terms[Preference.PARALLEL_GAP].append(max_of([0, *gaps], week_minutes) if gaps else 0)

    pairs = consecutive(slots)
    for (group, subject), occupancy in by_relation.items():
        if not occupancy:
            continue
        by_day = defaultdict(list)
        for slot, value in occupancy.items():
            by_day[slot.day].append(value)
            if subject == Subject.EF and GROUPS[group] >= 3 and slot.number == 3:
                terms[Preference.PE_AFTER_RECESS].append(value)
        for values in by_day.values():
            if len(values) >= 2:
                terms[Preference.SAME_DAY_REPEATS].append(above(sum(values), 2))
        if plan.period == Period.OCTOBER_MAY:
            count = timetable.subject_counts[group, subject]
            morning = sum(value for slot, value in occupancy.items() if not afternoon(slot))
            if count:
                terms[Preference.AFTERNOON_ONLY].append(1 - above(morning, 1))
                factor = preferences.balance_three_plus_multiplier if count >= 3 else 1
                terms[Preference.MORNING_AFTERNOON].append(factor * absolute(2 * morning - count, count))
        if subject in {Subject.LENGUA, Subject.VALENCIANO, Subject.MATEMATICAS}:
            preference = Preference.MATH_DOUBLES if subject == Subject.MATEMATICAS else Preference.LANGUAGE_DOUBLES
            for first, second in pairs:
                if first in occupancy and second in occupancy:
                    terms[preference].append(above(occupancy[first] + occupancy[second], 2))

    unavailable = defaultdict(list)
    for placement in timetable.placements:
        if placement.teacher is not None and placement.session.activity != Duty.SUBSTITUTE:
            unavailable[placement.slot].append(placement.selected)
    for slot in slots:
        terms[Preference.SUBSTITUTE_COVERAGE].append(above(sum(unavailable[slot]), len(timetable.enabled)))

    fixed = {session.id for session in (*plan.sessions, *plan.locked_sessions) if session.teacher is not None}
    specialist_possible = {
        (group, subject)
        for group, subject in by_relation
        if subject in SPECIALIST_SUBJECTS and any(
            subject in teacher.specialties and teacher_can_teach(plan, name, group, subject)
            for name, teacher in plan.teachers.items()
        )
    }
    tutor_hours = defaultdict(list)
    for placement in timetable.placements:
        session, teacher = placement.session, placement.teacher
        relation = session.group, session.activity
        if (
            relation in specialist_possible and session.id not in fixed and not session.manual_exception
            and len(plan.assigned_teachers.get(relation, ())) != 1
            and session.activity not in plan.teachers[teacher].specialties
        ):
            terms[Preference.SPECIALIST_ASSIGNMENT].append(placement.selected)
        if session.activity in {Duty.MATERIAL, Duty.PARENTS} and slots[placement.slot].minutes == 60:
            tutor_hours[teacher].append(placement.selected)
    for tutor in set(plan.tutors.values()) & set(timetable.enabled):
        terms[Preference.TUTOR_HOUR].append(1 - above(sum(tutor_hours[tutor]), 1))

    # Positive weights scale reporting only and leave each stage's optimum unchanged.
    return {preference: sum(terms[preference]) for preference in Preference}
