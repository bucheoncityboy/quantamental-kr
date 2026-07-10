# 퀀타멘탈 주간 운용 엔진 (Quantamental Weekly Engine)

> **기계는 통계적 알파를 제안하고, 인간은 차트와 직관으로 승인한다.**

KOSPI 200 + KOSDAQ 150 유니버스를 대상으로 하는 **주간 단위 실전 퀀트 운용 시스템**입니다.  
매주 금요일 HTS에서 수동 집행하는 구조이며, "인간 + 기계"의 하이브리드 의사결정을 전제로 설계되었습니다.

---

## 핵심 철학 (Principles)

### 1. 순수 알파 = 섹터/마켓 중립화 (OLS Residual)
- 개별 종목 수익률을 `KOSPI 지수 + 해당 섹터 ETF`로 OLS 회귀
- 잔차(ε)만을 `Pure_Price_Return`으로 사용
- 외인 수급 변화율도 기간 차분으로 `Pure_Foreign_Flow`화
- → 시장 베타와 섹터 베타를 제거한 **진짜 알파**만 사냥

### 2. 주도주 필터 먼저 (Momentum Gate)
- Z-score 계산 **이전에** 최근 60일 상대강도 상위 20% 또는 52주 신고가 대비 -20% 이내 종목만 통과
- 소외주·가치트랩을 원천 배제
- "움직이는 종목에서만 다이버전스가 의미 있다"

### 3. 수급 다이버전스 (Foreign Flow Divergence)
- 가격은 약세(Z < -1.5)인데 외인은 강하게 사는(Z > 1.0) 종목을 최우선
- 3-tier 가중치(3x / 2x / 1x)로 확신도 차등 부여

### 4. 블랙-리터만 + 레짐 증폭
- 시그널 강도를 뷰(View)로 변환
- VKOSPI 공포 구간에서는 전체 신뢰도(Ω) 하향
- Bear 장세 / High Vol 장세에서 별도 스케일 적용

### 5. Human-in-the-Loop (필수)
- Phase 4에서 매니저가 엑셀에 **O/X** 직접 표기
- 기계가 절대 알 수 없는 차트 패턴(역배열, 매물대, 수급 왜곡)을 인간이 필터링
- 승인된 종목만 Phase 5~6으로 진행

### 6. Zero Candidate 보호 (Edge Case)
- 신규 매수 후보가 0개여도 기존 보유 종목의 **손절/만기 청산**은 독립 실행
- 무지성 홀딩 방지. 청산된 비중은 전부 현금(Cash)으로 귀속

---

## 아키텍처 (6-Phase Pipeline)

```
월요일 08:30
┌─────────────────────────────────────────────┐
│ Phase 0: True-up                            │
│ Toss 실제 잔고 → portfolio_state.json 강제 동기화 │
└─────────────────────────────────────────────┘
                    │
화~목 16:00         ▼
┌─────────────────────────────────────────────┐
│ Phase 1: Ingestion                          │
│ KRX(수급/선물/ETF/VKOSPI) + Toss(가격/잔고) + DART(블랙리스트) │
└─────────────────────────────────────────────┘
                    │
목 18:00            ▼
┌─────────────────────────────────────────────┐
│ Phase 2: Cleansing (Risk Model)             │
│ OLS 60일 롤링 회귀 → Pure Return + Pure Foreign Flow │
└─────────────────────────────────────────────┘
                    │
목 19:00            ▼
┌─────────────────────────────────────────────┐
│ Phase 3: Signals                            │
│ 모멘텀 필터 → Z-score(20/60) → 3-tier 룰 엔진 │
│ → Signal_Report.xlsx (운용사급 분석 리포트)     │
└─────────────────────────────────────────────┘
                    │
금요일 08:30        ▼
┌─────────────────────────────────────────────┐
│ Phase 4: Approval (Human)                   │
│ 매니저가 엑셀 O/X 표기 → final_universe 확정   │
└─────────────────────────────────────────────┘
                    │
금 09:30            ▼
┌─────────────────────────────────────────────┐
│ Phase 5: Optimization (Black-Litterman)     │
│ 확신도(Ω) + 레짐 증폭 + 현금 자동 배분        │
│ → target_weights.json                       │
└─────────────────────────────────────────────┘
                    │
금 10:00            ▼
┌─────────────────────────────────────────────┐
│ Phase 6: Action Plan                        │
│ Current vs Target Diff 계산                 │
│ → Portfolio.xlsx (액션 플랜 + 손절가 포함)      │
└─────────────────────────────────────────────┘
                    │
                    ▼
              [매니저 HTS 수동 집행]
```

---

## 주간 운영 플로우

| 요일 | 시간     | 명령어              | 수행 내용                     |
|------|----------|---------------------|-------------------------------|
| 월   | 08:30    | `sync`              | True-up (실제 잔고 강제 동기화) |
| 화~목| 16:00    | `analyze`           | Phase 1~3 (데이터 수집 + 신호 생성) |
| 금   | 08:30    | (수동)              | 매니저 엑셀 승인 (O/X)        |
| 금   | 09:30~   | `report`            | Phase 4~6 (최적화 + 액션 플랜) |

### CLI

```bash
python main.py sync    [--date YYYYMMDD]
python main.py analyze [--date YYYYMMDD]
python main.py report  [--date YYYYMMDD]
python main.py dart    # DART 블랙리스트 즉시 갱신
```

---

## 데이터 소스

| 소스 | 주요 데이터                     | 빈도   |
|------|--------------------------------|--------|
| Toss | 수정주가, 계좌 잔고              | 매일   |
| KRX  | 외인/기관 수급, 선물베이시스, 인버스ETF, VKOSPI, 공매도 | 매일 |
| DART | 3년 연속 적자, 자본잠식 기업     | 분기   |

---

## 출력물

- `reports/YYYYMMDD/Signal_Report.xlsx`
  - 시그널 후보 상세 + Z-score + 외인 플로우 + 위험 스캔
- `reports/YYYYMMDD/Portfolio.xlsx`
  - 목표 비중, 현재 비중, 액션(매수/매도/유지/청산), 손절가
- `reports/YYYYMMDD/target_weights.json`
  - Phase 5가 생성한 순수 타깃 비중 (디버깅/재현용)

---

## 설치 및 실행

```bash
git clone https://github.com/bucheoncityboy/quantamental-kr.git
cd quantamental-kr

python -m venv .venv
.venv\Scripts\activate   # Windows
pip install -r requirements.txt

# .env.example을 .env로 복사 후 실제 키 입력
cp .env.example .env
```

### 필요한 API 키
- TOSS (시세 + 잔고)
- KRX (데이터 포털)
- DART (OpenDART)

---

## 주의사항

1. **이 시스템은 자동매매가 아닙니다.**  
   최종 매매는 항상 매니저가 HTS에서 수동으로 집행합니다.

2. **데이터는 절대 커밋하지 마세요.**  
   `.gitignore`가 `data/raw/`, `data/cleansed/`, `logs/`, `reports/` 등을 보호합니다.

3. **True-up은 월요일 아침에 반드시 실행**해야 합니다.  
   금요일 인간의 매매 결과를 기계가 정확히 인지해야 다음 주 계산이 맞습니다.

4. **Phase 4 승인은 필수**입니다.  
   기계만 믿고 돌리면 안 됩니다.

---

## 프로젝트 구조 (요약)

```
src/
├── phase0_trueup.py      # 잔고 강제 동기화
├── phase1_ingestion.py   # API 수집
├── phase2_cleansing.py   # OLS 중립화
├── phase3_signals.py     # 시그널 생성 + 리포트
├── phase4_approval.py    # 인간 승인
├── phase5_optimization.py# Black-Litterman
├── phase6_actionplan.py  # 액션 플랜 엑셀
├── api/                  # Toss / KRX / DART / Foreign
├── risk/                 # neutralizer, black_litterman
├── signals/              # momentum, zscore, rules
└── utils/
```

---

**License**: Private (현재 내부 운용 목적)  
**Contact**: 시스템 담당자

이 엔진은 "완전 자동화"가 아니라 **"더 나은 의사결정을 위한 도구"**입니다.
