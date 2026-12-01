"""PDF side of the kit: the per-page stamp, stamping a finished PDF, and a
branded table report built straight with reportlab."""
import os
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (
    Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from . import fmt
from .barcode import code128_vector

NAVY = colors.HexColor("#0B2A4A")
GREEN = colors.HexColor("#1E8E5A")
GREY = colors.HexColor("#5F6B7A")
LIGHT = colors.HexColor("#EEF2F6")

_FONT_DIRS = ("/usr/share/fonts/truetype/dejavu",
              "/usr/share/fonts/dejavu", "/Library/Fonts")
_fonts = {}


def fonts():
    """(regular, bold) font names. DejaVu Sans carries the rupee sign
    (U+20B9); plain Helvetica does not, so it is only the fallback."""
    if "pair" in _fonts:
        return _fonts["pair"]
    pair = ("Helvetica", "Helvetica-Bold")
    for directory in _FONT_DIRS:
        reg = os.path.join(directory, "DejaVuSans.ttf")
        bold = os.path.join(directory, "DejaVuSans-Bold.ttf")
        if os.path.exists(reg) and os.path.exists(bold):
            try:
                pdfmetrics.registerFont(TTFont("BproSans", reg))
                pdfmetrics.registerFont(TTFont("BproSans-Bold", bold))
                pair = ("BproSans", "BproSans-Bold")
                break
            except Exception:  # pragma: no cover - fall back quietly
                pass
    _fonts["pair"] = pair
    return pair


def _fit(text, font, size, max_width):
    text = str(text or "")
    if pdfmetrics.stringWidth(text, font, size) <= max_width:
        return text
    while text and pdfmetrics.stringWidth(text + "…", font, size) > max_width:
        text = text[:-1]
    return text + "…"


def draw_stamp(c, width, height, page_no, page_count, meta, bottom=3 * mm):
    """The document-control strip printed at the foot of every page.

    Left: Code 128 barcode of the reference (+ the reference in words).
    Middle: who / what / when.  Right: Page X of Y.
    """
    regular, bold = fonts()
    margin = 10 * mm
    c.saveState()
    c.setStrokeColor(colors.HexColor("#C9D1DA"))
    c.setLineWidth(0.4)
    c.line(margin, bottom + 11.2 * mm, width - margin, bottom + 11.2 * mm)

    barcode = code128_vector(meta.ref, bar_height=6.2 * mm)
    barcode.drawOn(c, margin, bottom + 3.6 * mm)
    c.setFillColor(NAVY)
    c.setFont(bold, 6.4)
    c.drawString(margin, bottom + 1.0 * mm, meta.ref)

    x = margin + barcode.width + 5 * mm
    right_w = 22 * mm
    max_w = width - margin - right_w - x
    c.setFillColor(NAVY)
    head = " · ".join(p for p in (meta.company, meta.title, meta.subject) if p)
    c.setFont(bold, 6.8)
    c.drawString(x, bottom + 8.4 * mm, _fit(head, bold, 6.8, max_w))
    c.setFillColor(GREY)
    c.setFont(regular, 6.4)
    c.drawString(x, bottom + 5.2 * mm, _fit(
        f"Printed {meta.printed_text}  ·  by {meta.user}", regular, 6.4, max_w))
    c.setFont(regular, 5.6)
    c.drawString(x, bottom + 2.2 * mm, _fit(
        "Computer-generated. Verify against the bpro Report Register using "
        "the reference.", regular, 5.6, max_w))

    c.setFillColor(NAVY)
    c.setFont(bold, 7.5)
    c.drawRightString(width - margin, bottom + 6.0 * mm,
                      f"Page {page_no} of {page_count}")
    c.restoreState()


def stamp_existing_pdf(pdf_bytes, meta):
    """Overlay the stamp on every page of a finished PDF and write the
    reference / title / author into its document properties."""
    from odoo.tools.pdf import PdfReader, PdfWriter
    reader = PdfReader(BytesIO(pdf_bytes), strict=False)
    total = len(reader.pages)
    writer = PdfWriter()
    for index, page in enumerate(reader.pages, start=1):
        width = float(page.mediabox.width)
        height = float(page.mediabox.height)
        buf = BytesIO()
        overlay = rl_canvas.Canvas(buf, pagesize=(width, height))
        draw_stamp(overlay, width, height, index, total, meta)
        overlay.save()
        buf.seek(0)
        page.merge_page(PdfReader(buf).pages[0])
        writer.add_page(page)
    writer.add_metadata({
        "/Title": f"{meta.title} {meta.subject}".strip(),
        "/Author": meta.company,
        "/Subject": f"Reference {meta.ref}",
        "/Keywords": f"{meta.ref}, {meta.title}",
        "/Creator": "bpro HCM Report Kit",
    })
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def _numbered_canvas_factory(meta):
    class NumberedCanvas(rl_canvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._saved_pages = []

        def showPage(self):
            self._saved_pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._saved_pages)
            for state in self._saved_pages:
                self.__dict__.update(state)
                draw_stamp(self, self._pagesize[0], self._pagesize[1],
                           self._pageNumber, total, meta)
                super().showPage()
            super().save()
    return NumberedCanvas


NUMERIC = {"money", "int", "dec", "pct"}


def _cell(value, kind):
    """Text for one cell, by column type."""
    if value is None or value is False or value == "":
        return ""
    if kind in ("money", "dec"):
        return fmt.inr(value, 2)
    if kind == "int":
        return fmt.inr(value, 0)
    if kind == "pct":
        return f"{float(value):.2f}%"
    if kind == "date":
        return value.strftime("%d-%b-%Y") if hasattr(value, "strftime") else str(value)
    return str(value)


def _esc(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_table_pdf(meta, columns, rows, totals=None, summary=None,
                    logo_bytes=None):
    """A branded, paginated table report.

    columns: [(key, label, kind)] - kind in text/int/dec/money/pct/date
    rows:    list of lists in column order
    totals:  {column_key: value} printed as a bold last row
    summary: [(label, value)] key facts shown above the table
    """
    regular, bold = fonts()
    pagesize = landscape(A4) if len(columns) > 6 else A4
    margin = 10 * mm
    out = BytesIO()
    doc = SimpleDocTemplate(
        out, pagesize=pagesize, leftMargin=margin, rightMargin=margin,
        topMargin=10 * mm, bottomMargin=18 * mm,
        title=f"{meta.title} {meta.subject}".strip(), author=meta.company,
        subject=f"Reference {meta.ref}", keywords=meta.ref,
        creator="bpro HCM Report Kit")
    usable = pagesize[0] - 2 * margin

    h_company = ParagraphStyle("hc", fontName=bold, fontSize=13, textColor=NAVY, leading=16)
    h_title = ParagraphStyle("ht", fontName=bold, fontSize=10.5, textColor=GREEN, leading=13)
    small = ParagraphStyle("sm", fontName=regular, fontSize=7.4, textColor=GREY, leading=9.6)
    cell = ParagraphStyle("c", fontName=regular, fontSize=7.4, leading=9.4)
    cell_r = ParagraphStyle("cr", parent=cell, alignment=2)
    head = ParagraphStyle("h", fontName=bold, fontSize=7.4, leading=9.4, textColor=colors.white)
    head_r = ParagraphStyle("hr", parent=head, alignment=2)

    story = []
    brand_row = [Paragraph(_esc(meta.company), h_company)]
    brand_widths = [usable]
    if logo_bytes:
        try:
            from reportlab.platypus import Image
            brand_row.append(Image(BytesIO(logo_bytes), width=28 * mm,
                                   height=14 * mm, kind="proportional"))
            brand_widths = [usable - 30 * mm, 30 * mm]
        except Exception:  # an unreadable logo must never block a report
            brand_row = brand_row[:1]
    story.append(Table([brand_row], colWidths=brand_widths, style=[
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ALIGN", (-1, 0), (-1, 0), "RIGHT"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    story.append(Paragraph(_esc(meta.title + (f" — {meta.subject}" if meta.subject else "")), h_title))
    story.append(Spacer(1, 3 * mm))

    facts = [("Reference", meta.ref), ("Generated", meta.printed_text),
             ("Generated by", meta.user)] + list(meta.parameters) + list(summary or [])
    facts.append(("Records", fmt.inr(meta.records, 0)))
    pairs = []
    for i in range(0, len(facts), 2):
        left = facts[i]
        right = facts[i + 1] if i + 1 < len(facts) else ("", "")
        pairs.append([Paragraph(f"<b>{_esc(str(left[0]))}</b>", small),
                      Paragraph(_esc(str(left[1])), small),
                      Paragraph(f"<b>{_esc(str(right[0]))}</b>" if right[0] else "", small),
                      Paragraph(_esc(str(right[1])), small)])
    story.append(Table(pairs, colWidths=[usable * 0.14, usable * 0.36, usable * 0.14, usable * 0.36],
                       style=[("BACKGROUND", (0, 0), (-1, -1), LIGHT),
                              ("VALIGN", (0, 0), (-1, -1), "TOP"),
                              ("TOPPADDING", (0, 0), (-1, -1), 2),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    story.append(Spacer(1, 4 * mm))

    weights = []
    for index, (_key, label, kind) in enumerate(columns):
        lengths = [len(label)] + [len(_cell(r[index], kind)) for r in rows[:300]]
        weights.append(min(max(max(lengths), 6), 34))
    scale = usable / float(sum(weights))
    widths = [w * scale for w in weights]

    data = [[Paragraph(_esc(label), head_r if kind in NUMERIC else head)
             for _k, label, kind in columns]]
    for row in rows:
        data.append([Paragraph(_esc(_cell(value, kind)), cell_r if kind in NUMERIC else cell)
                     for value, (_k, _l, kind) in zip(row, columns)])
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#D5DBE2")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F7F9FB")]),
        ("TOPPADDING", (0, 0), (-1, -1), 2.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.2),
    ]
    if totals:
        total_row = []
        for position, (key, _label, kind) in enumerate(columns):
            if key in totals:
                total_row.append(Paragraph(f"<b>{_esc(_cell(totals[key], kind))}</b>",
                                           cell_r if kind in NUMERIC else cell))
            elif position == 0:
                total_row.append(Paragraph("<b>Total</b>", cell))
            else:
                total_row.append("")
        data.append(total_row)
        style += [("BACKGROUND", (0, -1), (-1, -1), LIGHT),
                  ("LINEABOVE", (0, -1), (-1, -1), 0.8, NAVY)]
    if not rows:
        data.append([Paragraph("No records.", cell)] + [""] * (len(columns) - 1))
        style.append(("SPAN", (0, -1), (-1, -1)))
    story.append(Table(data, colWidths=widths, repeatRows=1, style=TableStyle(style)))

    doc.build(story, canvasmaker=_numbered_canvas_factory(meta))
    return out.getvalue()
