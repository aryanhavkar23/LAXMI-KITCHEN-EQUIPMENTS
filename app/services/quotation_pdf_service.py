"""ReportLab PDF generator reproducing the Laxmi Kitchen Equipments quotation format."""

from decimal import Decimal
import json
from pathlib import Path
import re
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.company_config import CompanyConfigError, company_config
from app.config import settings
from app.models.quotation import Quotation
from app.models.quotation_revision import QuotationRevision

LIGHT_BLUE = colors.HexColor("#C9DCEB")
LIGHT_PEACH = colors.HexColor("#F7E1D7")
BORDER_BLACK = colors.HexColor("#222222")


def _fmt_money(amount: Decimal) -> str:
    """Format Decimal using Rs. prefix for reliable built-in Helvetica PDF rendering."""
    return f"Rs. {amount:,.2f}"


def _safe_text(value: str | None, fallback: str = "") -> str:
    if not value:
        return fallback
    return escape(value).replace("\n", "<br/>")


def _sanitize_filename(quotation_number: str, revision_number: int) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "_", quotation_number)
    return f"{cleaned}_rev{revision_number}.pdf"


def _draw_watermark(canvas: object, doc: object, label: str) -> None:
    """Draw a subtle diagonal watermark on each page."""
    canvas.saveState()  # type: ignore[attr-defined]
    canvas.setFont("Helvetica-Bold", 34)  # type: ignore[attr-defined]
    canvas.setFillColor(colors.Color(0.75, 0.75, 0.75, alpha=0.25))  # type: ignore[attr-defined]
    canvas.translate(A4[0] / 2, A4[1] / 2)  # type: ignore[attr-defined]
    canvas.rotate(38)  # type: ignore[attr-defined]
    canvas.drawCentredString(0, 0, label)  # type: ignore[attr-defined]
    canvas.restoreState()  # type: ignore[attr-defined]


class QuotationPDFService:
    """Generates structured, multi-page ReportLab PDFs for quotation revisions."""

    @staticmethod
    def generate_pdf(quotation: Quotation, revision: QuotationRevision) -> Path:
        bank_data = company_config.bank_details_dict()
        if revision.bank_details_snapshot:
            try:
                bank_data = json.loads(revision.bank_details_snapshot)
            except json.JSONDecodeError:
                pass
        company_config.validate_for_quotation_output(bank_data=bank_data)

        output_dir = settings.generated_quotations_dir.resolve()
        output_dir.mkdir(parents=True, exist_ok=True)

        filename = _sanitize_filename(quotation.quotation_number, revision.revision_number)
        output_path = (output_dir / filename).resolve()
        if output_path.parent != output_dir:
            raise ValueError("Invalid PDF output path.")

        styles = getSampleStyleSheet()
        normal_8 = ParagraphStyle(
            "LaxmiNormal8",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=8,
            leading=10,
        )
        bold_8 = ParagraphStyle(
            "LaxmiBold8",
            parent=normal_8,
            fontName="Helvetica-Bold",
        )
        center_8 = ParagraphStyle(
            "LaxmiCenter8",
            parent=normal_8,
            alignment=TA_CENTER,
        )
        right_8 = ParagraphStyle(
            "LaxmiRight8",
            parent=normal_8,
            alignment=TA_RIGHT,
        )
        header_title = ParagraphStyle(
            "LaxmiHeaderTitle",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=14,
            leading=16,
            alignment=TA_CENTER,
        )
        banner_style = ParagraphStyle(
            "LaxmiBanner",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=11,
            leading=13,
            alignment=TA_CENTER,
        )
        section_title = ParagraphStyle(
            "LaxmiSectionTitle",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=9,
            leading=11,
        )

        page_width = A4[0] - 20 * mm  # ~190mm usable width
        story: list[object] = []

        # 1. Company Header (Left Logo | Center Info | Right ISO Logo)
        left_cell: object = Paragraph("<b>LAXMI</b><br/>LOGO", center_8)
        if company_config.left_logo_path.is_file():
            left_cell = Image(str(company_config.left_logo_path), width=28 * mm, height=20 * mm)

        right_cell: object = Paragraph("<b>ISO</b><br/>9001:2015<br/>CERTIFIED", center_8)
        if company_config.iso_logo_path.is_file():
            right_cell = Image(str(company_config.iso_logo_path), width=24 * mm, height=20 * mm)

        center_html = (
            f"<b>{escape(company_config.company_name)}</b><br/>"
            f"<font size='7.5'>{escape(company_config.company_address)}<br/>"
            f"Phone:- {escape(company_config.company_phones)}<br/>"
            f"Web :- {escape(company_config.company_website)}<br/>"
            f"Email - {escape(company_config.company_email)}</font>"
        )
        header_table = Table(
            [[left_cell, Paragraph(center_html, center_8), right_cell]],
            colWidths=[35 * mm, page_width - 70 * mm, 35 * mm],
        )
        header_table.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 0.8, BORDER_BLACK),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER_BLACK),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(header_table)

        # 2. QUOTATION Title Banner
        rev_status = getattr(revision, "revision_status", quotation.status)
        title_text = "QUOTATION"
        if rev_status == "DRAFT":
            title_text = "QUOTATION (DRAFT — PROTOTYPE)"
        elif not getattr(revision, "financial_verified", False):
            title_text = f"QUOTATION ({rev_status} — PROTOTYPE)"
        title_table = Table([[Paragraph(title_text, banner_style)]], colWidths=[page_width])
        title_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), LIGHT_BLUE),
                    ("BOX", (0, 0), (-1, -1), 0.8, BORDER_BLACK),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(title_table)

        # 3. Customer & Quotation Info (Side by Side)
        left_info = [
            f"<b>TO,</b> {escape(revision.customer_name_snapshot)}",
            f"<b>CONTACT PERSON:</b> {escape(revision.customer_contact_person_snapshot or 'Not Specified')}",
            f"<b>CONTACT NO:</b> {escape(revision.customer_phone_snapshot or 'Not Specified')}",
            f"<b>ADDRESS:</b> {escape(revision.customer_address_snapshot or 'Not Specified')}",
            f"<b>EMAIL ID:</b> {escape(revision.customer_email_snapshot or 'Not Specified')}",
        ]
        right_info = [
            f"<b>DATE:</b> {revision.quotation_date.strftime('%d.%m.%Y')}",
            f"<b>QUOTATION NO:</b> {escape(quotation.quotation_number)} (Rev {revision.revision_number})",
            f"<b>PREPARED BY:</b> {escape(revision.prepared_by or 'Not Specified')}",
            f"<b>MOBILE NO:</b> {escape(company_config.sales_mobile)}",
            f"<b>EMAIL ID:</b> {escape(company_config.sales_email)}",
            f"<b>WEB:</b> {escape(company_config.company_website)}",
        ]
        info_table = Table(
            [
                [
                    Paragraph("<br/>".join(left_info), normal_8),
                    Paragraph("<br/>".join(right_info), normal_8),
                ]
            ],
            colWidths=[page_width * 0.58, page_width * 0.42],
        )
        info_table.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 0.8, BORDER_BLACK),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER_BLACK),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(info_table)

        # 4. Subject Bar
        subject_table = Table(
            [[Paragraph(f"<b>SUBJECT : {escape(revision.subject)}</b>", center_8)]],
            colWidths=[page_width],
        )
        subject_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), LIGHT_PEACH),
                    ("BOX", (0, 0), (-1, -1), 0.8, BORDER_BLACK),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        story.append(subject_table)

        # 5. Product Item Table (8 columns matching screenshot)
        col_widths = [
            12 * mm,  # SR NO
            34 * mm,  # NAME OF ITEM
            46 * mm,  # DESCRIPTION
            24 * mm,  # SIZE
            13 * mm,  # GST
            15 * mm,  # QTY
            22 * mm,  # RATE
            24 * mm,  # AMOUNT
        ]
        item_rows: list[list[object]] = [
            [
                Paragraph("<b>SR NO</b>", center_8),
                Paragraph("<b>NAME OF ITEM</b>", center_8),
                Paragraph("<b>DESCRIPTION</b>", center_8),
                Paragraph("<b>SIZE</b>", center_8),
                Paragraph("<b>GST</b>", center_8),
                Paragraph("<b>QTY</b>", center_8),
                Paragraph("<b>RATE</b>", center_8),
                Paragraph("<b>AMOUNT</b>", center_8),
            ]
        ]

        for item in revision.items:
            desc_parts = []
            if item.description_snapshot:
                desc_parts.append(_safe_text(item.description_snapshot))
            if item.material_snapshot:
                desc_parts.append(f"Material: {escape(item.material_snapshot)}")
            desc_html = "<br/>".join(desc_parts) if desc_parts else "Not Specified"

            qty_str = f"{item.quantity:g} {escape(item.unit)}"
            item_rows.append(
                [
                    Paragraph(str(item.serial_number), center_8),
                    Paragraph(_safe_text(item.product_name_snapshot), normal_8),
                    Paragraph(desc_html, normal_8),
                    Paragraph(_safe_text(item.dimensions_snapshot, "Not Specified"), normal_8),
                    Paragraph(f"{item.gst_rate:g}%", center_8),
                    Paragraph(qty_str, center_8),
                    Paragraph(_fmt_money(item.unit_price), right_8),
                    Paragraph(_fmt_money(item.line_amount), right_8),
                ]
            )

        # 6. Subtotal, Additional Charges, Total, GST, Grand Total rows
        packing_display = (
            _fmt_money(revision.packing_charge)
            if revision.packing_charge > Decimal("0.00")
            else "AS ACTUAL"
        )
        transport_display = (
            _fmt_money(revision.transportation_charge)
            if revision.transportation_charge > Decimal("0.00")
            else "EXTRA"
        )
        install_display = (
            _fmt_money(revision.installation_charge)
            if revision.installation_charge > Decimal("0.00")
            else "AS ACTUAL"
        )

        summary_start_row = len(item_rows)
        item_rows.extend(
            [
                [
                    Paragraph("<b>SUB TOTAL</b>", bold_8),
                    "", "", "", "", "", "",
                    Paragraph(f"<b>{_fmt_money(revision.subtotal)}</b>", right_8),
                ],
                [
                    Paragraph("Packing @1%", normal_8),
                    "", "", "", "", "", "",
                    Paragraph(packing_display, right_8),
                ],
                [
                    Paragraph("Transportation", normal_8),
                    "", "", "", "", "", "",
                    Paragraph(transport_display, right_8),
                ],
                [
                    Paragraph("Installation Charges (in pune 3%; out of pune 6%)", normal_8),
                    "", "", "", "", "", "",
                    Paragraph(install_display, right_8),
                ],
                [
                    Paragraph("<b>TOTAL</b>", bold_8),
                    "", "", "", "", "", "",
                    Paragraph(f"<b>{_fmt_money(revision.taxable_amount)}</b>", right_8),
                ],
                [
                    Paragraph("GST 18% (Prototype Item-Level Sum)", normal_8),
                    "", "", "", "", "", "",
                    Paragraph(_fmt_money(revision.total_tax), right_8),
                ],
                [
                    Paragraph("<b>GRAND TOTAL</b>", bold_8),
                    "", "", "", "", "", "",
                    Paragraph(f"<b>{_fmt_money(revision.grand_total)}</b>", right_8),
                ],
            ]
        )
        grand_total_row = len(item_rows) - 1

        table_style = [
            ("BOX", (0, 0), (-1, -1), 0.8, BORDER_BLACK),
            ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER_BLACK),
            ("BACKGROUND", (0, 0), (-1, 0), LIGHT_BLUE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]
        for r in range(summary_start_row, len(item_rows)):
            table_style.append(("SPAN", (0, r), (6, r)))
        table_style.append(("NOSPLIT", (0, summary_start_row), (-1, -1)))
        table_style.append(("BACKGROUND", (0, grand_total_row), (-1, grand_total_row), LIGHT_BLUE))

        items_table = Table(item_rows, colWidths=col_widths, repeatRows=1)
        items_table.setStyle(TableStyle(table_style))
        story.append(items_table)
        story.append(Spacer(1, 3 * mm))

        # 7, 8, 9. Terms and Condition, Material Specifications, Warranty
        for heading, text_body in (
            ("Terms and Condition", revision.terms_and_conditions_text),
            ("Material Specifications", revision.material_specifications_text),
            ("Warranty", revision.warranty_text),
        ):
            if text_body:
                sec_table = Table(
                    [
                        [Paragraph(f"<b>{escape(heading)}</b>", section_title)],
                        [Paragraph(_safe_text(text_body), normal_8)],
                    ],
                    colWidths=[page_width],
                )
                sec_table.setStyle(
                    TableStyle(
                        [
                            ("BOX", (0, 0), (-1, -1), 0.7, BORDER_BLACK),
                            ("LINEBELOW", (0, 0), (0, 0), 0.5, BORDER_BLACK),
                            ("NOSPLIT", (0, 0), (-1, -1)),
                            ("LEFTPADDING", (0, 0), (-1, -1), 5),
                            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                            ("TOPPADDING", (0, 0), (-1, -1), 3),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                        ]
                    )
                )
                story.append(sec_table)
                story.append(Spacer(1, 2 * mm))

        # 10. Validity Banner
        validity_table = Table(
            [
                [
                    Paragraph(
                        f"<b>NOTE: QUOTATION VALID ONLY FOR {revision.validity_days} DAYS</b>",
                        center_8,
                    )
                ]
            ],
            colWidths=[page_width],
        )
        validity_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), LIGHT_BLUE),
                    ("BOX", (0, 0), (-1, -1), 0.8, BORDER_BLACK),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        story.append(validity_table)
        story.append(Spacer(1, 2 * mm))

        # 11. Bank Details (validated at start of generate_pdf)
        bank_table = Table(
            [
                [Paragraph("<b>Bank Details</b>", center_8), ""],
                [Paragraph("<b>Account name</b>", normal_8), Paragraph(escape(bank_data.get("account_name", "")), normal_8)],
                [Paragraph("<b>Account number</b>", normal_8), Paragraph(escape(bank_data.get("account_number", "")), normal_8)],
                [Paragraph("<b>Bank name</b>", normal_8), Paragraph(escape(bank_data.get("bank_name", "")), normal_8)],
                [Paragraph("<b>IFSC code</b>", normal_8), Paragraph(escape(bank_data.get("ifsc_code", "")), normal_8)],
                [Paragraph("<b>GSTIN</b>", normal_8), Paragraph(escape(bank_data.get("gstin", "")), normal_8)],
            ],
            colWidths=[45 * mm, 85 * mm],
            hAlign="LEFT",
        )
        bank_table.setStyle(
            TableStyle(
                [
                    ("SPAN", (0, 0), (1, 0)),
                    ("BOX", (0, 0), (-1, -1), 0.8, BORDER_BLACK),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER_BLACK),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 2),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ]
            )
        )
        story.append(bank_table)
        story.append(Spacer(1, 10 * mm))

        # 12. Signature Footer
        sig_table = Table(
            [
                [
                    Paragraph("<b>CUSTOMER SIGNATURE</b>", normal_8),
                    Paragraph("<b>FOR LAXMI KITCHEN EQUIPMENTS</b>", right_8),
                ]
            ],
            colWidths=[page_width * 0.5, page_width * 0.5],
        )
        sig_table.setStyle(
            TableStyle(
                [
                    ("TOPPADDING", (0, 0), (-1, -1), 8),
                ]
            )
        )
        story.append(sig_table)

        watermark_label = (
            "DRAFT - PROTOTYPE"
            if rev_status == "DRAFT" or not getattr(revision, "financial_verified", False)
            else "PROTOTYPE COPY"
        )

        def _on_page(canvas: object, doc_obj: object) -> None:
            _draw_watermark(canvas, doc_obj, watermark_label)

        doc = SimpleDocTemplate(
            str(output_path),
            pagesize=A4,
            leftMargin=10 * mm,
            rightMargin=10 * mm,
            topMargin=10 * mm,
            bottomMargin=10 * mm,
            title=f"{quotation.quotation_number} - {company_config.company_name}",
        )
        doc.build(story, onFirstPage=_on_page, onLaterPages=_on_page)

        revision.pdf_filename = filename
        return output_path
