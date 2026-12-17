"""
전체 파이프라인(ECOS/KRX/KOFIA 수집 -> 대시보드 빌드)을 순서대로 실행한다.
스케줄러(Windows 작업 스케줄러 / macOS launchd)가 매일 이 스크립트를 호출한다.

- 성공/실패와 관계없이 logs/YYYY-MM-DD.log 에 전체 출력을 남긴다.
- 하나라도 실패하면 logs/error.log 에 이어서(append) 에러를 기록하고,
  나머지 단계는 계속 진행한다 (한 소스가 막혀도 나머지는 갱신되도록).
- git commit + push는 세 번 한다: (1) 유동성 대시보드/트로이 MP/크랙스프레드처럼 빠른 핵심
  단계들이 끝난 직후 한 번, (2) DART 스크리닝처럼 종목이 577개라 API 레이트리밋에 걸려 몇 시간씩
  걸리기도 하는 느린 단계들까지 다 끝난 뒤 한 번 더, (3) KRX 재시도(CATCHUP_STEPS) 이후 마지막
  한 번. 원래는 맨 끝에 한 번만 커밋했는데, Windows 작업 스케줄러의 실행시간 제한(1시간)에
  걸려 DART 단계가 안 끝나면 프로세스가 강제 종료(SCHED_S_TASK_TERMINATED)되면서 유동성
  대시보드 배포까지 며칠씩 안 되는 문제가 있었다(2026-08-13, 사용자가 "금투협 데이터가
  8/10에서 멈춰있다"고 알려줘서 발견). 중간 체크포인트를 추가하면 뒤쪽이 잘려도 앞쪽 핵심
  배포는 이미 끝난 상태라 이 문제가 사라진다.

- CATCHUP_STEPS(2026-08-19 추가): ADR/볼린저밴드/PER트래커는 KRX Open API(stk_bydd_trd/
  ksq_bydd_trd)의 당일 데이터에 의존하는데, KRX가 가끔 아침 7시반(CORE_STEPS 시점)까지도
  발표를 안 한다(사용자 PC가 07:20~18:30에만 켜져 있어서 저녁 늦은 재시도는 불가능). 마침
  DART 스크리닝(SLOW_STEPS)이 끝나는 늦은 오전엔 KRX가 발표를 끝낸 경우가 많아서, 이 시점에
  ADR/볼린저밴드도 한 번 더 재시도한다(PER트래커는 이미 SLOW_STEPS에 있었고 이 재시도 덕분에
  같은 날 우연히 살아난 적이 있어서 - 그게 "중복"이 아니라 의도된 안전장치였다는 걸 알게 됨).
  fetch_adr.py/fetch_bollinger_prices.py 둘 다 이미 받은 날짜는 건너뛰는 멱등적 로직이라
  하루 두 번 돌아도 안전하다.
"""
import subprocess
import sys
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = BASE_DIR / "scripts"
LOGS_DIR = BASE_DIR / "logs"
PYTHON = sys.executable

# 빠른 핵심 단계 - 유동성 대시보드/트로이 MP/크랙스프레드처럼 몇 분이면 끝나는 것들.
# 여기까지 끝나면 바로 한 번 커밋+푸시해서, 뒤쪽 느린 단계가 시간제한에 걸려도 이미 배포돼 있다.
CORE_STEPS = [
    ("fetch_ecos.py", "ECOS 수집"),
    ("fetch_krx.py", "KRX/네이버 수집"),
    ("fetch_kofia.py", "KOFIA 수집(수동 파일 병합)"),
    ("fetch_fred.py", "FRED(미국 M2/실질금리/기준금리/PCE/실업률) 수집"),
    ("fetch_bitcoin.py", "CoinGecko(비트코인 시가총액) 수집"),
    ("fetch_markets.py", "네이버 금융(원/달러 환율, 금, 은, 엔/달러) 수집"),
    ("fetch_adr.py", "코스피/코스닥 등락비율(ADR) 계산용 상승/하락 종목수 수집(KRX Open API)"),
    ("fetch_bollinger_prices.py", "볼린저밴드 돌파종목수용 전종목 종가 수집(KRX Open API, 최초 1회만 오래 걸림)"),
    ("fetch_ohlc_prices.py", "전종목 일별 봉(시가·고가·저가) 수집(KRX Open API, 종목 볼린저 페이지 봉 차트·추세선용, 2026-12-04 추가)"),
    ("build_bollinger_breakout.py", "볼린저밴드 상단 돌파 종목수 트래커 페이지 빌드"),
    ("build_bollinger_stocks.py", "종목 볼린저 밴드 페이지 빌드(전종목 20일·2σ 상태표 + 종목별 차트 json, 2026-12-04 추가)"),
    ("build_sector_bb_trend.py", "섹터별 볼린저 밴드 추세 페이지 빌드(종목 밴드 방향을 섹터별로 모아 상승 추세·반등·완만·꺾임·하락 추세, 2026-12-15 추가)"),
    ("fetch_gdx.py", "금광기업 ETF(GDX) 수집(Yahoo Finance, 유동성 선행성 검증됨)"),
    ("fetch_crack_spread.py", "정유화학 정제마진(3:2:1 크랙 스프레드) 수집(EIA API)"),
    ("build_crack_spread_page.py", "정유화학 정제마진 트래커 페이지 + 엑셀 다운로드 빌드"),
    ("build_taylor_rule.py", "테일러 준칙 적정금리 트래커 빌드(FRED 근원PCE/실업률/기준금리/10년물 기반)"),
    ("fetch_inflation_nowcast.py", "클리블랜드 연은 인플레이션 나우캐스트(CPI/PCE 등) 스크래핑"),
    ("build_inflation_nowcast.py", "인플레이션 나우캐스트 트래커 페이지 빌드"),
    # fetch_investor_flow.py는 여기(07:30, 장 시작 전) 안 돌린다 - 2026-09-22부터 쓰는 신버전
    # 네이버 API가 "오늘" 실시간 스냅샷만 줘서 장 시작 전엔 무조건 0이 찍힌다. 장마감 이후인
    # run_troy_mp_pipeline.py(20:05)에서만 돌려서 그날 확정치를 받는다.
    ("fetch_news_sentiment.py", "한국은행 신뉴스심리지수(ECOS 523Y001, 일별, 2026-09-01 산출체계 개편) 수집"),
    ("optimize_percentile_window.py", "통합차트 백분위 지표 최적 기간 재탐색(데이터 누적에 따라 자동 조정)"),
    ("build_dashboard.py", "유동성 대시보드 빌드"),
    ("fetch_naver_sector.py", "네이버 업종분류 수집(OP밴드/이익추정치 상향 트래커 섹터 필터용, 종목코드 기준 전종목)"),
    ("build_relative_strength.py", "종목 상대강도 순위 페이지 빌드(1주~6달 코스피 대비 초과수익률 기간별 순위, 섹터는 내 섹터 정리 우선+네이버 보충, 2026-10-06 추가)"),
    ("build_beat_days.py", "시장 대비 강한 종목 페이지 빌드(최근 5·7·10거래일 중 코스피를 이긴 날 수, 2026-11-26 추가)"),
    ("build_op_band_v2.py", "OP밴드 트래커 빌드(12개월 선행 보간 분모 + 최근3년 하위퍼센타일 바텀 - 2026-09-28부로 이 파일이 유일한 OP밴드 트래커, 구v1은 삭제됨)"),
    ("fetch_phase_warning_inputs.py", "시장 국면 대응 단계용 외부 시계열(코스닥 지수·SOX·Baa/ICE 등급별 스프레드) 수집(2026-10-14 추가, 섹터 페이지 지수 표시에도 씀)"),
    ("build_sector_ma_breadth.py", "섹터별 이평선 위 종목 비율 페이지 빌드(섹터 정리 기준, 기업밴드찾기2 일별 시총 - OP밴드 빌드가 저장한 캐시를 쓰므로 그 다음, 2026-10-14 추가)"),
    ("fetch_trading_value.py", "종목별 일별 거래대금 저장소 이어받기(KRX 일별 전종목 ACC_TRDVAL, 2026-10-29 추가)"),
    ("build_sector_trading_value.py", "섹터별 거래대금 페이지 빌드(일별 막대 + 20일 평균선, 섹터 정리 기준, 2026-10-29 추가)"),
    ("fetch_equity_dart.py", "상장사 분기 자본총계·당기순이익 이어받기(DART fnlttMultiAcnt, PBR 밴드용 - 새 보고서만, 올해 것은 월요일마다 재수집, 2026-11-01 추가)"),
    ("build_pbr_band.py", "PBR 밴드 + ROE 페이지 빌드(시총 / 자본총계 2015~, 블로그 PBR-ROE 요구 ROE·적정 PBR, 종목·섹터, 2026-11-01 추가)"),
    ("build_holdco.py", "지주사 스크리닝 페이지 빌드(엑셀 지주사 스크리닝 로직 - DART 타법인출자 상장 지분가치 × 25~50% + 지분외 가치 밴드, 2026-12-08 추가)"),
    ("build_flow_analysis.py", "수급 분석 페이지 빌드(data/manual/수급.xlsx 외국인·기관 순매수 / 시총, 섹터 정리 섹터별 8·15일 평균·교차·순위 - 시총 캐시 쓰므로 섹터 이평선 다음, 2026-10-19 추가)"),
    ("build_flow_stocks.py", "종목 수급 페이지 빌드(수급.xlsx 전 종목 수급 비율·8/15·볼린저 + 종목별 차트 json - 수급 분석 다음, 2026-10-19 추가)"),
    ("build_flow_lab.py", "수급 국면·평균단가(실험) 페이지 빌드(종목 수급이 만든 flow_stock_data 차트 재사용 - 종목 수급 다음, 2026-10-19 추가)"),
    ("build_market_phase.py", "시장 국면 점수 페이지 빌드(밸류하단3·공격방어2·120일선2 배점, 6국면 + 대응 단계 - OP밴드 종목별 데이터를 쓰므로 OP밴드 빌드 다음, 2026-10-07 추가)"),
    ("build_estimate_revision.py", "이익추정치 상향 트래커 빌드(FY1/FY2 컨센서스 1일·1주·1개월 변화율)"),
    ("build_bb_pick.py", "추정치 × 볼린저 선별 페이지 빌드(추정치 성장률 상위 + 섹터·종목 밴드 -> 상승+중심선 근처 / 하단에서 반등, 2026-12-15 추가)"),
    ("build_gap_page.py", "희망가 괴리율 페이지 빌드(기업 클릭 볼린저 차트의 날짜 표 갱신, 2026-12-17 추가)"),
    ("build_yoy_accel_tracker.py", "YoY 가속화 트래커 빌드(data/manual/*QoQ*.xlsx 기반, 분기 영업이익 YoY 및 가속도)"),
    ("build_sector_yoy_accel_tracker.py", "섹터별 YoY 가속화 트래커 빌드(YoY 가속화 트래커를 사용자가 정한 42개 섹터로 묶어 평균)"),
    ("build_briefing.py", "아침 회의용 시장 브리핑(A4 2장) PDF를 바탕화면 클로드/브리핑 폴더에 생성(홈페이지엔 안 올림) - 국면·시장 폭·섹터 4사분면 요약(2026-10-16 추가, 국면·섹터·섹터 YoY 페이지 다음)"),
    ("build_risk_signals.py", "조정 경고 신호 페이지 빌드(유동성 지표 + 돌파종목수 조합, 지표별 개별 발동 표시)"),
    ("build_tv_signal.py", "거래대금 신호 페이지 빌드(파동별 거래대금 고점 하락 + 가격 신고점 탐지)"),
    ("verify_prices_vs_krx.py", "MP 트래커 가격 시계열을 KRX 공식 정규장 종가와 주기적으로 대조(자동 수정 없음, 로그만)"),
    ("build_home.py", "홈페이지 빌드"),
]

# 느린 단계 - CORE_STEPS 배포 이후에 실행한다.
# 2026-09-07: 주식 스크리닝 페이지는 거의 안 쓰여서 완전히 삭제함(페이지/데이터/스크립트
# 전부 - screen_op_growth.py, fetch_dart_quarterly.py, fetch_dart_preliminary.py,
# fetch_valuation_bands.py, fetch_stock_issues.py, build_screening_page.py, dart_client.py,
# 그 위에서만 쓰이던 수주잔고(order backlog) 관련 스크립트·Windows 예약작업까지). 되돌리려면
# git log에서 이 커밋 이전 버전의 해당 파일들을 복구해야 함(주석 몇 줄로 복원 안 됨).
SLOW_STEPS = [
    ("fetch_kospi_per_tracker.py", "코스피 선행 PER 트래커: 시총상위50 컨센서스 PER 집계(하루 1행 누적)"),
    ("fetch_kosdaq_per_tracker.py", "코스닥 선행 PER 트래커: 시총상위50 컨센서스 PER 집계(하루 1행 누적)"),
    ("build_per_tracker_page.py", "코스피·코스닥 선행 PER 트래커 페이지 빌드"),
    ("fetch_op_band_consensus.py", "OP밴드: 전종목 FnGuide 컨센서스 교차검증 수집(종목당 API 호출, 느림)"),
    ("build_op_band_v2.py", "OP밴드 트래커 재빌드(FnGuide 교차검증 반영)"),
    ("build_sector_ma_breadth.py", "섹터별 이평선 위 종목 비율 재빌드(OP밴드 재빌드로 시총 캐시 갱신된 뒤)"),
    ("build_flow_analysis.py", "수급 분석 재빌드(시총 캐시 갱신 반영)"),
    ("build_flow_stocks.py", "종목 수급 재빌드(시총 캐시 갱신 반영)"),
    ("build_flow_lab.py", "수급 국면·평균단가(실험) 재빌드(시총 캐시 갱신 반영)"),
    ("fetch_holdco_dart.py", "지주사 스크리닝용 DART 타법인출자 현황 이어받기(새 정기보고서가 나온 종목만, 2026-12-08 추가)"),
    ("build_holdco.py", "지주사 스크리닝 재빌드(새 출자 현황·시총 캐시 반영)"),
    ("fetch_foreign_hold.py", "종목별 외국인 보유율 이어받기(네이버 일별, 퀀트 순위 상승 국면 가중치용 - 2026-11-19 추가, 2~5분)"),
    ("build_quant_rank.py", "퀀트 종합 순위 재빌드(밴드 갱신·코스피 200일선 국면·외국인 보유율 반영, 2026-11-19 추가)"),
    ("build_briefing.py", "아침 브리핑 재생성(섹터 재빌드 반영)"),
    ("build_home.py", "홈페이지 빌드(PER 트래커 최신 링크 반영용으로 한 번 더)"),
]

# KRX 재시도 단계 - CORE_STEPS(아침 7시반) 시점엔 KRX가 당일 데이터를 아직 안 줬을 수 있는데,
# SLOW_STEPS(DART 등)가 끝나는 늦은 오전엔 발표가 끝나있는 경우가 많다. fetch_adr.py/
# fetch_bollinger_prices.py 둘 다 이미 받은 날짜는 건너뛰므로 하루 두 번 돌아도 안전(멱등).
CATCHUP_STEPS = [
    ("fetch_adr.py", "[재시도] 코스피/코스닥 ADR (KRX 발표 지연 대비)"),
    ("fetch_bollinger_prices.py", "[재시도] 볼린저밴드 돌파종목수용 종가 (KRX 발표 지연 대비)"),
    ("fetch_ohlc_prices.py", "[재시도] 전종목 일별 봉(KRX 발표 지연 대비)"),
    ("fetch_krx.py", "[재시도] 코스피 시가총액·거래대금(KRX 종목별 합산 - 07:30엔 전일분이 아직 없을 때가 많음, 2026-10-13 추가)"),
    ("build_tv_signal.py", "[재시도] 거래대금 신호 재빌드"),
    ("build_bollinger_breakout.py", "[재시도] 볼린저밴드 돌파 종목수 트래커 재빌드"),
    ("build_bollinger_stocks.py", "[재시도] 종목 볼린저 밴드 페이지 재빌드"),
    ("build_sector_bb_trend.py", "[재시도] 섹터별 볼린저 밴드 추세 재빌드"),
    ("build_bb_pick.py", "[재시도] 추정치 × 볼린저 선별 재빌드"),
    ("build_gap_page.py", "[재시도] 희망가 괴리율 페이지 재빌드"),
    ("build_relative_strength.py", "[재시도] 종목 상대강도 순위 페이지 재빌드"),
    ("build_beat_days.py", "[재시도] 시장 대비 강한 종목 페이지 재빌드"),
    ("build_market_phase.py", "[재시도] 시장 국면 점수 페이지 재빌드"),
    ("fetch_kospi_per_tracker.py", "[재시도] 코스피 선행 PER(07:30엔 KRX 전일분이 없어 전전일로 덮어쓰고 전일 행이 빠지던 문제 - 2026-10-21 사용자 \"지수 내렸는데 PER 올랐다\")"),
    ("fetch_kosdaq_per_tracker.py", "[재시도] 코스닥 선행 PER"),
    ("build_per_tracker_page.py", "[재시도] PER 트래커 페이지 재빌드"),
    ("build_briefing.py", "[재시도] 아침 브리핑 재생성(국면 재빌드 반영)"),
    ("build_dashboard.py", "[재시도] 유동성 대시보드 재빌드(ADR 반영)"),
    ("build_risk_signals.py", "[재시도] 조정 경고 신호 재빌드"),
    ("build_home.py", "[재시도] 홈페이지 재빌드"),
]


def run_steps(steps, write, error_log_path):
    overall_ok = True
    for script, label in steps:
        write(f"\n--- {label} ({script}) ---")
        result = subprocess.run(
            [PYTHON, str(SCRIPTS_DIR / script)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        write(result.stdout)
        if result.stderr:
            write("[STDERR]\n" + result.stderr)

        if result.returncode != 0:
            overall_ok = False
            error_msg = (
                f"[{datetime.now().isoformat()}] {script} 실패 "
                f"(exit code {result.returncode})\n{result.stderr}\n"
            )
            write(f"경고: {script} 실패, 다음 단계는 계속 진행합니다.")
            with open(error_log_path, "a", encoding="utf-8") as err_f:
                err_f.write(error_msg)
    return overall_ok


def git_deploy(write, commit_msg):
    write(f"\n--- GitHub 배포 (git commit + push): {commit_msg} ---")
    try:
        subprocess.run(["git", "add", "-A"], cwd=BASE_DIR, check=True, capture_output=True, text=True)
        diff = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=BASE_DIR)
        if diff.returncode == 0:
            write("변경 사항 없음, 커밋 스킵")
            return
        subprocess.run(["git", "commit", "-m", commit_msg], cwd=BASE_DIR, check=True, capture_output=True, text=True)
        push = subprocess.run(["git", "push"], cwd=BASE_DIR, capture_output=True, text=True)
        if push.returncode == 0:
            write("git push 완료")
        else:
            write(f"경고: git push 실패\n{push.stderr}")
    except Exception as e:
        write(f"경고: git 배포 단계 실패 ({e})")


def main():
    LOGS_DIR.mkdir(exist_ok=True)
    today = datetime.now().strftime("%Y-%m-%d")
    log_path = LOGS_DIR / f"{today}.log"
    error_log_path = LOGS_DIR / "error.log"

    with open(log_path, "a", encoding="utf-8") as log_f:
        def write(line):
            try:
                print(line)
            except UnicodeEncodeError:
                # 콘솔 코드페이지(cp949)가 못 그리는 문자가 섞이면 print()가 죽어서 파이프라인
                # 전체가 중단된다 - 로그 파일(UTF-8)에는 항상 정상 기록되니 콘솔 출력만 깨진
                # 문자를 물음표로 바꿔서 죽지 않게 한다.
                enc = sys.stdout.encoding or "utf-8"
                print(line.encode(enc, errors="replace").decode(enc, errors="replace"))
            log_f.write(line + "\n")

        write(f"\n===== 파이프라인 실행 시작: {datetime.now().isoformat()} =====")

        core_ok = run_steps(CORE_STEPS, write, error_log_path)
        git_deploy(write, f"데이터 자동 갱신 {today}")

        slow_ok = run_steps(SLOW_STEPS, write, error_log_path)
        git_deploy(write, f"데이터 자동 갱신(스크리닝/PER) {today}")

        catchup_ok = run_steps(CATCHUP_STEPS, write, error_log_path)
        git_deploy(write, f"데이터 자동 갱신(KRX 재시도) {today}")

        overall_ok = core_ok and slow_ok and catchup_ok
        write(f"\n===== 파이프라인 실행 종료: {datetime.now().isoformat()} (성공={overall_ok}) =====")

    sys.exit(0 if overall_ok else 1)


if __name__ == "__main__":
    from keep_awake import keep_awake
    keep_awake()   # 도는 동안 PC가 다시 절전으로 들어가지 않게(2026-10-12)
    main()
