"""
docs/index.html(홈/랜딩 페이지)을 만든다. GitHub Pages는 docs/index.html을 루트로 서빙하므로
이 파일이 실제 홈페이지가 되고, 유동성 대시보드(liquidity.html) 등은 여기서 링크로 들어간다.
"""
import os
from datetime import datetime

DOCS_DIR = os.path.join(os.path.dirname(__file__), "..", "docs")
OUT_PATH = os.path.join(DOCS_DIR, "index.html")

SECTIONS = [
    ("유동성 · 위험 신호", [
        ("liquidity.html", "&#128200;", "유동성 지표 보기",
         "한국은행/KOFIA/KRX 기반 국내 증시 유동성 스크리닝 대시보드 - M2, 신용융자, 투자자예탁금, 수급주체 등."),
        ("risk_signals.html", "&#128680;", "조정 경고 신호",
         "유동성 지표 + 돌파종목수 조합(15개) - 자금·유동성/시장폭/심리 3그룹으로 나눠 지금 몇 개가 발동 중인지 확인."),
        ("bollinger_breakout.html", "&#128300;", "볼린저밴드 돌파 종목수",
         "코스피·코스닥 전종목 20일 볼린저밴드 상단 돌파 종목수(막대) + 5/10/20일·12주선, 지수와 비교."),
        ("bollinger_stocks.html", "&#128207;", "종목 볼린저 밴드",
         "전 종목 20일·2σ 볼린저 밴드 상태 - 상단 돌파·근접·하단 이탈, %B, 밴드폭과 1년 백분위(스퀴즈), 스퀴즈 후 돌파, 시장·시총·섹터 필터. 종목을 누르면 가격+밴드·%B·밴드폭 차트(기간·σ 조절, ← → 로 넘겨보기)."),
        ("sector_bb_trend.html", "&#129517;", "섹터별 볼린저 밴드 추세",
         "섹터 안 종목들의 주봉 볼린저 밴드 방향(상승·완만·하락) 비중으로 섹터를 상승 추세·반등·완만·꺾임·하락 추세로 분류 - 시장 대비 순, 26주 추이, 섹터를 누르면 비중 추이 차트와 종목 목록."),
        ("bb_pick.html", "&#127919;", "추정치 × 볼린저 선별",
         "2026→2028 영업이익 성장률 상위 200 중 섹터 볼린저(상승 추세·반등·완만)·종목 밴드(상승·완만) 통과 종목을 A 상승 추세 + 중심선 근처 / B 하단에서 올라오는 반등으로 나눠 보여줌 - 종목을 누르면 주봉 밴드 차트."),
        ("gap.html", "&#127991;", "희망가 괴리율",
         "추정치 상향 상위 종목의 희망가와 현재가 괴리율 - 현재가는 장중 2시간마다 자동 갱신, 희망가는 페이지에서 바로 수정(수정하면 괴리율 즉시 재계산)."),
        ("tv_signal.html", "&#9889;", "거래대금 신호",
         "가격은 신고점인데 파동별 거래대금 최고치는 낮아지는 상태 탐지 - 신호 후 1~4주 단기 조정 백테스트 결과 포함."),
    ]),
    ("시장 국면 · 상대강도", [
        ("market_phase.html", "&#129517;", "시장 국면 점수",
         "밸류 하단 종목 비율(3점) · 공격-방어 섹터 상대강도(2점) · 120일선 위 종목 비율(2점)로 만든 0~100 점수와 6국면(반등시작~대형주까지 바닥) 판정 - 2018~2026 백테스트로 정한 배점, 지표별 차트 따로 제공."),
        ("sector_ma_breadth.html", "&#128200;", "섹터 이평선 위 비율",
         "섹터 정리 섹터별로 이동평균선(기본 20일, 10~200일 선택) 위에 있는 종목 비율의 추이 - 높을수록 섹터 강함. 종목 수/시총 가중 전환, 주간 히트맵, 소속 종목 이격도. 기업밴드찾기2 일별 시가총액 기준."),
        ("sector_etf_common.html", "&#129513;", "섹터 ETF 공통 편입종목",
         "반도체·비반도체별 1개월 수익률 상위 8개 ETF가 같이 담은 종목(상위 10개 구성종목 기준) - 몇 개 ETF에 들어 있는지·평균 비중·전일 대비 신규/이탈 변화를 매일 확인. 삼성전자·SK하이닉스·SK스퀘어(IDM)는 제외."),
        ("sector_trading_value.html", "&#128202;", "섹터 거래대금",
         "섹터 정리 섹터별 일별 거래대금(막대)과 20일 평균선 - 오늘이 평균의 몇 배인지, 시장 대비 비중, 구성종목 거래대금 상위까지."),
        ("pbr_band.html", "&#128208;", "PBR 밴드 · ROE",
         "시총 / 자본총계로 만든 2015년부터의 PBR 밴드(하위10%·중앙값·상위10% 선)와 최근 4분기 ROE - 종목·섹터별, 이력 연수 필터. 블로그 공식으로 지금 PBR이 요구하는 ROE와 적정 PBR, 괴리까지."),
        ("flow_analysis.html", "&#128176;", "수급 분석",
         "섹터 정리 섹터별 외국인·기관 순매수의 시가총액 대비 비율(bp) - 8일·15일 평균과 골드/데드크로스, 시총과 누적 순매수 비교, 섹터 수급 순위와 소속 종목 수급, 주가와의 상관 검증 요약."),
        ("flow_stocks.html", "&#128176;", "종목 수급",
         "전 종목 외국인·기관 순매수의 시가총액 대비 비율 - 8일·15일 평균, 골드/데드, 수급 볼린저 과매수·과매도, 5·20일 순매수(외국인·기관), 시총·섹터·상태 필터, 종목을 누르면 수급 방향·볼린저·누적 순매수 차트."),
        ("flow_lab.html", "&#129514;", "수급 국면·평균단가 (실험)",
         "외국인·기관이 많이 샀나·지금도 사나·산 가격(40일 평균단가)보다 위인가를 합친 국면(끌어올리기·매집·쉬어가기·저점 매수·이탈) - 섹터·종목별, 외국인·기관 따로, 평균단가 차트와 2025~2026 검증."),
        ("relative_strength.html", "&#127942;", "종목 상대강도 순위",
         "코스피·코스닥 전종목(보통주)의 1주~6달 코스피 대비 초과수익률과 기간별 순위를 한 표에서 비교 - 기간 체크박스로 보고 싶은 기간만 골라 '코스피를 이긴 종목만'·'상위 N%' 필터와 평균 순위 정렬 적용, 섹터는 내 섹터 정리 우선(없으면 네이버 업종), 전체/섹터 내 순위 전환, CSV 저장."),
        ("beat_days.html", "&#128170;", "시장 대비 강한 종목",
         "최근 3·5·7·10거래일 중 코스피를 이긴 날(하락일엔 덜 빠지고 상승일엔 더 오른 날) 수 - 하락일·상승일 승 따로, 기간 누적 초과수익률, 10일 승패 막대, 승수 분포에서 바로 골라보기, 시장·시총·섹터 필터."),
        ("relative_strength.html#sector", "&#127970;", "섹터별 상대강도 순위",
         "내 섹터 정리 파일의 섹터로만 구분한 섹터별 코스피 대비 수익률 순위(소속 종목 평균 - 엑셀 '섹터 상대강도'와 같은 방식, 중앙값·이긴 종목 비율 전환) + 코스피 비중, 섹터를 누르면 소속 종목이 펼쳐짐."),
    ]),
    ("밸류에이션", [
        ("holdco.html", "&#127970;", "지주사 스크리닝",
         "엑셀 지주사 스크리닝과 같은 방식 - 상장 자회사 지분가치(DART 타법인출자 보유 주식 × 현재가) × 25~50% + 지분외 가치로 밴드 하단·상단 가격을 잡고 지금 위치 판정. 지주사 대부분(홀딩스·지주·지분가치 큰 회사), 시총/지분가치 3년 추이 차트, 비율 조절."),
        ("op_band.html", "&#128200;", "OP밴드 트래커",
         "전종목 시가총액 대비 영업이익 추정치 배수 밴드 - 12개월 선행 보간으로 분모를 연속화해 7월 스위칭 절벽을 없애고, 바텀을 '최근 N년 하위 퍼센타일'로 잡아 바텀 대비 근접순으로 저평가 종목을 스크리닝."),
        ("per_tracker.html", "&#128201;", "코스피 선행 PER 트래커",
         "코스피 시총 상위 50종목의 후행/당해선행(2026E)/차년선행(2027E) PER을 시가총액 가중으로 집계 - 코스피 지수와 함께 추적."),
        ("kosdaq_per_tracker.html", "&#128201;", "코스닥 선행 PER 트래커",
         "동일한 방식으로 코스닥 시총 상위 50종목 기준 선행/후행 PER을 집계 - 코스닥 지수와 함께 추적."),
        ("estimate_revision.html", "&#128200;", "이익추정치 상향 트래커",
         "전종목 당해(FY1)/차년(FY2) 영업이익 컨센서스가 1일·1주·1개월 단위로 얼마나 상향/하향됐는지 추적 - 차년 추정치가 없는 종목은 TTM으로 대신 비교."),
        ("quant_rank.html", "&#127942;", "퀀트 종합 순위",
         "코스피 200일선 국면별 가중치(시총 2,000억 이상, 시장 국면 점수에 따라 상승형/하락형 가중치) · 추천 40 = 강세 지속 20(5·7일 코스피를 이긴 종목) + 반등 시작 20(10일 약했다 3일 강해짐), 각각 총점 순로 합산한 종합 점수 상위 종목 - 전일·1주 전 대비 순위 변화, 상위 20 진입/이탈, 시총 하한·섹터 필터."),
        ("yoy_accel_tracker.html", "&#128640;", "YoY 가속화 트래커",
         "컨센서스(FnGuide 추정치) 있는 종목의 분기 영업이익 전년동기대비(YoY) 증감률과, 그 YoY가 전분기보다 더 가속되고 있는지 스크리닝 - 시가총액 추이와 함께 종목별 차트로 확인."),
        ("sector_yoy_accel_tracker.html", "&#128202;", "섹터별 YoY 가속화 트래커",
         "YoY 가속화 트래커와 같은 원본을 사용자가 정한 42개 섹터로 묶어 분기별 평균YoY%·가속도를 섹터 단위로 비교."),
    ]),
    ("포트폴리오 · 원자재", [
        ("troy_mp.html", "&#128181;", "MP 트래커",
         "리서치팀 모델 포트폴리오 4종 - 롱온리(트로이 MP·쉴드 MP·민구MP)는 종목별 매수단가/수익률과 벤치마크 대비 초과성과를, 롱숏(코스닥 롱숏 지수)은 NET EXPOSURE·MDD까지 추적. 페이지 안에서 네 포트폴리오를 탭으로 전환."),
        ("crack_spread.html", "&#9981;", "정유화학 정제마진 트래커",
         "EIA 공식 데이터 기반 3:2:1 크랙 스프레드(WTI/휘발유/경유) - 2006년~ 일별 추이, 엑셀 다운로드 지원."),
        ("taylor_rule.html", "&#127974;", "테일러 준칙 적정금리 트래커",
         "테일러 준칙(근원PCE·실업률갭 기반)으로 계산한 미국 적정금리를 연준 기준금리·미국채 10년물과 함께 비교 - FRED 공식 데이터."),
        ("inflation_nowcast.html", "&#128202;", "인플레이션 나우캐스트 트래커",
         "클리블랜드 연은 나우캐스팅 모델의 CPI·Core CPI·PCE·Core PCE MoM/YoY 예측치를 매일 추적 - BLS/BEA 공식 발표 전 선행 추정치."),
    ]),
]


def render_card(href, icon, title, desc):
    return f"""
    <a class="card" href="{href}">
      <div class="icon">{icon}</div>
      <h2>{title}</h2>
      <p>{desc}</p>
      <div class="arrow">바로가기 &rarr;</div>
    </a>"""


def render_section(title, cards):
    cards_html = "".join(render_card(*c) for c in cards)
    return f"""
  <div class="section">
    <h3 class="section-title">{title}</h3>
    <div class="cards">{cards_html}
    </div>
  </div>"""


TEMPLATE = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<title>국내 리서치팀 데이터 확인</title>
<style>
  body {{ font-family: -apple-system, "Malgun Gothic", sans-serif; background:#0f1115; color:#e6e6e6; margin:0;
    padding:60px 24px; display:flex; flex-direction:column; align-items:center; }}
  h1 {{ font-size:26px; margin:0 0 8px 0; }}
  .updated {{ color:#9aa0a6; font-size:13px; margin-bottom:40px; }}
  .content {{ width:100%; max-width:920px; }}
  .section {{ margin-bottom:40px; }}
  .section:last-child {{ margin-bottom:0; }}
  .section-title {{ font-size:13px; color:#4dabf7; text-transform:uppercase; letter-spacing:0.06em;
    font-weight:bold; margin:0 0 16px 0; padding-bottom:8px; border-bottom:1px solid #23262e; }}
  .cards {{ display:grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap:20px; }}
  a.card {{ display:block; background:#1a1d24; border:1px solid #23262e; border-radius:14px; padding:24px 22px;
    text-decoration:none; color:inherit; transition:border-color 0.15s, transform 0.15s; }}
  a.card:hover {{ border-color:#4dabf7; transform:translateY(-2px); }}
  .card .icon {{ font-size:26px; margin-bottom:10px; }}
  .card h2 {{ font-size:17px; margin:0 0 8px 0; }}
  .card p {{ font-size:13px; color:#9aa0a6; line-height:1.6; margin:0; }}
  .card .arrow {{ color:#4dabf7; font-size:13px; margin-top:14px; }}
</style>
</head>
<body>
  <h1>국내 리서치팀 데이터 확인</h1>
  <div class="updated">최종 갱신일시: {updated_at}</div>
  <div class="content">{sections_html}
  </div>
</body>
</html>
"""


def main():
    sections_html = "".join(render_section(title, cards) for title, cards in SECTIONS)
    html = TEMPLATE.format(
        updated_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
        sections_html=sections_html,
    )
    os.makedirs(DOCS_DIR, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"저장 완료: {OUT_PATH}")


if __name__ == "__main__":
    main()
