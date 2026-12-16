"""Shared ReportLab layout helpers for printable Shiheng PDF exports."""

from __future__ import annotations

import io
from collections.abc import Callable
from datetime import UTC, datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, TableStyle

FONT_NAME = "STSong-Light"
MARGIN = 36.0
TOP_MARGIN = 40.0
BOTTOM_MARGIN = 44.0
CONTENT_WIDTH = A4[0] - 2 * MARGIN
INK = colors.HexColor("#0f172a")
MUTED = colors.HexColor("#475569")
LINE = colors.HexColor("#cbd5e1")
HEADER_BG = colors.HexColor("#0f172a")
ZEBRA = colors.HexColor("#f8fafc")


def ensure_font() -> None:
    if FONT_NAME not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(UnicodeCIDFont(FONT_NAME))


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def format_time(value: datetime) -> str:
    return f"{as_utc(value):%Y-%m-%d %H:%M} UTC"


class PdfStyles:
    def __init__(self) -> None:
        ensure_font()
        self.title = ParagraphStyle(
            "ShihengPdfTitle",
            fontName=FONT_NAME,
            fontSize=19,
            leading=25,
            textColor=INK,
            spaceAfter=4,
        )
        self.subtitle = ParagraphStyle(
            "ShihengPdfSubtitle",
            fontName=FONT_NAME,
            fontSize=9,
            leading=13,
            textColor=MUTED,
            spaceAfter=10,
        )
        self.meta = ParagraphStyle(
            "ShihengPdfMeta",
            fontName=FONT_NAME,
            fontSize=9.5,
            leading=14,
            textColor=INK,
            wordWrap="CJK",
        )
        self.section = ParagraphStyle(
            "ShihengPdfSection",
            fontName=FONT_NAME,
            fontSize=12,
            leading=16,
            textColor=INK,
            spaceBefore=8,
            spaceAfter=5,
        )
        self.body = ParagraphStyle(
            "ShihengPdfBody",
            fontName=FONT_NAME,
            fontSize=9,
            leading=13,
            textColor=INK,
            wordWrap="CJK",
        )
        self.cell = ParagraphStyle(
            "ShihengPdfCell",
            fontName=FONT_NAME,
            fontSize=8.5,
            leading=11,
            textColor=INK,
            wordWrap="CJK",
        )
        self.tiny = ParagraphStyle(
            "ShihengPdfTiny",
            fontName=FONT_NAME,
            fontSize=7,
            leading=9,
            textColor=INK,
            wordWrap="CJK",
        )
        self.note = ParagraphStyle(
            "ShihengPdfNote",
            fontName=FONT_NAME,
            fontSize=8,
            leading=12,
            textColor=MUTED,
            wordWrap="CJK",
            spaceBefore=6,
        )


def table_style(
    *,
    header_bg: colors.Color = HEADER_BG,
    font_size: float = 8.5,
    leading: float = 11,
    padding: float = 3.5,
) -> TableStyle:
    return TableStyle(
        [
            ("FONTNAME", (0, 0), (-1, -1), FONT_NAME),
            ("FONTSIZE", (0, 0), (-1, -1), font_size),
            ("LEADING", (0, 0), (-1, -1), leading),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("BACKGROUND", (0, 0), (-1, 0), header_bg),
            ("TEXTCOLOR", (0, 1), (-1, -1), INK),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ZEBRA]),
            ("GRID", (0, 0), (-1, -1), 0.25, LINE),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), padding),
            ("BOTTOMPADDING", (0, 0), (-1, -1), padding),
        ]
    )


def draw_footer(label: str) -> Callable[[Canvas, SimpleDocTemplate], None]:
    def draw(canvas: Canvas, doc: SimpleDocTemplate) -> None:
        canvas.saveState()
        canvas.setStrokeColor(LINE)
        canvas.setLineWidth(0.5)
        canvas.line(MARGIN, 31, A4[0] - MARGIN, 31)
        canvas.setFillColor(MUTED)
        canvas.setFont(FONT_NAME, 8)
        canvas.drawString(MARGIN, 19, f"食衡 · {label} · 只读打印版")
        canvas.drawRightString(A4[0] - MARGIN, 19, f"第 {doc.page} 页")
        canvas.restoreState()

    return draw


def build_pdf(
    story: list[object],
    *,
    title: str,
    footer_label: str,
    subject: str,
) -> bytes:
    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=TOP_MARGIN,
        bottomMargin=BOTTOM_MARGIN,
        title=title,
        author="食衡",
        subject=subject,
        creator="shiheng",
    )
    footer = draw_footer(footer_label)
    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


def heading(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(text), style)


def section_title(text: str, styles: PdfStyles) -> Paragraph:
    return Paragraph(escape(text), styles.section)