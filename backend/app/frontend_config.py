"""Read-only configuration for the scheduling editor."""

from .activity_palette import activity_palette
from .centre_config import current_school_year, load_centre_defaults, school_logo_path
from .curriculum_config import load_weekly_sessions
from .rules import GROUPS, SPECIALIST_SUBJECTS, Period, Subject, official_weekly_minutes, teaching_slots


def editor_configuration():
    counts = load_weekly_sessions()
    centre = load_centre_defaults()
    periods = {}
    for key, period in (("octmay", Period.OCTOBER_MAY), ("sepjun", Period.SEPTEMBER_JUNE)):
        periods[key] = {
            "label": period.value,
            "slots": [
                {
                    "day": slot.day, "number": slot.number,
                    "start": interval.start.isoformat(timespec="minutes"),
                    "end": interval.end.isoformat(timespec="minutes"),
                }
                for slot, interval in teaching_slots(period).items()
            ],
            "curriculum": {
                grade: [
                    {
                        "subject": subject, "weekly_minutes_required": minutes,
                        "sessions_required": counts.get(period, {}).get(grade, {}).get(subject, 0),
                    }
                    for subject in Subject
                    if (minutes := official_weekly_minutes(grade, subject)) is not None
                ]
                for grade in sorted(set(GROUPS.values()))
            },
        }
    return {
        "school_year": current_school_year(),
        "school_logo_url": "/school-logo" if school_logo_path() is not None else None,
        "teachers": [{"id": ident, "name": name} for ident, name in centre["teachers"].items()],
        "activity_palette": activity_palette(),
        "groups": GROUPS,
        "subjects": list(Subject),
        "specialist_subjects": sorted(SPECIALIST_SUBJECTS),
        "periods": periods,
    }
