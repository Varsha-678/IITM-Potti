"""Excel (.xlsx) and PDF export generators with formula and markup sanitization."""

from datetime import datetime, timezone
from io import BytesIO
from typing import Optional, Sequence
from xml.sax.saxutils import escape as xml_escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models import Registration

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_excel_cell(value: Optional[str]) -> str:
    """Neutralize spreadsheet formula injection payloads by prefixing an apostrophe."""
    if value is None:
        return ""
    text = str(value)
    stripped = text.lstrip(" ")
    if text.startswith(_FORMULA_PREFIXES) or stripped.startswith(_FORMULA_PREFIXES):
        return f"'{text}"
    return text


def sanitize_pdf_text(value: Optional[str]) -> str:
    """Strip control characters and escape XML/HTML characters for safe PDF rendering."""
    if value is None:
        return ""
    cleaned = "".join(ch if ch >= " " or ch == "\n" else " " for ch in str(value))
    return xml_escape(cleaned)


def generate_registrations_excel(records: Sequence[Registration]) -> BytesIO:
    """Build an Excel workbook containing sanitized registration records."""
    wb = Workbook()
    ws = wb.active
    ws.title = "IITM Registrations"

    headers = [
        "S.No",
        "LDAP Username",
        "Name",
        "Email",
        "Designation",
        "WhatsApp Number",
        "Status",
        "Verified At (UTC)",
    ]
    ws.append(headers)

    header_fill = PatternFill(start_color="0F2447", end_color="0F2447", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for idx, rec in enumerate(records, start=1):
        verified_str = (
            rec.verified_at.strftime("%Y-%m-%d %H:%M:%S") if rec.verified_at else "-"
        )
        ws.append(
            [
                idx,
                sanitize_excel_cell(rec.ldap_username),
                sanitize_excel_cell(rec.name),
                sanitize_excel_cell(rec.email),
                sanitize_excel_cell(rec.designation),
                sanitize_excel_cell(rec.whatsapp_number),
                sanitize_excel_cell(rec.registration_status),
                verified_str,
            ]
        )

    col_widths = [8, 18, 26, 30, 22, 18, 14, 22]
    for col_idx, width in enumerate(col_widths, start=1):
        col_letter = ws.cell(row=1, column=col_idx).column_letter
        ws.column_dimensions[col_letter].width = width

    output = BytesIO()
    wb.save(output)
    output.seek(0)
    return output


def generate_registrations_pdf(records: Sequence[Registration]) -> BytesIO:
    """Build an institutional PDF report with escaped user fields."""
    output = BytesIO()
    doc = SimpleDocTemplate(
        output,
        pagesize=landscape(A4),
        leftMargin=28,
        rightMargin=28,
        topMargin=32,
        bottomMargin=28,
    )
    styles = getSampleStyleSheet()
    cell_style = styles["Normal"]
    cell_style.fontSize = 8.5
    cell_style.leading = 10.5
    elements = []

    elements.append(
        Paragraph(
            "<b>Indian Institute of Technology Madras — Computer Centre</b>",
            styles["Title"],
        )
    )
    timestamp_str = xml_escape(datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))
    elements.append(
        Paragraph(
            f"WhatsApp Registration Records Report (Generated {timestamp_str})",
            styles["Normal"],
        )
    )
    elements.append(Spacer(1, 14))

    data = [
        [
            "S.No",
            "LDAP User",
            "Name",
            "Email",
            "Designation",
            "WhatsApp Number",
            "Status",
        ]
    ]
    for idx, rec in enumerate(records, start=1):
        data.append(
            [
                str(idx),
                Paragraph(sanitize_pdf_text(rec.ldap_username), cell_style),
                Paragraph(sanitize_pdf_text(rec.name), cell_style),
                Paragraph(sanitize_pdf_text(rec.email), cell_style),
                Paragraph(sanitize_pdf_text(rec.designation), cell_style),
                Paragraph(sanitize_pdf_text(rec.whatsapp_number), cell_style),
                Paragraph(sanitize_pdf_text(rec.registration_status), cell_style),
            ]
        )

    if len(data) == 1:
        data.append(["-", "No records found", "-", "-", "-", "-", "-"])

    table = Table(data, repeatRows=1, colWidths=[38, 85, 130, 175, 120, 105, 75])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F2447")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("ALIGN", (0, 0), (0, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(table)
    doc.build(elements)
    output.seek(0)
    return output
