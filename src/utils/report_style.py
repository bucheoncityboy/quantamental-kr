"""Unified report styling — all phase outputs share this."""

from openpyxl.styles import (
    Font, PatternFill, Border, Side, Alignment, numbers
)
from openpyxl.utils import get_column_letter

# ═══════════ Brand Identity ═══════════
BRAND = "Quantamental Engine"
VERSION = "v2.0"
PRIMARY = "1F4E79"       # Navy
SECONDARY = "2E75B6"     # Medium blue
ACCENT = "4472C4"        # Light blue
SUCCESS = "C6EFCE"       # Green
DANGER = "FFC7CE"        # Red
WARNING = "FFEB9C"       # Yellow
CASH_COLOR = "BDD7EE"    # Light blue
MUTED = "F2F2F2"         # Light gray

# ═══════ Fonts ═══════
TITLE_FONT = Font(name="맑은 고딕", bold=True, size=16, color=PRIMARY)
SUBTITLE_FONT = Font(name="맑은 고딕", bold=True, size=12, color="333333")
SECTION_FONT = Font(name="맑은 고딕", bold=True, size=11, color=PRIMARY)
HEADER_FONT = Font(name="맑은 고딕", bold=True, size=10, color="FFFFFF")
BODY_FONT = Font(name="맑은 고딕", size=10)
BOLD_FONT = Font(name="맑은 고딕", bold=True, size=10)
SMALL_FONT = Font(name="맑은 고딕", size=9, color="666666")
WARN_FONT = Font(name="맑은 고딕", bold=True, size=9, color="CC0000")
FOOTER_FONT = Font(name="맑은 고딕", size=8, color="999999", italic=True)

# ═══════ Fills ═══════
HEADER_FILL = PatternFill(start_color=PRIMARY, end_color=PRIMARY, fill_type="solid")
SUBHEADER_FILL = PatternFill(start_color="D6E4F0", end_color="D6E4F0", fill_type="solid")
SUCCESS_FILL = PatternFill(start_color=SUCCESS, end_color=SUCCESS, fill_type="solid")
DANGER_FILL = PatternFill(start_color=DANGER, end_color=DANGER, fill_type="solid")
WARNING_FILL = PatternFill(start_color=WARNING, end_color=WARNING, fill_type="solid")
CASH_FILL = PatternFill(start_color=CASH_COLOR, end_color=CASH_COLOR, fill_type="solid")
MUTED_FILL = PatternFill(start_color=MUTED, end_color=MUTED, fill_type="solid")
ROW_ALT_FILL = PatternFill(start_color="F5F8FC", end_color="F5F8FC", fill_type="solid")

# ═══════ Borders ═══════
THIN_BORDER = Border(
    left=Side(style="thin", color="D0D0D0"),
    right=Side(style="thin", color="D0D0D0"),
    top=Side(style="thin", color="D0D0D0"),
    bottom=Side(style="thin", color="D0D0D0"),
)
BOTTOM_BORDER = Border(bottom=Side(style="medium", color=PRIMARY))
TOP_BORDER = Border(top=Side(style="medium", color=PRIMARY))

# ═══════ Alignment ═══════
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
LEFT = Alignment(horizontal="left", vertical="center", wrap_text=True)
RIGHT = Alignment(horizontal="right", vertical="center")

# ═══════ Number Formats ═══════
PCT_FMT = '0.00%'
KRW_FMT = '#,##0'
NUM_FMT = '#,##0.00'

# ═══════ Helper Functions ═══════

def style_header_row(ws, row: int, ncols: int):
    """Apply header styling to a row."""
    for col in range(1, ncols + 1):
        c = ws.cell(row=row, column=col)
        c.font = HEADER_FONT
        c.fill = HEADER_FILL
        c.alignment = CENTER
        c.border = THIN_BORDER


def style_data_row(ws, row: int, ncols: int, fill=None):
    """Apply data row styling."""
    for col in range(1, ncols + 1):
        c = ws.cell(row=row, column=col)
        c.font = BODY_FONT
        c.border = THIN_BORDER
        c.alignment = CENTER
        if fill:
            c.fill = fill


def style_data_cell(ws, row: int, col: int, fmt: str | None = None, bold: bool = False):
    """Style a single data cell."""
    c = ws.cell(row=row, column=col)
    c.font = BOLD_FONT if bold else BODY_FONT
    c.border = THIN_BORDER
    c.alignment = CENTER
    if fmt:
        c.number_format = fmt
    return c


def auto_width(ws, min_width: int = 10, max_width: int = 40):
    """Auto-fit column widths."""
    for col_cells in ws.columns:
        col_letter = get_column_letter(col_cells[0].column)
        mx = min_width
        for cell in col_cells:
            if cell.value:
                mx = max(mx, min(len(str(cell.value)) + 3, max_width))
        ws.column_dimensions[col_letter].width = mx


def add_title_block(ws, title: str, subtitle: str = "", row: int = 1):
    """Add a title + subtitle block spanning A1:F1."""
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=7)
    c = ws.cell(row=row, column=1, value=title)
    c.font = TITLE_FONT
    c.alignment = Alignment(horizontal="center")

    if subtitle:
        ws.merge_cells(start_row=row + 1, start_column=1, end_row=row + 1, end_column=7)
        c = ws.cell(row=row + 1, column=1, value=subtitle)
        c.font = Font(name="맑은 고딕", size=10, color="666666")
        c.alignment = Alignment(horizontal="center")
        return row + 3
    return row + 2


def add_footer(ws):
    """Add a standard footer to a worksheet."""
    lr = ws.max_row + 2
    ws.merge_cells(start_row=lr, start_column=1, end_row=lr, end_column=7)
    from datetime import datetime
    c = ws.cell(row=lr, column=1,
                value=f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')} | {BRAND} {VERSION} | For HTS Manual Execution Only")
    c.font = FOOTER_FONT
    c.alignment = Alignment(horizontal="center")


def add_kpi_grid(ws, start_row: int, kpis: list[tuple[str, str, str]]):
    """Add KPI cards: (label, value, description)."""
    for i, (label, val, desc) in enumerate(kpis):
        r = start_row + i
        ws.cell(row=r, column=1, value=label).font = BOLD_FONT
        ws.cell(row=r, column=2, value=val).font = Font(name="맑은 고딕", bold=True, size=14, color=PRIMARY)
        ws.cell(row=r, column=3, value=desc).font = SMALL_FONT
        for j in range(1, 4):
            ws.cell(row=r, column=j).border = THIN_BORDER
            ws.cell(row=r, column=j).fill = ROW_ALT_FILL if i % 2 == 0 else PatternFill()
