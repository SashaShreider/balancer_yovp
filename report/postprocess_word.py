"""Приведение Word-отчёта к ГОСТ-подобному виду."""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
DOCX = ROOT / "report" / "dist" / "report.docx"


def set_run_font(run, size: float = 12, bold: bool | None = None) -> None:
    run.font.name = "Times New Roman"
    run.font.size = Pt(size)
    run._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    run._element.rPr.rFonts.set(qn("w:cs"), "Times New Roman")
    if bold is not None:
        run.bold = bold


def shade_cell(cell, color: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), color)
    tc_pr.append(shd)


def repeat_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def add_page_field(paragraph) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run()
    set_run_font(run, 10)
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(begin)
    run._r.append(instr)
    run._r.append(separate)
    run._r.append(end)


def insert_toc(doc: Document) -> None:
    for paragraph in doc.paragraphs:
        if paragraph.text.strip() != "[[TOC]]":
            continue
        for run in list(paragraph.runs):
            run._r.getparent().remove(run._r)
        run = paragraph.add_run()
        set_run_font(run, 12)
        begin = OxmlElement("w:fldChar")
        begin.set(qn("w:fldCharType"), "begin")
        instr = OxmlElement("w:instrText")
        instr.set(qn("xml:space"), "preserve")
        instr.text = r'TOC \o "1-3" \h \z \u'
        separate = OxmlElement("w:fldChar")
        separate.set(qn("w:fldCharType"), "separate")
        placeholder = OxmlElement("w:t")
        placeholder.text = "Обновите поле (F9), чтобы построить содержание"
        end = OxmlElement("w:fldChar")
        end.set(qn("w:fldCharType"), "end")
        run._r.append(begin)
        run._r.append(instr)
        run._r.append(separate)
        run._r.append(placeholder)
        run._r.append(end)
        break


def main() -> None:
    doc = Document(str(DOCX))
    section = doc.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.left_margin = Cm(3)
    section.right_margin = Cm(1.5)
    section.top_margin = Cm(2)
    section.bottom_margin = Cm(2)
    section.different_first_page_header_footer = True

    footer = section.footer
    footer.is_linked_to_previous = False
    for paragraph in list(footer.paragraphs):
        paragraph.clear()
    add_page_field(footer.paragraphs[0])

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(12)
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    normal.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    normal.paragraph_format.first_line_indent = Cm(1.25)
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    heading_sizes = {1: 16, 2: 14, 3: 12}
    for level, size in heading_sizes.items():
        style = styles[f"Heading {level}"]
        style.font.name = "Times New Roman"
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor(0, 0, 0)
        style.paragraph_format.first_line_indent = Cm(0)
        style.paragraph_format.space_before = Pt(12)
        style.paragraph_format.space_after = Pt(6)
        style.paragraph_format.keep_with_next = True
        if level == 1:
            style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER

    for style_name in ("Caption", "TOCHeading", "TitleCenter", "CodeBlock"):
        if style_name not in styles:
            if style_name == "CodeBlock":
                styles.add_style(style_name, WD_STYLE_TYPE.PARAGRAPH)
            else:
                continue
        style = styles[style_name]
        style.font.name = "Times New Roman"
        style.font.size = Pt(14 if style_name == "TOCHeading" else 12)
        style.font.color.rgb = RGBColor(0, 0, 0)
        style.paragraph_format.first_line_indent = Cm(0)
        if style_name == "CodeBlock":
            style.font.name = "Courier New"
            style.font.size = Pt(9)
            style.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
        else:
            style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if style_name == "Caption":
            style.paragraph_format.space_before = Pt(6)
            style.paragraph_format.space_after = Pt(6)
        if style_name == "TOCHeading":
            style.font.bold = True
            style.paragraph_format.space_before = Pt(0)
            style.paragraph_format.space_after = Pt(12)

    # Титульная страница: поля и заголовки по центру.
    for paragraph in doc.paragraphs[:17]:
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.first_line_indent = Cm(0)

    # Центрировать подписи и абзацы с рисунками; убрать отступы у подписей.
    for paragraph in doc.paragraphs:
        if paragraph.style.name in ("Caption", "TOCHeading", "TitleCenter"):
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            paragraph.paragraph_format.first_line_indent = Cm(0)
        if paragraph._element.xpath(".//w:drawing"):
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            paragraph.paragraph_format.first_line_indent = Cm(0)
            paragraph.paragraph_format.space_before = Pt(6)
            paragraph.paragraph_format.space_after = Pt(3)

        text = paragraph.text.strip()
        is_code = (
            text.startswith("listen: ")
            or text.startswith('{"time"')
            or text.startswith("new = alpha * measured")
            or text.startswith("python -m pytest tests -q")
        )
        if is_code:
            paragraph.style = doc.styles["CodeBlock"]
            paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
            paragraph.paragraph_format.first_line_indent = Cm(0)
            paragraph.paragraph_format.space_before = Pt(4)
            paragraph.paragraph_format.space_after = Pt(4)
            paragraph.paragraph_format.line_spacing_rule = (
                WD_LINE_SPACING.SINGLE
            )
            paragraph.paragraph_format.keep_together = True
            for run in paragraph.runs:
                set_run_font(run, 9)
                run.font.name = "Courier New"

    # Единый размер рисунков 16 см по ширине.
    for shape in doc.inline_shapes:
        old_width = shape.width
        old_height = shape.height
        new_width = Cm(16)
        shape.width = new_width
        shape.height = int(new_width * old_height / old_width)

    # Таблицы: сетка, TNR 10, шапка полужирная с заливкой.
    for table in doc.tables:
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        table_width = Cm(16.5)
        column_width = int(table_width / max(1, len(table.columns)))
        for column in table.columns:
            column.width = column_width
        if table.rows:
            repeat_header(table.rows[0])
        font_size = 10 if len(table.columns) <= 3 else 8.5
        for row_index, row in enumerate(table.rows):
            for cell in row.cells:
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                if row_index == 0:
                    shade_cell(cell, "E7E6E6")
                for paragraph in cell.paragraphs:
                    paragraph.paragraph_format.first_line_indent = Cm(0)
                    paragraph.paragraph_format.space_after = Pt(0)
                    paragraph.paragraph_format.line_spacing_rule = (
                        WD_LINE_SPACING.SINGLE
                    )
                    for run in paragraph.runs:
                        set_run_font(
                            run,
                            font_size,
                            bold=True if row_index == 0 else None,
                        )

    insert_toc(doc)
    settings = doc.settings._element
    update_fields = OxmlElement("w:updateFields")
    update_fields.set(qn("w:val"), "true")
    settings.append(update_fields)

    doc.core_properties.author = ""
    doc.save(str(DOCX))
    print(f"saved {DOCX}")


if __name__ == "__main__":
    main()
