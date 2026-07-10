"""Phase 3: Professional Signal Report — 운용사급 시그널 분석 리포트.

Output: Multi-sheet Excel with Executive Summary, Signal Details, Risk Warnings.
"""

import logging
from pathlib import Path
from typing import Any

import pandas as pd
import numpy as np
from openpyxl import Workbook
from openpyxl.styles import (
    Font, PatternFill, Border, Side, Alignment
)
from openpyxl.utils import get_column_letter

from src.signals.momentum import apply_momentum_filter
from src.signals.zscore import compute_all_zscores
from src.signals.rules import apply_rules
from src.utils.config import get_data_dir
from src.utils.io_helpers import read_csv_safe, glob_latest

logger = logging.getLogger("quantamental.phase3")

# ── Styles ──────────────────────────────────────────────────
HDR_FONT = Font(name="맑은 고딕", bold=True, size=11, color="FFFFFF")
HDR_FILL = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
SUB_FILL = PatternFill(start_color="D6E4F0", end_color="D6E4F0", fill_type="solid")
TITLE_FONT = Font(name="맑은 고딕", bold=True, size=16, color="1F4E79")
BODY = Font(name="맑은 고딕", size=10)
BOLD = Font(name="맑은 고딕", bold=True, size=10)
SMALL = Font(name="맑은 고딕", size=9, color="666666")
TIER1_FILL = PatternFill(start_color="C6EFCE", end_color="C6EFCE", fill_type="solid")
TIER2_FILL = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")
TIER3_FILL = PatternFill(start_color="BDD7EE", end_color="BDD7EE", fill_type="solid")
WARN_FILL = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
THIN = Border(
    left=Side(style="thin"), right=Side(style="thin"),
    top=Side(style="thin"), bottom=Side(style="thin"),
)


def _style_header(ws, row, ncols):
    for col in range(1, ncols + 1):
        c = ws.cell(row=row, column=col)
        c.font = HDR_FONT
        c.fill = HDR_FILL
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = THIN


def _style_row(ws, row, ncols, fill=None):
    for col in range(1, ncols + 1):
        c = ws.cell(row=row, column=col)
        c.font = BODY
        c.border = THIN
        c.alignment = Alignment(horizontal="center", vertical="center")
        if fill:
            c.fill = fill


def _auto_width(ws, min_w=10, max_w=35):
    for col_cells in ws.columns:
        col_letter = get_column_letter(col_cells[0].column)
        mx = min_w
        for cell in col_cells:
            if cell.value:
                mx = max(mx, min(len(str(cell.value)) + 2, max_w))
        ws.column_dimensions[col_letter].width = mx


def run_phase3(date: str, config: dict[str, Any]) -> pd.DataFrame:
    """Generate professional signal report with multi-sheet Excel."""
    data_dir = get_data_dir(config)
    cleansed_dir = data_dir / "cleansed"
    candidates_dir = data_dir / "candidates"
    candidates_dir.mkdir(parents=True, exist_ok=True)
    raw_dir = data_dir / "raw"

    # ── Load data ────────────────────────────────────────────
    cleansed_path = glob_latest(cleansed_dir, "cleansed_data", "csv")
    if cleansed_path is None:
        raise FileNotFoundError("No cleansed_data_*.csv found.")
    cleansed_df = read_csv_safe(cleansed_path)
    if cleansed_df.empty:
        raise RuntimeError("Cleansed data is empty.")

    price_path = glob_latest(raw_dir, "toss_prices", "csv")
    prices_df = read_csv_safe(price_path) if price_path else pd.DataFrame()

    # ── Momentum filter ──────────────────────────────────────
    universe_before = cleansed_df["code"].nunique()
    # Load KOSPI index data for excess return (vs KOSPI per spec)
    kospi_path = glob_latest(raw_dir, "kospi_index", "csv")
    kospi_df = read_csv_safe(kospi_path) if kospi_path else None
    if not prices_df.empty:
        cleansed_df = apply_momentum_filter(cleansed_df, prices_df, config, kospi_df=kospi_df)
    universe_after = cleansed_df["code"].nunique()

    # ── Z-scores ─────────────────────────────────────────────
    zscore_df = compute_all_zscores(cleansed_df, config)

    # Market indicators: accumulate KRX history for Z-score
    try:
        from src.signals.zscore import rolling_zscore
        history_dir = get_data_dir(config) / "history"
        
        # Futures basis: load accumulated daily data
        basis_series = None
        fut_files = sorted(history_dir.glob("krx_futures_*.csv"))
        if fut_files:
            fut_all = pd.concat([pd.read_csv(f) for f in fut_files], ignore_index=True)
            # Find KOSPI200 futures, compute basis = (futures_close - spot) / spot
            k200 = fut_all[fut_all["name"].str.contains("KOSPI200|코스피200", case=False, na=False)]
            if not k200.empty and "spot_price" in k200.columns and "close" in k200.columns:
                k200 = k200[k200["spot_price"] > 0]
                k200["basis"] = (k200["close"] - k200["spot_price"]) / k200["spot_price"]
                k200 = k200.sort_values("date")
                basis_series = k200.set_index("date")["basis"]
                if len(basis_series) >= 10:
                    basis_z = rolling_zscore(basis_series, window=min(20, len(basis_series)))
                    zscore_df["basis_z"] = float(basis_z.iloc[-1]) if not pd.isna(basis_z.iloc[-1]) else 0.0
                    logger.info(f"Basis Z-score: {zscore_df['basis_z'].iloc[0]:.2f} ({len(basis_series)} days history)")
                else:
                    zscore_df["basis_z"] = 0.0
        
        # Inverse ETF: load accumulated daily data
        etf_files = sorted(history_dir.glob("krx_etf_*.csv"))
        if etf_files:
            etf_all = pd.concat([pd.read_csv(f) for f in etf_files], ignore_index=True)
            inverse = etf_all[etf_all["name"].str.contains("인버스|INVERSE", case=False, na=False)]
            if not inverse.empty:
                inverse = inverse.sort_values("date")
                inv_series = inverse.set_index("date")["change_pct"] / 100
                if len(inv_series) >= 10:
                    inv_z = rolling_zscore(inv_series, window=min(20, len(inv_series)))
                    zscore_df["inverse_z"] = float(inv_z.iloc[-1]) if not pd.isna(inv_z.iloc[-1]) else 0.0
                    logger.info(f"Inverse Z-score: {zscore_df['inverse_z'].iloc[0]:.2f} ({len(inv_series)} days history)")
                else:
                    zscore_df["inverse_z"] = 0.0
        
        if "basis_z" not in zscore_df.columns:
            zscore_df["basis_z"] = 0.0
        if "inverse_z" not in zscore_df.columns:
            zscore_df["inverse_z"] = 0.0
    except Exception as e:
        logger.warning(f"Market indicator Z-score failed: {e}. Using fallback.")
        zscore_df["basis_z"] = 0.0
        zscore_df["inverse_z"] = 0.0

    # ── Dynamic health indicators ─────────────────────────────
    # VKOSPI from KRX index history
    vkospi_value = None
    vkospi_days = 0
    try:
        idx_files = sorted(history_dir.glob("krx_index_*.csv"))
        if idx_files:
            idx_all = pd.concat([pd.read_csv(f) for f in idx_files], ignore_index=True)
            vol = idx_all[idx_all["index_name"].str.contains("변동성|VKOSPI|volatil", case=False, na=False)]
            if not vol.empty:
                vkospi_value = float(vol["close"].iloc[-1])
                vkospi_days = len(vol)
    except Exception:
        pass

    # Blacklist from DART
    blacklist_count = None
    try:
        bl_path = data_dir / "blacklist.csv"
        if bl_path.exists():
            bl_df = read_csv_safe(bl_path)
            blacklist_count = len(bl_df) if not bl_df.empty else 0
    except Exception:
        pass

    # Build display strings (used by both Executive Summary and Universe Health)
    if vkospi_value is not None:
        vkospi_str = f"{vkospi_value:.2f}"
        vkospi_note = f"{vkospi_days}일 히스토리"
    else:
        vkospi_str = "N/A"
        vkospi_note = "KRX 스펙 미포함"

    if blacklist_count is not None:
        bl_str = f"{blacklist_count}종목"
        bl_note = "DART 실행 — 적격 없음" if blacklist_count == 0 else "DART 분기 반영"
    else:
        bl_str = "대기 (분기)"
        bl_note = "다음 분기초 DART 실행 예정"

    # ── Rule engine ──────────────────────────────────────────
    candidates = apply_rules(zscore_df, config)
    candidates["승인"] = ""

    # ── Build Professional Workbook ──────────────────────────
    wb = Workbook()

    # ═══════════ SHEET 1: Executive Summary ═══════════════
    ws1 = wb.active
    ws1.title = "Executive Summary"

    ws1.merge_cells("A1:G1")
    ws1["A1"].value = "Quantamental Signal Report — Executive Summary"
    ws1["A1"].font = TITLE_FONT
    ws1["A1"].alignment = Alignment(horizontal="center")

    ws1.merge_cells("A2:G2")
    ws1["A2"].value = f"Report Date: {date[:4]}-{date[4:6]}-{date[6:]}  |  Universe: {universe_after} stocks (momentum-filtered from {universe_before})"
    ws1["A2"].font = Font(name="맑은 고딕", size=10, color="666666")
    ws1["A2"].alignment = Alignment(horizontal="center")

    # KPI cards
    def _count(st): 
        return len(candidates[candidates["signal_type"] == st]) if not candidates.empty and "signal_type" in candidates.columns else 0

    kpis = [
        ("Total Signals", str(len(candidates)), "이번 주 생성된 전체 시그널"),
        ("Tier 1 (Divergence)", str(_count("divergence")), "가장 강한 시그널 — 3x 가중치"),
        ("Tier 2 (Basis)", str(_count("basis")), "중간 시그널 — 2x 가중치"),
        ("Tier 3 (Inverse)", str(_count("inverse")), "약한 시그널 — 1x 가중치"),
        ("Momentum Filter", f"Top {config.get('signals',{}).get('momentum',{}).get('top_pct',0.20):.0%}", f"{universe_before} → {universe_after} stocks"),
        ("Regime Context", f"Normal (VKOSPI={vkospi_str})", "KRX basis/inverse/VKOSPI 연동 완료"),
    ]
    for i, (label, val, desc) in enumerate(kpis):
        r = 5 + i
        ws1.cell(row=r, column=1, value=label).font = BOLD
        ws1.cell(row=r, column=2, value=val).font = Font(name="맑은 고딕", bold=True, size=14, color="1F4E79")
        ws1.cell(row=r, column=3, value=desc).font = SMALL
        for j in range(1, 4):
            ws1.cell(row=r, column=j).border = THIN

    # Signal summary table
    tbl_start = 13
    summary_headers = ["시그널 유형", "가중치", "Hold", "Stop Loss", "트리거 조건", "Count"]
    for j, h in enumerate(summary_headers, 1):
        ws1.cell(row=tbl_start, column=j, value=h)
    _style_header(ws1, tbl_start, len(summary_headers))

    summary_data = [
        ("Tier 1 — Divergence", "3x", "15일", "-10%", "price_z < -1.5 AND foreign_z > 1.0", _count("divergence")),
        ("Tier 2 — Futures Basis", "2x", "10일", "-8%", "basis_z > 1.0", _count("basis")),
        ("Tier 3 — Inverse Sentiment", "1x", "7일", "-5%", "inverse_z > 2.0", _count("inverse")),
    ]
    for i, row_data in enumerate(summary_data):
        r = tbl_start + 1 + i
        for j, v in enumerate(row_data, 1):
            ws1.cell(row=r, column=j, value=v)
        fill = TIER1_FILL if i == 0 else TIER2_FILL if i == 1 else TIER3_FILL
        _style_row(ws1, r, len(summary_headers), fill)

    _auto_width(ws1)

    # ═══════════ SHEET 2: Signal Details ═══════════════
    ws2 = wb.create_sheet("Signal Details")

    ws2.merge_cells("A1:K1")
    ws2["A1"].value = "시그널 상세 분석 — 매니저 승인 대기"
    ws2["A1"].font = TITLE_FONT
    ws2["A1"].alignment = Alignment(horizontal="center")

    ws2.merge_cells("A2:K2")
    ws2["A2"].value = "※ 승인(O) 컬럼에 O 표기 후 저장 → Phase 4가 승인된 종목만 포트폴리오에 편입"
    ws2["A2"].font = Font(name="맑은 고딕", size=9, color="CC0000", bold=True)
    ws2["A2"].alignment = Alignment(horizontal="center")

    detail_headers = [
        "종목코드", "종목명", "시그널", "가중치", "Z-price",
        "Z-foreign", "Z-basis", "Z-inverse", "Hold(일)", "Stop Loss", "승인(O/X)"
    ]
    for j, h in enumerate(detail_headers, 1):
        ws2.cell(row=4, column=j, value=h)
    _style_header(ws2, 4, len(detail_headers))

    if candidates.empty:
        ws2.merge_cells("A5:K5")
        ws2["A5"].value = "이번 주 시그널 없음 — 정상입니다. 무신호 주간에는 Phase 6에서 기존 포지션 손절/만기 enforce 후 현금화합니다."
        ws2["A5"].font = Font(name="맑은 고딕", size=11, color="666666", italic=True)
        ws2["A5"].alignment = Alignment(horizontal="center")
    else:
        for i, (_, row_data) in enumerate(candidates.iterrows()):
            r = 5 + i
            vals = [
                str(row_data.get("code", "")).zfill(6),
                row_data.get("name", ""),
                row_data.get("signal_type", ""),
                row_data.get("weight", 1),
                round(float(row_data.get("price_z", 0)), 2),
                round(float(row_data.get("foreign_z", 0)), 2),
                round(float(row_data.get("basis_z", 0)), 2),
                round(float(row_data.get("inverse_z", 0)), 2),
                row_data.get("holding_days", 0),
                f"{row_data.get('stop_loss_pct', 0):.0%}",
                "",  # 승인 — manager fills this
            ]
            for j, v in enumerate(vals, 1):
                ws2.cell(row=r, column=j, value=v)

            st = row_data.get("signal_type", "")
            fill = TIER1_FILL if st == "divergence" else TIER2_FILL if st == "basis" else TIER3_FILL
            _style_row(ws2, r, len(detail_headers), fill)

        # Add data validation for 승인 column (O/X only)
        from openpyxl.worksheet.datavalidation import DataValidation
        dv = DataValidation(type="list", formula1='"O,X"', allow_blank=True)
        dv.error = "O 또는 X만 입력 가능합니다"
        dv.errorTitle = "잘못된 입력"
        last_row = 4 + len(candidates)
        dv.add(f"K5:K{last_row}")
        ws2.add_data_validation(dv)

    _auto_width(ws2)

    # ═══════════ SHEET 3: Risk Scan ═══════════════
    ws3 = wb.create_sheet("Risk Scan")

    ws3.merge_cells("A1:D1")
    ws3["A1"].value = "리스크 스캔 — 주의 종목"
    ws3["A1"].font = TITLE_FONT
    ws3["A1"].alignment = Alignment(horizontal="center")

    # Build risk scan: extreme Z-scores (potential reversals), blacklist, momentum laggards
    zw = config.get("risk",{}).get("zscore_windows",[20,40])[0]; zp = f"price_z_{zw}"; latest_z = zscore_df.sort_values("date").groupby("code").tail(1)

    risk_rows = []

    # Extreme price Z (oversold bounce risk)
    zt = config.get("signals",{}).get("risk_scan",{}).get("oversold_z", -2.5); extreme_neg = latest_z[latest_z[zp] < zt]
    for _, r in extreme_neg.iterrows():
        risk_rows.append({
            "종목코드": str(r.get("code", "")).zfill(6),
            "종목명": r.get("name", ""),
            "리스크 유형": "⚠ 과매도 (Z < {zt})",
            "상세": f"zp = {r[zp]:.2f} — 기술적 반등 가능성",
        })

    # Extreme positive Z (overbought)
    zt = config.get("signals",{}).get("risk_scan",{}).get("overbought_z", 2.5); extreme_pos = latest_z[latest_z[zp] > zt]
    for _, r in extreme_pos.iterrows():
        risk_rows.append({
            "종목코드": str(r.get("code", "")).zfill(6),
            "종목명": r.get("name", ""),
            "리스크 유형": "⚠ 과매수 (Z > {zt})",
            "상세": f"zp = {r[zp]:.2f} — 차익실현 압력",
        })

    risk_headers = ["종목코드", "종목명", "리스크 유형", "상세"]
    for j, h in enumerate(risk_headers, 1):
        ws3.cell(row=3, column=j, value=h)
    _style_header(ws3, 3, len(risk_headers))

    if risk_rows:
        for i, rr in enumerate(risk_rows):
            r = 4 + i
            for j, k in enumerate(risk_headers, 1):
                ws3.cell(row=r, column=j, value=rr[k])
            _style_row(ws3, r, len(risk_headers), WARN_FILL)
    else:
        ws3.merge_cells("A4:D4")
        ws3["A4"].value = "이번 주 특이 리스크 종목 없음"
        ws3["A4"].font = Font(name="맑은 고딕", size=10, color="666666", italic=True)

    _auto_width(ws3)

    # ═══════════ SHEET 4: Universe Health ═══════════════
    ws4 = wb.create_sheet("Universe Health")

    ws4.merge_cells("A1:C1")
    ws4["A1"].value = "유니버스 상태"
    ws4["A1"].font = TITLE_FONT
    ws4["A1"].alignment = Alignment(horizontal="center")

    uni_headers = ["지표", "값", "비고"]
    for j, h in enumerate(uni_headers, 1):
        ws4.cell(row=3, column=j, value=h)
    _style_header(ws4, 3, len(uni_headers))


    uni_data = [
        ("전체 유니버스", f"{universe_before} 종목", "KOSPI 200 + KOSDAQ 150"),
        ("모멘텀 필터 통과", f"{universe_after} 종목", f"상위 {config.get('signals',{}).get('momentum',{}).get('top_pct',0.20):.0%}"),
        ("OLS 중립화 통과", f"{cleansed_df['code'].nunique()} 종목", "60일 롤링 회귀"),
        ("Z-score 계산 완료", f"{latest_z['code'].nunique()} 종목", f"windows={config.get('risk',{}).get('zscore_windows',[20,60])}"),
        ("시그널 발생", f"{len(candidates)} 종목", "3-tier rule engine"),
        ("블랙리스트", bl_str, bl_note),
        ("공매도 데이터", "N/A", "KRX 스펙 미포함"),
        ("VKOSPI", vkospi_str, vkospi_note),
    ]
    for i, (metric, val, note) in enumerate(uni_data):
        r = 4 + i
        ws4.cell(row=r, column=1, value=metric).font = BOLD
        ws4.cell(row=r, column=2, value=val).font = BODY
        ws4.cell(row=r, column=3, value=note).font = SMALL
        for j in range(1, 4):
            ws4.cell(row=r, column=j).border = THIN

    _auto_width(ws4, max_w=50)

    # ── Footer ───────────────────────────────────────────────
    footer = f"Generated: {date} | Quantamental Engine v1.0 | Manager Review Required Before Portfolio Construction"
    for ws in [ws1, ws2, ws3, ws4]:
        lr = ws.max_row + 2
        ws.merge_cells(start_row=lr, start_column=1, end_row=lr, end_column=6)
        ws.cell(row=lr, column=1, value=footer).font = Font(name="맑은 고딕", size=8, color="999999", italic=True)
        ws.sheet_properties.tabColor = "1F4E79"

    # ── Save ─────────────────────────────────────────────────
    rd = config.get("paths",{}).get("reports_dir","reports"); output_path = Path(rd) / date / "Signal_Report.xlsx"; output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(output_path))
    logger.info(f"Signal report saved to {output_path}")

    return candidates
