from dataclasses import replace

import pytest

from backend.app.rules import GROUPS, Day, Duty, Session, Slot, Subject
from backend.app.scheduling_api import CurriculumEntry, PlanRequest
from backend.app.timetable_pdf import PdfRequest, PdfTarget, export_pdf
from backend.app.timetable_review import ManualRelation, ReviewRequest, review

A, B = "1.ºA", "1.ºB"
S1, S2, S3, S4, S5 = (Slot(Day.MONDAY, n) for n in range(1, 6))
NEXT = Slot(Day.TUESDAY, 1)


def entry(group, subject, sessions=1):
    return CurriculumEntry(group=group, subject=subject, sessions_required=sessions)


def lesson(id, slot, *, group=A, teacher="ana", subject=Subject.LENGUA):
    return Session(id, subject, group, teacher, slot)


def scenario(*assignments, curriculum=None, **kwargs):
    return ReviewRequest(
        plan=PlanRequest(
            period="octmay",
            teachers={
                "ana": {"subjects": ["Lengua", "Valenciano"], "courses": [1]},
                "bea": {"subjects": ["Lengua", "Valenciano"], "courses": [1]},
                "baja": {"enabled": False, "courses": [1]},
            },
            curriculum=curriculum if curriculum is not None else [entry(A, Subject.LENGUA)],
            **kwargs,
        ),
        assignments=assignments or (lesson("lang", S4),),
    )


def edit(request, action, id="lang", **kwargs):
    return review(request.model_copy(update={"action": action, "session_id": id, **kwargs}))


def test_move_recomputes_minutes_parallel_gap_and_score_and_warns():
    request = scenario(lesson("lang", S4), lesson("other", S5, group=B),
                       curriculum=[entry(group, Subject.LENGUA) for group in (A, B)])
    result = edit(request, "move", target=S1)
    assert not result["issues"]
    assert result["assignments"][0].slot == S1
    assert request.assignments[0].slot == S4
    assert result["metrics"].max_parallel_gap_minutes == 15
    assert result["score"][0] == 345
    assert result["curriculum_minutes"][0]["scheduled_minutes"] == 45
    assert any("entre 1.º A/B/C pasa de 0 a 15 minutos" in item.detail for item in result["warnings"])


@pytest.mark.parametrize(
    ("group", "teacher", "code"),
    [(A, "bea", "group_overlap"), (B, "ana", "teacher_overlap")],
)
def test_invalid_move_rejects_collisions(group, teacher, code):
    other = lesson("other", S1, group=group, teacher=teacher, subject=Subject.VALENCIANO)
    request = scenario(lesson("lang", S4), other, curriculum=[
        entry(A, Subject.LENGUA), entry(group, Subject.VALENCIANO),
    ])
    result = edit(request, "move", target=S1)
    assert "assignments" not in result
    assert code in {issue.code for issue in result["issues"]}


def test_swap_changes_both_sessions_atomically():
    request = scenario(
        lesson("lang", S4), lesson("val", S1, subject=Subject.VALENCIANO),
        curriculum=[entry(A, Subject.LENGUA), entry(A, Subject.VALENCIANO)],
    )
    result = edit(request, "swap", other_id="val")
    assert [row.slot for row in result["assignments"]] == [S1, S4]


def test_explicit_lock_and_manual_relation_are_fixed():
    fixed = lesson("lang", S4)
    for request in (
        scenario(fixed, locked_sessions=[fixed]),
        scenario(fixed).model_copy(update={
            "manual_relations": (ManualRelation(group=A, subject=Subject.LENGUA),),
        }),
    ):
        assert review(request)["fixed_ids"] == ["lang"]
        assert edit(request, "move", target=NEXT)["issues"][0].code == "fixed_session"


def test_dictamen_and_fixed_coordination_remain_locked():
    request = scenario(
        lesson("lang", S1),
        Session("dictamen", Duty.DICTAMEN, teacher="ana", slot=S4),
        Session("role", Duty.ROLE, teacher="bea", slot=S5, role="coord"),
        roles={"coord": {"teacher": "bea", "total_sessions": 1, "fixed_slots": [S5]}},
    )
    request = request.model_copy(update={"plan": request.plan.model_copy(update={
        "teachers": {**request.plan.teachers, "ana": replace(request.plan.teachers["ana"], tiene_dictamen=True)},
    })})
    assert review(request)["fixed_ids"] == ["dictamen", "role"]
    assert edit(request, "move", id="dictamen", target=S2)["issues"][0].code == "fixed_session"
    assert edit(request, "swap", other_id="role")["issues"][0].code == "fixed_session"


def test_manual_edit_still_rejects_three_sessions_on_one_day():
    request = scenario(lesson("lang", NEXT), lesson("second", S1), lesson("third", S3),
                       curriculum=[entry(A, Subject.LENGUA, 3)])
    assert "daily_subject_limit" in {issue.code for issue in edit(request, "move", target=S2)["issues"]}


def test_substitutes_list_distinguishes_support_and_excludes_disabled_and_busy_teachers():
    support = Session("support", Duty.SUBSTITUTE, teacher="bea", slot=S4)
    request = scenario(lesson("lang", S4), support)
    current = review(request)
    coverage = next(row for row in current["coverage"] if row["slot"] == S4)
    assert coverage == {"slot": S4, "free": [], "support": ["bea"]}
    assert current["metrics"].slots_without_substitute == 0


def test_pending_session_returns_ranked_compatible_slots_without_applying_them():
    meeting = Session("meeting", Duty.MEETING, teacher="ana", slot=S4)
    request = scenario(lesson("lang", S1), meeting, sessions=[meeting])
    pending = edit(request, "pending")
    assert not pending["issues"]
    assert pending["assignments"][0].slot is None
    draft = request.model_copy(update={"assignments": pending["assignments"]})
    choices = edit(draft, "suggest")["suggestions"]
    assert choices and all(item["slot"] != S4 for item in choices)
    assert [item["score"] for item in choices] == sorted(item["score"] for item in choices)
    assert draft.assignments[0].slot is None
    assert edit(draft, "move", target=choices[0]["slot"])["assignments"][0].slot == choices[0]["slot"]


@pytest.mark.parametrize(
    ("targets", "pages"),
    [
        ([PdfTarget(kind="group", id=A)], 1),
        ([PdfTarget(kind="group", id=A), PdfTarget(kind="teacher", id="ana")], 2),
        ([PdfTarget(kind="substitutes")], 5),
        ([PdfTarget(kind="group", id=group) for group in GROUPS], 1),
    ],
)
def test_pdf_is_a4_landscape_and_has_no_surplus_pages(targets, pages):
    import re

    content = export_pdf(PdfRequest(schedule=scenario().model_dump(), school_year="2026–2027", targets=targets))
    assert content.startswith(b"%PDF-")
    assert len(re.findall(rb"/Type /Page\b", content)) == pages
    assert re.search(rb"/MediaBox \[ 0 0 841\.\d+ 595\.\d+ \]", content)


def test_pdf_exports_available_groups_and_teacher_despite_incomplete_plan():
    import re

    request = PdfRequest(
        schedule={
            "plan": {
                "period": "octmay",
                "teachers": {},  # Session rows suffice for export.
                "curriculum": [{"group": "4.ºC", "subject": "Lengua", "sessions_required": 5}],
            },
            "assignments": [
                lesson("a", S1), lesson("b", S2, group=B),
                lesson("pending", None, group="1.ºC", teacher="unplaced"),
            ],
        },
        school_year="2026-27",
        targets=[
            PdfTarget(kind="group", id=A), PdfTarget(kind="group", id=B),
            PdfTarget(kind="group", id="1.ºC"), PdfTarget(kind="group", id="4.ºC"),
            PdfTarget(kind="teacher", id="ana"), PdfTarget(kind="teacher", id="unplaced"),
        ],
    )
    assert len(re.findall(rb"/Type /Page\b", export_pdf(request))) == 3
    teacher_only = request.model_copy(update={"targets": [PdfTarget(kind="teacher", id="ana")]})
    assert len(re.findall(rb"/Type /Page\b", export_pdf(teacher_only))) == 1
    empty = request.model_copy(update={"targets": [PdfTarget(kind="group", id="1.ºC")]})
    with pytest.raises(ValueError, match="No hay horarios disponibles"):
        export_pdf(empty)


@pytest.mark.parametrize(("format", "mime"), [("PNG", "png"), ("JPEG", "jpeg"), ("WEBP", "webp")])
def test_export_embeds_uploaded_logo_using_contain(format, mime, monkeypatch):
    from base64 import b64encode
    from io import BytesIO

    from PIL import Image
    from reportlab.pdfgen.canvas import Canvas

    output = BytesIO()
    Image.new("RGB", (36, 12), "blue").save(output, format=format)
    logo = f"data:image/{mime};base64,{b64encode(output.getvalue()).decode()}"
    draw_image = Canvas.drawImage
    drawn = []

    def spy(canvas, image, *args, **kwargs):
        drawn.append((image.getSize(), kwargs))
        return draw_image(canvas, image, *args, **kwargs)

    monkeypatch.setattr(Canvas, "drawImage", spy)
    request = PdfRequest(schedule=scenario().model_dump(), school_year="2026-27",
                         targets=[PdfTarget(kind="group", id=A)], logo_data_url=logo)
    assert b"/Subtype /Image" in export_pdf(request)
    assert drawn[0][0] == (36, 12)
    assert drawn[0][1]["preserveAspectRatio"] and drawn[0][1]["anchor"] == "c"


def test_pdf_has_no_logo_when_removed_and_rejects_mismatched_format(monkeypatch, tmp_path):
    from backend.app import centre_config

    monkeypatch.setattr(centre_config, "LOGO_FILE", tmp_path / "irrelevant.png")
    request = PdfRequest(schedule=scenario().model_dump(), school_year="2026-27",
                         targets=[PdfTarget(kind="group", id=A)], logo_data_url=None)
    assert b"/Subtype /Image" not in export_pdf(request)
    invalid = request.model_copy(update={"logo_data_url": "data:image/svg+xml;base64,PHN2Zz4="})
    with pytest.raises(ValueError, match="PNG, JPEG o WEBP"):
        export_pdf(invalid)


@pytest.mark.parametrize(("day", "expected"), [
    ("2026-08-31", "2025-26"), ("2026-09-01", "2026-27"),
    ("2027-01-15", "2026-27"), ("2099-12-01", "2099-00"),
])
def test_school_year_changes_in_september(day, expected):
    from datetime import date

    from backend.app.centre_config import current_school_year

    assert current_school_year(date.fromisoformat(day)) == expected


def test_october_template_prints_thursday_afternoon_and_course(monkeypatch):
    from reportlab.pdfgen.canvas import Canvas

    found = []
    draw = Canvas.drawString

    def capture(canvas, x, y, value, *args, **kwargs):
        found.append(value)
        return draw(canvas, x, y, value, *args, **kwargs)

    monkeypatch.setattr(Canvas, "drawString", capture)
    request = PdfRequest(schedule=scenario().model_dump(), school_year="2030-31",
                         targets=[PdfTarget(kind="group", id=A)])
    export_pdf(request)
    assert {"Curs 2030-31", "DILLUNS", "DIVENDRES", "PATI"} <= set(found)
    assert "Dijous de vesprada: 14:45–15:25, 15:25–16:05, 16:05–16:45" in found
