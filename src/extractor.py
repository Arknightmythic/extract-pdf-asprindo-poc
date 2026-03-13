# src/extractor.py
# Algoritma ekstraksi PDF dari senior — dipertahankan 100%.
# Enhancement: per-page error isolation, scanned PDF detection.

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

BULLET_SYMBOLS = ('•', '–', '—', '·')


# ── Output Model ──────────────────────────────────────────────────

@dataclass
class ExtractionResult:
    cleaned_text: str
    total_pages: int = 0
    total_sections: int = 0
    is_scanned: bool = False
    extraction_mode: str = "page"
    source_filename: str = ""
    warnings: list = field(default_factory=list)


# ── Helper functions (dari senior, dipertahankan) ─────────────────

def fix_bullets_in_block(text: str) -> str:
    lines = text.splitlines()
    result = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()

        if line in BULLET_SYMBOLS:
            i += 1
            parts = []
            while i < len(lines):
                next_line = lines[i].strip()
                if next_line in BULLET_SYMBOLS or next_line == '' or re.match(r'^\d+\.$', next_line):
                    break
                parts.append(next_line)
                i += 1
            if parts:
                result.append(f"• {' '.join(parts)}")
            continue

        if re.match(r'^\d+\.$', line):
            num = line
            i += 1
            parts = []
            while i < len(lines):
                next_line = lines[i].strip()
                if next_line in BULLET_SYMBOLS or next_line == '' or re.match(r'^\d+\.$', next_line):
                    break
                parts.append(next_line)
                i += 1
            if parts:
                result.append(f"{num} {' '.join(parts)}")
            continue

        if line.startswith(tuple(f'{b} ' for b in BULLET_SYMBOLS)):
            parts = [line]
            i += 1
            while i < len(lines):
                next_line = lines[i].strip()
                if (next_line in BULLET_SYMBOLS
                        or next_line.startswith(tuple(f'{b} ' for b in BULLET_SYMBOLS))
                        or re.match(r'^\d+[.\)]', next_line)
                        or next_line == ''):
                    break
                parts.append(next_line)
                i += 1
            result.append(' '.join(parts))
            continue

        result.append(line)
        i += 1

    return '\n'.join(result)


def clean_table(table: list) -> list:
    if not table:
        return []

    normalized = [[str(c).strip() if c is not None else "" for c in row] for row in table]
    num_cols = max(len(r) for r in normalized)

    def get_non_empty_cols(rows, n):
        return [i for i in range(n) if any((r[i] if i < len(r) else "") != "" for r in rows)]

    ne1 = get_non_empty_cols(normalized, num_cols)
    filtered = [[row[i] if i < len(row) else "" for i in ne1] for row in normalized]

    merged = []
    for row in filtered:
        if all(c == "" for c in row):
            continue
        if merged and row[0] == "" and all(c == "" or merged[-1][i] != "" for i, c in enumerate(row)):
            for i, cell in enumerate(row):
                if cell:
                    merged[-1][i] = (merged[-1][i] + " " + cell).strip() if merged[-1][i] else cell
        else:
            merged.append(list(row))

    if not merged:
        return []

    n2 = max(len(r) for r in merged)
    ne2 = get_non_empty_cols(merged, n2)
    merged = [[row[i] if i < len(row) else "" for i in ne2] for row in merged]

    def can_merge(rows, a, b):
        return not any(
            (row[a] if a < len(row) else "") and (row[b] if b < len(row) else "")
            for row in rows
        )

    changed = True
    while changed:
        changed = False
        nc = len(merged[0]) if merged else 0
        i = 0
        while i < nc - 1:
            if can_merge(merged, i, i + 1):
                for row in merged:
                    a = row[i] if i < len(row) else ""
                    b = row[i + 1] if i + 1 < len(row) else ""
                    row[i] = (a + b).strip()
                    if i + 1 < len(row):
                        row.pop(i + 1)
                nc -= 1
                changed = True
            else:
                i += 1

    return [[c.replace('\n', ' ').strip() for c in row] for row in merged]


def format_table(table: list) -> str:
    cleaned = clean_table(table)
    if not cleaned:
        return ""

    col_widths = [
        max(len(row[i]) if i < len(row) else 0 for row in cleaned)
        for i in range(len(cleaned[0]))
    ]

    def fmt_row(row):
        return "| " + " | ".join(
            (row[i] if i < len(row) else "").ljust(col_widths[i])
            for i in range(len(col_widths))
        ) + " |"

    sep = "|-" + "-|-".join("-" * w for w in col_widths) + "-|"
    return "\n".join([fmt_row(cleaned[0]), sep] + [fmt_row(r) for r in cleaned[1:]])


def is_inside(inner, outer) -> bool:
    return (inner[0] >= outer[0] and inner[1] >= outer[1]
            and inner[2] <= outer[2] and inner[3] <= outer[3])


def is_section_heading(line: str) -> bool:
    line = line.strip()
    if not line or '|' in line or line.startswith('-'):
        return False
    if re.match(r'^\d{1,2}\.\s+[A-Z]', line) and not re.match(r'^\d+\.\d+', line):
        if len(line) <= 60 and not line.endswith('.'):
            return True
    words = line.split()
    if len(words) >= 3 and line.isupper() and len(line) > 10:
        return True
    return False


# ── Page extraction (per-page error isolation) ────────────────────

def extract_page_content(fitz_page, plumber_page, page_num: int, warnings: list) -> str:
    tables_with_pos = []
    try:
        all_tables = plumber_page.find_tables()
        bboxes = [t.bbox for t in all_tables]
        for i, tbl_obj in enumerate(all_tables):
            nested = any(j != i and is_inside(bboxes[i], bboxes[j]) for j in range(len(bboxes)))
            if nested:
                continue
            tbl_data = tbl_obj.extract()
            if tbl_data:
                y0, y1 = tbl_obj.bbox[1], tbl_obj.bbox[3]
                formatted = format_table(tbl_data)
                if formatted:
                    tables_with_pos.append((y0, y1, formatted))
    except Exception as e:
        warnings.append(f"Halaman {page_num}: gagal ekstrak tabel — {e}")

    content_items = []
    try:
        for block in fitz_page.get_text("blocks"):
            x0, y0, x1, y1, text, *_ = block
            text = text.strip()
            if not text:
                continue
            in_table = any(ty0 <= y0 <= ty1 or ty0 <= y1 <= ty1 for ty0, ty1, _ in tables_with_pos)
            if not in_table:
                fixed = fix_bullets_in_block(text)
                content_items.append((y0, "text", fixed))
    except Exception as e:
        warnings.append(f"Halaman {page_num}: gagal ekstrak teks — {e}")

    for y0, y1, formatted in tables_with_pos:
        content_items.append((y0, "table", f"\n[TABEL]\n{formatted}\n[/TABEL]"))

    content_items.sort(key=lambda x: x[0])
    result = "\n".join(content for _, _, content in content_items)
    return re.sub(r'\n{3,}', '\n\n', result).strip()


# ── Split strategies ──────────────────────────────────────────────

def split_by_page(fitz_doc, plumber_doc, warnings: list) -> list:
    sections = []
    for page_num, (fp, pp) in enumerate(zip(fitz_doc, plumber_doc.pages), start=1):
        try:
            content = extract_page_content(fp, pp, page_num, warnings)
            if content:
                sections.append({"title": f"Halaman {page_num}", "content": content, "page": page_num})
        except Exception as e:
            warnings.append(f"Halaman {page_num}: dilewati — {e}")
    return sections


def split_by_section(fitz_doc, plumber_doc, warnings: list) -> list:
    page_contents = []
    for pn, (fp, pp) in enumerate(zip(fitz_doc, plumber_doc.pages), start=1):
        try:
            content = extract_page_content(fp, pp, pn, warnings)
            page_contents.append((pn, content))
        except Exception as e:
            warnings.append(f"Halaman {pn}: dilewati — {e}")

    sections = []
    current_title = "Pendahuluan"
    current_lines = []
    current_page = 1
    heading_found = False

    for page_num, content in page_contents:
        for line in content.splitlines():
            if is_section_heading(line):
                if current_lines:
                    text = re.sub(r'\n{3,}', '\n\n', '\n'.join(current_lines)).strip()
                    if text:
                        sections.append({"title": current_title, "content": text, "page": current_page})
                current_title = line.strip()
                current_lines = []
                current_page = page_num
                heading_found = True
            else:
                current_lines.append(line)

    if current_lines:
        text = re.sub(r'\n{3,}', '\n\n', '\n'.join(current_lines)).strip()
        if text:
            sections.append({"title": current_title, "content": text, "page": current_page})

    if not heading_found:
        warnings.append("Tidak ada heading. Fallback ke mode per-halaman.")
        return split_by_page(fitz_doc, plumber_doc, warnings)

    return sections


def format_sections(sections: list, source_file: str) -> str:
    separator = "\n\n----TEXT----\n\n"
    lines = [
        f"DOKUMEN: {Path(source_file).name}",
        f"TOTAL SECTION: {len(sections)}",
        "FORMAT: LLM-Ready Text",
        "=" * 60,
    ]
    for i, section in enumerate(sections, start=1):
        lines.append(separator)
        lines.append(f"[SECTION {i} | {section['title']} | Hal. {section['page']}]")
        lines.append("")
        lines.append(section['content'])
    return '\n'.join(lines)


# ── Scanned detection ─────────────────────────────────────────────

def is_scanned(fitz_doc) -> bool:
    try:
        total = sum(len(p.get_text()) for p in fitz_doc)
        return total < 100
    except Exception:
        return True


# ── Main Extractor ────────────────────────────────────────────────

class PDFExtractor:
    """
    Ekstrak teks dari PDF.
    - PDF dengan text layer → algoritma senior (pdfplumber + fitz)
    - PDF scanned → fallback ke OCR provider (Gemini / Ollama)
    """

    def extract(
        self,
        file_path: str,
        mode: str = "page",
        ocr_fallback_fn: Optional[Callable[[str], str]] = None,
    ) -> ExtractionResult:
        try:
            import fitz
            import pdfplumber
        except ImportError as e:
            raise RuntimeError(f"Dependency kurang: {e}")

        source_name = Path(file_path).name
        warnings = []

        print(f"[Extractor] {source_name} | mode: {mode}")

        fitz_doc = fitz.open(file_path)
        total_pages = len(fitz_doc)

        # Scanned PDF → OCR fallback
        if is_scanned(fitz_doc):
            fitz_doc.close()
            print(f"[Extractor] ⚠️ PDF scanned ({total_pages} hal.) → OCR fallback")
            warnings.append("PDF scanned — tidak ada text layer.")

            if ocr_fallback_fn:
                try:
                    text = ocr_fallback_fn(file_path)
                    if text:
                        return ExtractionResult(
                            cleaned_text=text,
                            total_pages=total_pages,
                            total_sections=1,
                            is_scanned=True,
                            extraction_mode="ocr_fallback",
                            source_filename=source_name,
                            warnings=warnings,
                        )
                except Exception as e:
                    warnings.append(f"OCR fallback gagal: {e}")
                    print(f"[Extractor] ❌ OCR fallback error: {e}")

            return ExtractionResult(
                cleaned_text="",
                total_pages=total_pages,
                is_scanned=True,
                extraction_mode="none",
                source_filename=source_name,
                warnings=warnings,
            )

        # Normal extraction
        plumber_doc = pdfplumber.open(file_path)
        try:
            sections = (
                split_by_section(fitz_doc, plumber_doc, warnings)
                if mode == "section"
                else split_by_page(fitz_doc, plumber_doc, warnings)
            )
            cleaned_text = format_sections(sections, file_path)
        finally:
            fitz_doc.close()
            plumber_doc.close()

        print(f"[Extractor] ✅ {total_pages} hal., {len(sections)} sections")

        return ExtractionResult(
            cleaned_text=cleaned_text,
            total_pages=total_pages,
            total_sections=len(sections),
            is_scanned=False,
            extraction_mode=mode,
            source_filename=source_name,
            warnings=warnings,
        )
