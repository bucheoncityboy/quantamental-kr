# 퀀타멘탈 주간 운용 엔진

KOSPI 200 · KOSDAQ 150 유니버스를 대상으로 하는 주간 단위 퀀타멘탈 포트폴리오 시스템.

기계는 통계적으로 정제된 알파 신호를 생성하고, 인간은 차트와 시장 맥락을 바탕으로 최종 승인한다.

---

## 핵심 원리

### 1. 순수 알파 추출 (Sector/Market Neutralization)
개별 종목 수익률을 KOSPI 지수와 해당 섹터 ETF로 OLS 회귀하여 잔차만 추출한다.  
이 잔차를 `Pure_Price_Return`, 외인 수급 변화율을 `Pure_Foreign_Flow`로 정의하여 시장과 섹터 효과를 제거한 진짜 알파만을 측정한다.

### 2. 주도주 사전 필터링 (Momentum Gate)
Z-score 연산 이전에 최근 60일 상대강도 상위 20% 또는 52주 고점 근처 종목만 대상으로 삼는다.  
소외주와 가치 함정에서 발생하는 거짓 신호를 원천 차단한다.

### 3. 수급-가격 다이버전스
가격은 약세인데 외인이 강하게 매수하는 구간을 최우선 신호로 정의한다.  
Z-score 임계값과 함께 3단계(3x / 2x / 1x) 확신도 가중치를 부여한다.

### 4. 레짐 인지 블랙-리터만 최적화
시그널 강도를 뷰(View)로 변환하고, VKOSPI 수준과 변동성 레짐에 따라 신뢰 행렬(Ω)과 뷰 증폭 계수를 조정한다.  
Bear / High Vol 구간에서는 보수적으로, 정상 구간에서는 공격적으로 포트폴리오를 구성한다.

### 5. Human-in-the-Loop 승인 단계
기계가 생성한 후보군을 매니저가 엑셀에서 직접 O/X로 승인한다.  
차트 패턴, 매물대, 수급 왜곡 등 정량화하기 어려운 요소를 인간의 판단으로 필터링한다.

### 6. Zero Candidate 보호 로직
신규 매수 후보가 없더라도 기존 보유 종목의 손절선과 보유 기간 만료 조건은 독립적으로 실행된다.  
무의미한 홀딩을 방지하고 현금 비중을 자동으로 회수한다.

---

## 아키텍처

```
월 08:30          Phase 0  True-up
                   Toss 실제 잔고 → portfolio_state.json 강제 동기화

화~목 16:00       Phase 1  Ingestion
                   KRX 수급/선물/ETF/VKOSPI + Toss 가격/잔고 + DART 블랙리스트

목 18:00          Phase 2  Cleansing
                   60일 OLS 롤링 회귀 → Pure Return + Pure Foreign Flow

목 19:00          Phase 3  Signals
                   모멘텀 필터 → 20/60일 Z-score → 3-tier 룰 엔진
                   → Signal_Report.xlsx (운용사급 분석 리포트)

금 08:30          Phase 4  Approval
                   매니저 O/X 승인 → final_universe 확정

금 09:30          Phase 5  Optimization
                   Black-Litterman (확신도 + 레짐 증폭 + 현금 자동 배분)
                   → target_weights.json

금 10:00          Phase 6  Action Plan
                   Current vs Target Diff 계산
                   → Portfolio.xlsx (액션 + 손절가 포함)
```

각 단계는 독립적으로 실행 가능하며, 날짜 파라미터로 특정 시점 재현이 가능하다.

---

## 주간 운영 플로우

| 요일     | 주요 작업             | 내용                              |
|----------|-----------------------|-----------------------------------|
| 월       | True-up               | 실제 잔고 기준 상태 강제 동기화     |
| 화~목    | Ingestion + Signals   | 데이터 수집 → 중립화 → 신호 생성    |
| 금 오전  | Approval + Optimize   | 인간 승인 → BL 최적화 → 액션 플랜   |

### 실행 인터페이스

```bash
python main.py sync     # Phase 0
python main.py analyze  # Phase 1~3
python main.py report   # Phase 4~6 (승인 후)
python main.py dart     # DART 블랙리스트 즉시 갱신
```

---

## 출력물

- **Signal_Report.xlsx**  
  후보 종목, Z-score, 외인 플로우, 위험 스캔, 시그널 근거를 운용사급 포맷으로 정리.

- **Portfolio.xlsx**  
  현재 비중, 목표 비중, 액션(신규/유지/축소/청산), 주문 금액, 손절가.

- **target_weights.json**  
  Phase 5가 산출한 순수 타깃 비중 (재현 및 디버깅용).

---

## 기술 스택

- Python, pandas, statsmodels, scipy, PyPortfolioOpt
- OLS 기반 위험 모델 + Black-Litterman 최적화
- Excel 보고서 자동 생성 (openpyxl)
- API: Toss, KRX, DART

---

## 프로젝트 구조

```
src/
  phase0_trueup.py          # 잔고 동기화
  phase1_ingestion.py       # 데이터 수집
  phase2_cleansing.py       # OLS 중립화
  phase3_signals.py         # 시그널 생성 및 리포트
  phase4_approval.py        # 인간 승인
  phase5_optimization.py    # Black-Litterman
  phase6_actionplan.py      # 액션 플랜 생성
  api/                      # Toss / KRX / DART / 외인
  risk/                     # neutralizer, black_litterman
  signals/                  # momentum, zscore, rules
  utils/
```

이 시스템은 완전 자동매매가 아니라, 정량적 분석과 인간의 정성적 판단을 결합한 실전형 의사결정 도구로 설계되었다.