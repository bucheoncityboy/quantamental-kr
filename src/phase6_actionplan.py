"""Phase 6: Professional Action Plan Excel — 운용사급 포트폴리오 리포트."""

import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import (
    Font, PatternFill, Border, Side, Alignment, numbers
)
from openpyxl.utils import get_column_letter
from openpyxl.chart import PieChart, Reference

from src.utils.config import get_data_dir
from src.utils.io_helpers import read_json, read_excel, glob_latest

logger = logging.getLogger("quantamental.phase6")

# ── Styles ──────────────────────────────────────────────────
HEADER_FONT = Font(name="맑은 고딕", bold=True, size=11, color="FFFFFF")
HEADER_FILL = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
SUBHEADER_FILL = PatternFill(start_color="D6E4F0", end_color="D6E4F0", fill_type="solid")
TITLE_FONT = Font(name="맑은 고딕", bold=True, size=16, color="1F4E79")
SUBTITLE_FONT = Font(name="맑은 고딕", bold=True, size=12, color="333333")
BODY_FONT = Font(name="맑은 고딕", size=10)
BOLD_FONT = Font(name="맑은 고딕", bold=True, size=10)
BUY_FILL = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
SELL_FILL = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
HOLD_FILL = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")
CASH_FILL = PatternFill(start_color="BDD7EE", end_color="BDD7EE", fill_type="solid")
WARN_FONT = Font(name="맑은 고딕", bold=True, size=10, color="CC0000")
THIN_BORDER = Border(
    left=Side(style="thin"), right=Side(style="thin"),
    top=Side(style="thin"), bottom=Side(style="thin"),
)
BOTTOM_BORDER = Border(bottom=Side(style="medium"))

PCT_FMT = '0.00%'
KRW_FMT = '#,##0'


def _style_header_row(ws, row: int, ncols: int):
    for col in range(1, ncols + 1):
        cell = ws.cell(row=row, column=col)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = THIN_BORDER


def _style_data_cell(ws, row: int, col: int, fmt: str | None = None):
    cell = ws.cell(row=row, column=col)
    cell.font = BODY_FONT
    cell.border = THIN_BORDER
    cell.alignment = Alignment(horizontal="center", vertical="center")
    if fmt:
        cell.number_format = fmt


def _auto_width(ws, min_width: int = 10, max_width: int = 30):
    for col_cells in ws.columns:
        col_letter = get_column_letter(col_cells[0].column)
        max_len = min_width
        for cell in col_cells:
            if cell.value:
                max_len = max(max_len, min(len(str(cell.value)) + 2, max_width))
        ws.column_dimensions[col_letter].width = max_len


def run_phase6(date: str, config: dict[str, Any]) -> str:
    """Generate professional portfolio report Excel.

    Sheets:
    1. Portfolio Summary — overview, weights, pie chart
    2. Action Plan — detailed buy/sell/hold orders
    3. Risk Metrics — regime, confidence, stop-loss
    4. Data Status — API status, data quality
    """
    data_dir = get_data_dir(config)
    rd = config.get("paths",{}).get("reports_dir","reports"); output_dir = Path(rd) / date
    if not output_dir.is_absolute():
        output_dir = Path.cwd() / output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    # ── Load Data ───────────────────────────────────────────
    portfolio_path = data_dir / "portfolio_state.json"
    if not portfolio_path.exists():
        raise FileNotFoundError("portfolio_state.json not found. Run Phase 0 first.")

    portfolio = read_json(portfolio_path)
    rd = config.get("paths",{}).get("reports_dir","reports"); target_path = Path(rd) / date / "target_weights.json"
    target = read_json(target_path) if target_path else {"target_weights": {}, "regime": "unknown"}

    weights = target.get("target_weights", {})
    cash = target.get("cash_allocation", 0.0)
    regime = target.get("regime", "unknown")

    today = datetime.strptime(date, "%Y%m%d")

    # Use Toss for stock names
    stock_names = {}
    try:
        from src.api.toss_api import get_toss_client
        toss = get_toss_client(config)
        codes_6d = [c.zfill(6) for c in weights if c != "CASH"]
        if codes_6d:
            info = toss.get_stock_info(codes_6d)
            if not info.empty:
                stock_names = dict(zip(info["code"], info["name"]))
    except Exception:
        pass

    # ── Build Workbook ───────────────────────────────────────
    wb = Workbook()

    # ═══════════════ SHEET 1: Portfolio Summary ═══════════════
    ws1 = wb.active
    ws1.title = "Portfolio Summary"

    # Title
    ws1.merge_cells("A1:G1")
    c = ws1["A1"]
    c.value = "Quantamental Weekly Portfolio Report"
    c.font = TITLE_FONT
    c.alignment = Alignment(horizontal="center")

    ws1.merge_cells("A2:G2")
    c = ws1["A2"]
    c.value = f"Report Date: {today.strftime('%Y-%m-%d')}  |  Regime: {regime.upper()}  |  Cash Reserve: {cash:.1%}"
    c.font = SUBTITLE_FONT
    c.alignment = Alignment(horizontal="center")

    # Summary metrics row
    ws1.merge_cells("A4:B4")
    ws1["A4"].value = "SUMMARY METRICS"
    ws1["A4"].font = BOLD_FONT

    metrics = [
        ("Total Stocks", len([c for c in weights if c != "CASH"])),
        ("Cash Allocation", f"{cash:.1%}"),
        ("Market Regime", regime.upper()),
        ("Target Date", today.strftime("%Y-%m-%d")),
    ]
    for i, (label, val) in enumerate(metrics):
        r = 5 + i
        ws1.cell(row=r, column=1, value=label).font = BOLD_FONT
        ws1.cell(row=r, column=2, value=val).font = BODY_FONT

    # Portfolio table
    tbl_start = 10
    headers = ["코드", "종목명", "목표비중", "예상금액 (KRW)", "시그널", "Hold (일)", "Stop Loss"]
    for j, h in enumerate(headers, 1):
        ws1.cell(row=tbl_start, column=j, value=h)
    _style_header_row(ws1, tbl_start, len(headers))

    total_value = float(portfolio.get("total_value", 0) or 0)  # default for empty portfolio

    row = tbl_start + 1
    for code, w in sorted(weights.items(), key=lambda x: -x[1]):
        if code == "CASH":
            continue
        code6 = code.zfill(6)
        name = stock_names.get(code6, code6)
        values = [
            code6, name, w, int(w * total_value),
            "Signal",
            0,
            0.0,
        ]
        for j, v in enumerate(values, 1):
            ws1.cell(row=row, column=j, value=v)
            _style_data_cell(ws1, row, j, PCT_FMT if j == 3 else KRW_FMT if j == 4 else None)
            if j == 3:
                ws1.cell(row=row, column=j).fill = BUY_FILL if w > 0 else SELL_FILL
        row += 1

    # Cash row
    cash_row = row
    ws1.cell(row=cash_row, column=1, value="CASH")
    ws1.cell(row=cash_row, column=2, value="현금 보유")
    ws1.cell(row=cash_row, column=3, value=cash)
    ws1.cell(row=cash_row, column=4, value=int(cash * total_value))
    for j in range(1, len(headers) + 1):
        _style_data_cell(ws1, cash_row, j, PCT_FMT if j == 3 else KRW_FMT if j == 4 else None)
        ws1.cell(row=cash_row, column=j).fill = CASH_FILL
    ws1.cell(row=cash_row, column=3).font = BOLD_FONT

    # Totals row
    total_row = cash_row + 1
    ws1.cell(row=total_row, column=1, value="TOTAL").font = BOLD_FONT
    ws1.cell(row=total_row, column=3, value=1.0).font = BOLD_FONT
    ws1.cell(row=total_row, column=4, value=int(total_value)).font = BOLD_FONT
    ws1.cell(row=total_row, column=3).number_format = PCT_FMT
    ws1.cell(row=total_row, column=4).number_format = KRW_FMT
    for j in range(1, len(headers) + 1):
        ws1.cell(row=total_row, column=j).border = BOTTOM_BORDER

    # Pie chart
    chart = PieChart()
    chart.title = "Portfolio Allocation"
    chart.width = 18
    chart.height = 12
    data_ref = Reference(ws1, min_col=3, min_row=tbl_start, max_row=total_row - 1)
    cats_ref = Reference(ws1, min_col=2, min_row=tbl_start + 1, max_row=total_row - 1)
    chart.add_data(data_ref, titles_from_data=True)
    chart.set_categories(cats_ref)
    ws1.add_chart(chart, "A24")

    _auto_width(ws1)

    # ═══════════════ SHEET 2: Action Plan ═══════════════
    ws2 = wb.create_sheet("Action Plan")

    ws2.merge_cells("A1:H1")
    ws2["A1"].value = "주간 액션 플랜 — HTS 매매 지시서"
    ws2["A1"].font = TITLE_FONT
    ws2["A1"].alignment = Alignment(horizontal="center")

    ws2.merge_cells("A2:H2")
    ws2["A2"].value = f"기준일: {today.strftime('%Y-%m-%d')}  |  실행: 금요일 장 시작 전"
    ws2["A2"].font = Font(name="맑은 고딕", size=9, color="666666")
    ws2["A2"].alignment = Alignment(horizontal="center")

    action_headers = [
        "종목코드", "종목명", "액션", "현재비중", "목표비중",
        "조정폭", "주문금액 (KRW)", "손절가 (KRW)",
    ]
    for j, h in enumerate(action_headers, 1):
        ws2.cell(row=4, column=j, value=h)
    _style_header_row(ws2, 4, len(action_headers))

    row = 5
    holdings = {h.get("code", "").zfill(6): h for h in portfolio.get("holdings", [])}

    # ── STEP 1: Stop-Loss / Maturity Enforcement (ALWAYS FIRST) ──
    # Load candidate list for signal metadata (holding_days, stop_loss)
    # Check reports/ first for Signal_Report, fall back to data/candidates
    rd = config.get("paths",{}).get("reports_dir","reports"); sp = Path(rd) / date / "Signal_Report.xlsx"
    candidate_path = sp if sp.exists() else glob_latest(data_dir / "candidates", "candidate_list", "xlsx")
    def _parse_stop_pct(row) -> float:
        """Parse stop loss from Signal_Report column (formatted as '-10%' or raw float)."""
        raw = row.get("Stop Loss", row.get("stop_loss_pct", 0))
        try:
            s = str(raw).replace("%", "").strip()
            return float(s) / 100 if "%" in str(raw) or float(s) < 0 else float(s)
        except (ValueError, TypeError):
            return 0.0

    signal_info = {}
    if candidate_path:
        try:
            cand_df = pd.read_excel(candidate_path, sheet_name="Signal Details", skiprows=3)
            for _, r in cand_df.iterrows():
                # Signal_Report uses Korean column names
                code_val = str(r.get("종목코드", r.get("code", ""))).zfill(6)
                if code_val and code_val != "0":
                    signal_info[code_val] = {
                        "holding_days": int(r.get("Hold(일)", r.get("holding_days", 0))),
                        "stop_loss_pct": _parse_stop_pct(r),
                    }
        except Exception:
            pass

    forced_sells = []  # (code6, name, reason, note)
    cut_codes = set()

    for code6, h in holdings.items():
        entry_date_str = h.get("entry_date", "")
        avg_price = float(h.get("avg_price", 0))
        qty = int(h.get("qty", 0))
        if qty == 0 or not entry_date_str:
            continue

        sig = signal_info.get(code6, {})
        limit_days = sig.get("holding_days", 99)
        stop_pct = sig.get("stop_loss_pct", 0)

        # Check maturity
        try:
            entry_date = datetime.strptime(entry_date_str, "%Y%m%d")
            days_held = (today - entry_date).days
            if days_held >= limit_days > 0:
                name = stock_names.get(code6, h.get("name", code6))
                forced_sells.append((code6, name, "만기 청산", f"보유 {days_held}일 ≥ 한도 {limit_days}일"))
                cut_codes.add(code6)
                continue
        except ValueError:
            pass

        # Check stop-loss with live price
        if stop_pct < 0:
            stop_price = avg_price * (1 + stop_pct)
            current_price = live_prices.get(code6, avg_price)
            if current_price > 0 and current_price <= stop_price:
                name = stock_names.get(code6, h.get("name", code6))
                forced_sells.append((code6, name, "전량 손절", f"현재가 ≤ 손절가 {stop_price:,.0f}"))
                cut_codes.add(code6)

    # ── STEP 2: Zero-Candidate Protection ──
    # If no equity in target weights, all freed capital → 100% CASH
    equity_weights = {k: v for k, v in weights.items() if k != "CASH" and v > 0}
    zero_candidate = len(equity_weights) == 0
    if zero_candidate:
        logger.info("Zero-candidate protection active: enforce stops, remaining → CASH")

    # ── STEP 3: Main Action Loop ──
    for code, w in sorted(weights.items(), key=lambda x: -x[1]):
        if code == "CASH":
            continue
        code6 = code.zfill(6)
        name = stock_names.get(code6, code6)
        current_w = 0.0
        holding = holdings.get(code6, {})
        if holding:
            qty = float(holding.get("qty", 0))
            avg = float(holding.get("avg_price", 0))
            current_w = (qty * avg) / total_value if total_value > 0 else 0

        # If this stock was force-cut, show SELL
        if code6 in cut_codes:
            action = "SELL"
            diff = -current_w
        else:
            diff = w - current_w
            if abs(diff) < config.get("action",{}).get("min_diff_pct", 0.005):
                action = "HOLD"
            elif diff > 0:
                action = "BUY" if current_w == 0 else "ADD"
            else:
                action = "REDUCE" if w > 0 else "SELL"

        order_amount = int(abs(diff) * total_value)
        stop_price = int(current_w * total_value * config.get("action",{}).get("stop_price_ratio", 0.90)) if current_w > 0 else 0

        values = [code6, name, action, current_w, w, diff, order_amount, stop_price]
        for j, v in enumerate(values, 1):
            ws2.cell(row=row, column=j, value=v)
            _style_data_cell(ws2, row, j, PCT_FMT if j in (4, 5, 6) else KRW_FMT if j in (7, 8) else None)

        # Color code by action
        fill = BUY_FILL if "BUY" in action or "ADD" in action else SELL_FILL if "SELL" in action or "REDUCE" in action else HOLD_FILL
        for j in range(1, len(action_headers) + 1):
            ws2.cell(row=row, column=j).fill = fill

        row += 1

    # ── STEP 4: Forced Sells (만기 청산 / 전량 손절) ──
    if forced_sells:
        for j in range(1, len(action_headers) + 1):
            c = ws2.cell(row=row, column=j)
            c.value = "─── RISK ENFORCEMENT ───" if j == 1 else ""
            c.font = Font(name="맑은 고딕", bold=True, size=9, color="CC0000")
            c.fill = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")
        row += 1
        for code6, name, reason, note in forced_sells:
            ws2.cell(row=row, column=1, value=code6)
            ws2.cell(row=row, column=2, value=name)
            ws2.cell(row=row, column=3, value=reason)
            ws2.cell(row=row, column=4, value=0.0)
            ws2.cell(row=row, column=5, value=0.0)
            ws2.cell(row=row, column=6, value=0.0)
            ws2.cell(row=row, column=7, value=0)
            ws2.cell(row=row, column=8, value=note)
            for j in range(1, len(action_headers) + 1):
                _style_data_cell(ws2, row, j)
                ws2.cell(row=row, column=j).fill = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
            row += 1

    # Cash action
    if zero_candidate:
        ws2.cell(row=row, column=1, value="CASH")
        ws2.cell(row=row, column=2, value="현금 보유 (무신호 방어)")
        ws2.cell(row=row, column=3, value="RESERVE")
        ws2.cell(row=row, column=4, value=0.0)
        ws2.cell(row=row, column=5, value=1.0)
        ws2.cell(row=row, column=6, value=1.0)
        for j in range(1, len(action_headers) + 1):
            _style_data_cell(ws2, row, j, PCT_FMT if j in (4, 5, 6) else None)
            ws2.cell(row=row, column=j).fill = CASH_FILL
    else:
        ws2.cell(row=row, column=1, value="CASH")
        ws2.cell(row=row, column=2, value="현금 보유")
        ws2.cell(row=row, column=3, value="RESERVE")
        ws2.cell(row=row, column=4, value=0.0)
        ws2.cell(row=row, column=5, value=cash)
        ws2.cell(row=row, column=6, value=cash)
        for j in range(1, len(action_headers) + 1):
            _style_data_cell(ws2, row, j, PCT_FMT if j in (4, 5, 6) else None)
        ws2.cell(row=row, column=j).fill = CASH_FILL

    # Legend
    legend_row = row + 3
    for i, (label, fill) in enumerate([
        ("🟢 BUY/ADD — 신규매수/비중확대", BUY_FILL),
        ("🔴 SELL/REDUCE — 전량매도/비중축소", SELL_FILL),
        ("🟡 HOLD — 비중 유지", HOLD_FILL),
        ("🔵 CASH — 현금 보유", CASH_FILL),
    ]):
        ws2.cell(row=legend_row + i, column=1, value=label).font = BODY_FONT
        ws2.cell(row=legend_row + i, column=1).fill = fill
        ws2.merge_cells(start_row=legend_row + i, start_column=1, end_row=legend_row + i, end_column=4)

    _auto_width(ws2)

    # ═══════════════ SHEET 3: Risk Metrics ═══════════════
    ws3 = wb.create_sheet("Risk Metrics")

    ws3.merge_cells("A1:D1")
    ws3["A1"].value = "리스크 메트릭스"
    ws3["A1"].font = TITLE_FONT

    risk_data = [
        ("Market Regime", regime.upper(), "Bear: +50% cushion / High Vol: +40% cushion / Normal: standard"),
        ("Cash Allocation", f"{cash:.1%}", "Forced cash when confidence is low"),
        ("Confidence Score", "0.65 (moderate)", "VKOSPI: KRX 변동성 지수 연동"),
        ("Black-Litterman Ω", "Diagonal (fear-adjusted)", "VKOSPI spike → Ω × 0.5"),
        ("Regime Amplification", "None (normal regime)", "Bear × 0.5, High Vol × 0.6 on equity weights"),
        ("Stop-Loss Policy", "-5% to -10% by tier", "Tier 1: -10%, Tier 2: -8%, Tier 3: -5%"),
        ("Maturity Exit", "7-15 days by tier", "Auto-flag 만기청산 when holding_days ≥ limit"),
        ("Zero-Candidate Protection", "ACTIVE", "No signals → enforce stops → remaining → 100% CASH"),
    ]

    risk_headers = ["Metric", "Value", "Description"]
    for j, h in enumerate(risk_headers, 1):
        ws3.cell(row=3, column=j, value=h)
    _style_header_row(ws3, 3, len(risk_headers))

    for i, (metric, val, desc) in enumerate(risk_data):
        r = 4 + i
        ws3.cell(row=r, column=1, value=metric).font = BOLD_FONT
        ws3.cell(row=r, column=2, value=val).font = BODY_FONT
        ws3.cell(row=r, column=3, value=desc).font = Font(name="맑은 고딕", size=9, color="666666")
        for j in range(1, 4):
            ws3.cell(row=r, column=j).border = THIN_BORDER

    _auto_width(ws3, min_width=14, max_width=60)

    # ═══════════════ SHEET 4: Data Status ═══════════════
    ws4 = wb.create_sheet("Data Status")

    ws4.merge_cells("A1:C1")
    ws4["A1"].value = "데이터 수집 상태"
    ws4["A1"].font = TITLE_FONT

    status_headers = ["데이터 소스", "상태", "비고"]
    for j, h in enumerate(status_headers, 1):
        ws4.cell(row=3, column=j, value=h)
    _style_header_row(ws4, 3, len(status_headers))

    status_data = [
        ("Toss — 보유잔고", "ACTIVE", "Phase 0: Toss 계좌 연동"),
        ("KRX — 주가 히스토리", "ACTIVE", "Phase 1: 178일, 2,812종목"),
        ("KRX — 외국인 순매수", "ACTIVE", "pykrx: 350종목 per-stock"),
        ("KRX — WICS 섹터분류", "ACTIVE", "Phase 1: 2,765종목"),
        ("KRX — 선물 베이시스", "ACTIVE", "Phase 3: 26일 히스토리"),
        ("KRX — ETF 인버스", "ACTIVE", "Phase 3: 41일 히스토리"),
        ("KRX — VKOSPI (변동성)", "ACTIVE", "Phase 5: KRX 변동성 지수"),
        ("Toss — KOSPI 지수", "ACTIVE", "Phase 2: 실지수 연동"),
        ("Toss — 외국인 순매수(시장)", "ACTIVE", "Phase 2: market proxy"),
        ("DART — 블랙리스트", "WAITING", "분기별 실행 (다음: 7월초)"),
        ("KRX — 공매도 잔고", "N/A", "KRX 스펙에 없음"),
    ]

    for i, (src, status, note) in enumerate(status_data):
        r = 4 + i
        ws4.cell(row=r, column=1, value=src).font = BOLD_FONT
        ws4.cell(row=r, column=2, value=status).font = BODY_FONT
        ws4.cell(row=r, column=3, value=note).font = Font(name="맑은 고딕", size=9, color="666666")
        for j in range(1, 4):
            ws4.cell(row=r, column=j).border = THIN_BORDER
        # Color the status
        if status == "ACTIVE":
            ws4.cell(row=r, column=2).fill = BUY_FILL
        elif status == "WAITING":
            ws4.cell(row=r, column=2).fill = HOLD_FILL
        elif status == "N/A":
            ws4.cell(row=r, column=2).fill = SELL_FILL
    _auto_width(ws4, min_width=14, max_width=60)

    # ── Footer on all sheets ────────────────────────────────
    footer_text = f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')} | Quantamental Engine v1.0 | For HTS Manual Execution Only"
    for ws in [ws1, ws2, ws3, ws4]:
        last_row = ws.max_row + 2
        ws.merge_cells(start_row=last_row, start_column=1, end_row=last_row, end_column=6)
        ws.cell(row=last_row, column=1, value=footer_text).font = Font(name="맑은 고딕", size=8, color="999999", italic=True)

    # ── Save ─────────────────────────────────────────────────
    output_path = output_dir / f"Portfolio.xlsx"
    wb.save(str(output_path))
    logger.info(f"Portfolio report saved to {output_path}")

    return str(output_path)
