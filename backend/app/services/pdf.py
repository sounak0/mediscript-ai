import asyncio
from datetime import datetime
from html import escape
from io import BytesIO

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate

from app.core.settings import settings
from app.models.entities import Appointment
from app.schemas.documents import PatientSummary, SummaryField

SECTIONS = {
    "complaint": "Complaint",
    "diagnosis": "Diagnosis",
    "prescription": "Prescription",
    "follow_up": "Follow Up",
    "other_rx": "Other Rx",
    "comments": "Comments",
    "outcome": "Outcome",
}


def timestamp(value: datetime) -> str:
    return value.astimezone(settings.app_timezone).strftime("%d %b %Y, %H:%M %Z")


async def render(visit: Appointment, summary: PatientSummary) -> bytes:
    doctor, patient = visit.doctor, visit.patient
    details = {
        "Patient": f"{patient.user.full_name}  |  DOB {patient.date_of_birth:%d %b %Y}  |  {patient.gender}  |  Blood group {patient.blood_group}",
        "Doctor": f"{doctor.user.full_name}, {doctor.qualification}  |  {doctor.specialization}  |  Reg. {doctor.registration_number}",
        "Consultation": timestamp(visit.consultation.started_at),
        "Approved": timestamp(summary.approved_at),
    }
    return await asyncio.to_thread(build_pdf, details, summary)


def page_frame(canvas: Canvas, doc: SimpleDocTemplate) -> None:
    width, height = A4
    canvas.saveState()
    canvas.translate(width / 2, height / 2)
    canvas.rotate(38)
    canvas.setFillColor("#eaf3f2")
    canvas.setFont("Helvetica-Bold", 48)
    canvas.drawCentredString(0, 0, "DEMONSTRATION ONLY")
    canvas.restoreState()
    canvas.setFillColor("#0f766e")
    canvas.setFont("Helvetica-Bold", 11)
    canvas.drawString(48, height - 40, "MediScribe AI")
    canvas.drawRightString(width - 48, height - 40, "CONSULTATION SUMMARY")
    canvas.setStrokeColor("#bdd7d5")
    canvas.line(48, height - 51, width - 48, height - 51)
    canvas.line(48, 47, width - 48, 47)
    canvas.setFont("Helvetica", 9)
    canvas.drawString(48, 30, "Demonstration only  /  Synthetic data")
    canvas.drawRightString(width - 48, 30, f"Page {doc.page}")


def field_text(item: SummaryField) -> str:
    text = escape(item.value).replace("\n", "<br/>")
    if item.state == "DENIED":
        text = "Denied"
    elif item.state == "UNCERTAIN":
        text = "Uncertain" + (" - " + text if text else "")
    return text


def build_pdf(details: dict[str, str], summary: PatientSummary) -> bytes:
    output = BytesIO()
    doc = SimpleDocTemplate(
        output,
        pagesize=A4,
        title="Approved consultation summary",
        leftMargin=42,
        rightMargin=42,
        topMargin=60,
        bottomMargin=56,
    )
    body = ParagraphStyle(
        "body", fontSize=10.5, leading=15, textColor="#193248", spaceAfter=5
    )
    heading = ParagraphStyle(
        "section",
        parent=body,
        fontName="Helvetica-Bold",
        fontSize=12,
        textColor="#0f766e",
        spaceBefore=10,
        spaceAfter=7,
        keepWithNext=True,
    )
    story = [
        Paragraph(
            escape(settings.hospital_name),
            ParagraphStyle("hospital", parent=heading, fontSize=17, leading=22),
        )
    ]
    for label, value in details.items():
        story.append(Paragraph(f"<b>{label}</b>  {escape(value)}", body))
    for name, title in SECTIONS.items():
        if entry := summary.content.get(name):
            story.append(Paragraph(title, heading))
            story.append(Paragraph(field_text(entry), body))
    doc.build(story, onFirstPage=page_frame, onLaterPages=page_frame)
    return output.getvalue()
