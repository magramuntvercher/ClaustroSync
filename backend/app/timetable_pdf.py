"""A4 landscape exports from the current reviewed timetable."""

from base64 import b64decode
from binascii import Error as Base64Error
from collections import Counter
from io import BytesIO
from typing import Literal

from PIL import Image, ImageOps
from pydantic import BaseModel, Field
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import ImageReader, simpleSplit
from reportlab.pdfgen import canvas

from .activity_palette import activity_palette
from .centre_config import current_school_year, school_logo_path
from .rules import Duty, Period, Plan, Session, Subject, Teacher, teaching_slots
from .timetable_review import availability

DAYS = ("DILLUNS", "DIMARTS", "DIMECRES", "DIJOUS", "DIVENDRES")
WIDTH, HEIGHT = landscape(A4)
MARGIN = 32
INK = HexColor("#182f3b")
MUTED = HexColor("#496370")
LINE = HexColor("#d4e1e4")


class PdfTarget(BaseModel):
    kind: Literal["group", "teacher", "substitutes"]
    id: str = ""


class PdfPlan(BaseModel):
    period: Period | Literal["octmay", "sepjun"]
    teachers: dict[str, Teacher] = Field(default_factory=dict)


class PdfSchedule(BaseModel):
    plan: PdfPlan
    assignments: tuple[Session, ...]


class PdfRequest(BaseModel):
    schedule: PdfSchedule
    logo_data_url: str | None = Field(default=None, max_length=700_000)
    school_year: str = Field(default_factory=current_school_year, min_length=1, max_length=35)
    teacher_names: dict[str, str] = Field(default_factory=dict)
    role_names: dict[str, str] = Field(default_factory=dict)
    targets: list[PdfTarget] = Field(min_length=1, max_length=150)


def activity_name(row, role_names):
    if row.activity == Duty.SUBSTITUTE:
        return "REFUERZO / SUSTITUCIÓN"
    if row.activity == Duty.ROLE:
        return role_names.get(row.role, str(row.activity))
    if row.activity == Subject.RELIGION:
        return "Religión / Atención Educativa"
    if row.activity == Subject.EF:
        return "Educación Física"
    return str(row.activity)


def label(pdf, value, x, y, *, size=10, bold=False, color=INK):
    pdf.setFillColor(color)
    pdf.setFont("Helvetica-Bold" if bold else "Helvetica", size)
    pdf.drawString(x, y, str(value))


def block(pdf, value, x, y, width, *, max_lines=2, size=8, bold=False):
    text = str(value)
    font = "Helvetica-Bold" if bold else "Helvetica"
    lines = simpleSplit(text, font, size, width)
    while (len(lines) > max_lines or any(pdf.stringWidth(line, font, size) > width for line in lines)) and size > 5:
        size -= .5
        lines = simpleSplit(text, font, size, width)
    for index, line in enumerate(lines[:max_lines]):
        while len(line) > 1 and pdf.stringWidth(line, font, size) > width:
            line = line[:-2] + "…"
        label(pdf, line, x, y - index * (size + 1), size=size, bold=bold)


def rectangle(pdf, x, top, width, height, fill):
    pdf.setFillColor(fill)
    pdf.setStrokeColor(LINE)
    pdf.rect(x, top - height, width, height, stroke=1, fill=1)


def resolve_logo(request: PdfRequest):
    if "logo_data_url" not in request.model_fields_set:
        path = school_logo_path()
        return str(path) if path else None
    if request.logo_data_url is None:
        return None

    formats = {
        "data:image/png;base64": "PNG",
        "data:image/jpeg;base64": "JPEG",
        "data:image/webp;base64": "WEBP",
    }
    prefix, _, encoded = request.logo_data_url.partition(",")
    try:
        if prefix not in formats:
            raise ValueError
        data = b64decode(encoded, validate=True)
        if len(data) > 512 * 1024:
            raise ValueError
        with Image.open(BytesIO(data), formats=[formats[prefix]]) as picture:
            if picture.width > 4096 or picture.height > 4096:
                raise ValueError
            picture.verify()
        with Image.open(BytesIO(data), formats=[formats[prefix]]) as picture:
            return ImageReader(ImageOps.exif_transpose(picture).convert("RGBA"))
    except (ValueError, Base64Error, OSError, Image.DecompressionBombError) as error:
        raise ValueError("El logo debe ser una imagen PNG, JPEG o WEBP válida, de hasta 512 KB y 4096 × 4096 píxeles") from error


def heading(pdf, title, period, year, logo):
    label(pdf, "CLAUSTROSYNC   /   HORARIO ESCOLAR", MARGIN, HEIGHT - 31, size=8, bold=True, color=MUTED)
    block(pdf, title, MARGIN, HEIGHT - 60, WIDTH - 2 * MARGIN - 88, max_lines=1, size=22, bold=True)
    period_label = "Octubre–Mayo" if period == Period.OCTOBER_MAY else "Septiembre–Junio"
    label(pdf, f"{period_label}   ·   Curso escolar {year}", MARGIN, HEIGHT - 78, color=MUTED)
    x, top = WIDTH - MARGIN - 76, HEIGHT - 28
    if logo is not None:
        pdf.drawImage(logo, x, top - 52, 76, 52,
                      preserveAspectRatio=True, anchor="c", mask="auto")


def timetable_page(pdf, request, plan, target, slots, logo):
    is_group = target.kind == "group"
    names = request.teacher_names
    title = f"Grupo {target.id}" if is_group else names.get(target.id, target.id)
    top = HEIGHT - 32
    grid_width = WIDTH - 2 * MARGIN
    time_width = 106
    day_width = (grid_width - time_width) / 5
    split = grid_width * 0.47
    rectangle(pdf, MARGIN, top, split, 65, white)
    rectangle(pdf, MARGIN + split, top, grid_width - split, 65, white)
    period = "OCTUBRE – MAYO" if plan.period == Period.OCTOBER_MAY else "SETEMBRE – JUNY"
    label(pdf, period, MARGIN + 12, top - 25, size=17, bold=True)
    label(pdf, f"Curs {request.school_year}", MARGIN + 12, top - 47, size=13, bold=True)
    block(pdf, title, MARGIN + split + 12, top - 36, grid_width - split - 105, max_lines=1, size=17, bold=True)
    if logo is not None:
        pdf.drawImage(logo, WIDTH - MARGIN - 87, top - 57, 78, 50,
                      preserveAspectRatio=True, anchor="c", mask="auto")
    top -= 65
    rectangle(pdf, MARGIN, top, time_width, 26, white)
    label(pdf, "Sessió", MARGIN + 8, top - 17, bold=True)
    for index, day in enumerate(DAYS):
        x = MARGIN + time_width + index * day_width
        rectangle(pdf, x, top, day_width, 26, white)
        label(pdf, day, x + 8, top - 17, bold=True)
    top -= 26

    assigned = {
        row.slot: row for row in request.schedule.assignments
        if row.slot in slots and (row.group if is_group else row.teacher) == target.id
    }
    by_day = {day: [(slot, interval) for slot, interval in slots.items() if slot.day == day]
              for day in range(1, 6)}
    palette = activity_palette()
    weekly = Counter()
    unavailable = HexColor("#f5b844")
    recess = HexColor("#83c4eb")

    def interval_label(interval):
        return f"{interval.start:%H:%M}–{interval.end:%H:%M}"

    def cell(x, y, height, item, *, mark_time=False):
        if item is None:
            rectangle(pdf, x, y, day_width, height, unavailable)
            return
        slot, interval = item
        row = assigned.get(slot)
        rectangle(pdf, x, y, day_width, height, HexColor(palette.get(row.activity, "#f4f7f7")) if row else white)
        if mark_time:
            label(pdf, f"{interval_label(interval)} · {interval.minutes} min", x + 6, y - 10, size=7, color=MUTED)
        if row:
            name = activity_name(row, request.role_names)
            if row.activity != Duty.BLOCK:
                weekly[name] += interval.minutes
            block(pdf, name, x + 6, y - (20 if mark_time else 15), day_width - 12, max_lines=1, bold=True)
            detail = names.get(row.teacher, row.teacher or "") if is_group else (row.group or "")
            if detail:
                block(pdf, detail, x + 6, y - (30 if mark_time else 27), day_width - 12, max_lines=1)
        elif not is_group:
            label(pdf, "Hueco libre", x + 6, y - (23 if mark_time else 18), size=8, color=MUTED)

    mornings = {day: [item for item in entries if item[1].start.hour < 14] for day, entries in by_day.items()}
    for index in range(max(map(len, mornings.values()))):
        if index == 2:
            rectangle(pdf, MARGIN, top, time_width, 20, white)
            label(pdf, "PATI", MARGIN + 8, top - 14, size=9, bold=True)
            for day in by_day:
                rectangle(pdf, MARGIN + time_width + (day - 1) * day_width, top, day_width, 20, recess)
            top -= 20
        reference = next(entries[index][1] for entries in mornings.values() if len(entries) > index)
        rectangle(pdf, MARGIN, top, time_width, 33, white)
        label(pdf, interval_label(reference), MARGIN + 8, top - 20, size=9, bold=True)
        for day, entries in mornings.items():
            cell(MARGIN + time_width + (day - 1) * day_width, top, 33,
                 entries[index] if len(entries) > index else None)
        top -= 33

    afternoons = {day: [item for item in entries if item[1].start.hour >= 14] for day, entries in by_day.items()}
    reference = next((entries for entries in afternoons.values() if entries), None)
    if reference:
        top -= 13
        height = 114
        for index, (_, interval) in enumerate(reference):
            y = top - index * height / len(reference)
            rectangle(pdf, MARGIN, y, time_width, height / len(reference), white)
            label(pdf, interval_label(interval), MARGIN + 8, y - 27, size=9, bold=True)
        for day, entries in afternoons.items():
            x = MARGIN + time_width + (day - 1) * day_width
            if not entries:
                cell(x, top, height, None)
                continue
            row_height = height / len(entries)
            for index, item in enumerate(entries):
                cell(x, top - index * row_height, row_height, item, mark_time=len(entries) != len(reference))
        top -= height
        thursday = ", ".join(interval_label(interval) for _, interval in afternoons[4])
        if thursday:
            label(pdf, f"Dijous de vesprada: {thursday}", MARGIN, top - 12, size=8, color=MUTED)
            top -= 16

    total = sum(weekly.values())
    pending = sum(row.slot is None and (row.group if is_group else row.teacher) == target.id
                  for row in request.schedule.assignments)
    if pending:
        label(pdf, f"Sesiones pendientes: {pending}", WIDTH - MARGIN - 125, top - 20, size=9, bold=True)
    label(pdf, f"Carga semanal real   ·   {total} min   ·   {total // 60} h {total % 60} min",
          MARGIN, top - 20, size=10, bold=True)
    width = (WIDTH - 2 * MARGIN) / 4
    for index, (name, minutes) in enumerate(sorted(weekly.items())):
        # Four compact columns leave enough space below the longest weekly grid.
        x = MARGIN + (index % 4) * width
        y = top - 34 - (index // 4) * 9
        block(pdf, f"{name}: {minutes} min", x, y, width - 10, max_lines=1, size=7)


def substitutes_pages(pdf, request, plan, slots, logo):
    rows = availability(plan, request.schedule.assignments)
    names = request.teacher_names
    for day, day_name in enumerate(DAYS, start=1):
        title = f"Sustituciones · {day_name}"
        heading(pdf, title, plan.period, request.school_year, logo)
        top = HEIGHT - 103
        for row in rows:
            if row["slot"].day != day:
                continue
            interval = slots[row["slot"]]
            timing = f"S{row['slot'].number}   {interval.start:%H:%M}–{interval.end:%H:%M}"
            lines = []
            for category, caption in (("free", "Hueco libre"), ("support", "Refuerzo / Sustitución")):
                people = ", ".join(names.get(name, name) for name in row[category])
                lines.extend(simpleSplit(
                    f"{caption}: {people or '—'}", "Helvetica", 8, WIDTH - 2 * MARGIN - 125,
                ))
            if not row["free"] and not row["support"]:
                lines.append("Sin cobertura")
            while lines:
                capacity = int((top - MARGIN - 10) // 11)
                if capacity < min(len(lines), 4):
                    pdf.showPage()
                    heading(pdf, title, plan.period, request.school_year, logo)
                    top = HEIGHT - 103
                    capacity = int((top - MARGIN - 10) // 11)
                page_lines, lines = lines[:capacity], lines[capacity:]
                label(pdf, timing, MARGIN, top, size=10, bold=True)
                for index, line in enumerate(page_lines):
                    label(pdf, line, MARGIN + 125, top - index * 11, size=8)
                top -= len(page_lines) * 11 + 16
        pdf.showPage()


def export_pdf(request: PdfRequest) -> bytes:
    spec = request.schedule.plan
    period = {"octmay": Period.OCTOBER_MAY, "sepjun": Period.SEPTEMBER_JUNE}.get(spec.period, spec.period)
    plan = Plan(period=period, teachers=spec.teachers)
    slots = teaching_slots(period)
    placed = [row for row in request.schedule.assignments if row.slot in slots]
    available = {
        "group": {row.group for row in placed if row.group},
        "teacher": {row.teacher for row in placed if row.teacher},
        "substitutes": {""} if placed and (spec.teachers or any(row.teacher for row in placed)) else set(),
    }
    keys = dict.fromkeys((target.kind, target.id if target.kind != "substitutes" else "")
                         for target in request.targets)
    targets = [(kind, ident) for kind, ident in keys if ident in available[kind]]
    if not targets:
        raise ValueError("No hay horarios disponibles para la selección")
    logo = resolve_logo(request)
    output = BytesIO()
    document = canvas.Canvas(output, pagesize=landscape(A4))
    document.setTitle("ClaustroSync · Horarios escolares")
    for kind, ident in targets:
        if kind == "substitutes":
            substitutes_pages(document, request, plan, slots, logo)
        else:
            timetable_page(document, request, plan, PdfTarget(kind=kind, id=ident), slots, logo)
            document.showPage()
    document.save()
    return output.getvalue()
