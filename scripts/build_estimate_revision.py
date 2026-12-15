"""
이익추정치 상향 트래커 - "기업 밴드 찾기 2" 신형 파일(NFY1/NFY2 컬럼, 매일 갱신)에서
당해년도(FY1)/차년도(FY2) 영업이익 컨센서스가 최근 상향되고 있는 종목을 찾는다.

OP밴드 트래커와는 목적이 달라서 별도 페이지로 분리했다(2026-09-07 사용자 요청) - OP밴드는
"6월 스위칭 룰로 지금 어느 연도 추정치를 쓸지 골라서 배수가 얼마인지" 보는 거고, 이건
"NFY1/NFY2 각각을 스위칭 없이 그대로 연속 시계열로 두고 그 값 자체가 시간에 따라 상향/
하향되고 있는지"를 본다. 그래서 구형(분기 합산) 파일은 지원 안 하고 신형 파일 전용이다 -
구형은애초에 이 정도로 자주 안 바뀌어서 "상향 추이" 자체가 의미가 약함.

산출 로직:
1) build_op_band.py와 동일한 방식으로 회사별 컬럼블록(시가총액/TTM/NFY1/NFY2)을 탐지한다.
   NFY1/NFY2가 없는 종목(구형 파일에만 있던 분기형 종목)은 건너뛴다.
2) 날짜별 NFY1/NFY2 값을 스위칭 없이 그대로 시계열로 모은다(값이 없는 날은 결측으로 둠 -
   회계연도가 안 채워진 기간을 이전 값으로 채우거나 하지 않는다. 지어내지 않는다).
3) 최신값 대비 "N 거래일 전" 값과 비교해서 상향률(%)을 1일/1주(5거래일)/1개월(21거래일)
   세 가지로 계산한다. 두 값 다 있어야 계산하고, 과거값이 0이면(혹은 결측이면) None.
4) 결과를 종목별 JSON으로 페이지에 통째로 임베드한다(OP밴드처럼 종목당 파일로 안 쪼갬 -
   시계열 전체가 아니라 요약 숫자 몇 개만 필요해서 용량이 가볍다).
"""
import json
import os
from datetime import datetime

import openpyxl
import pandas as pd

from build_op_band import load_band_workbook
from build_op_band import (
    MKTCAP_ITEM, TTM_ITEM, QUARTER_ITEM, HEADER_CODE_ROW, HEADER_NAME_ROW,
    HEADER_ITEM_ROW, HEADER_BASEDATE_ROW, DATA_START_ROW,
    find_workbook, detect_blocks, load_naver_sector_map, load_sector_map, load_fnguide_map,
)

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")
DOCS_DIR = os.path.join(os.path.dirname(__file__), "..", "docs")
OUT_PATH = os.path.join(DOCS_DIR, "estimate_revision.html")

LOOKBACKS = [("1d", 1, "1일"), ("1w", 5, "1주"), ("1m", 21, "1개월")]


def process_sheet(ws):
    max_col = ws.max_column
    max_row = ws.max_row

    def read_row(r):
        return next(ws.iter_rows(min_row=r, max_row=r, max_col=max_col, values_only=True))

    row_codes = read_row(HEADER_CODE_ROW)
    row_names = read_row(HEADER_NAME_ROW)
    row_items = read_row(HEADER_ITEM_ROW)
    row_basedate = read_row(HEADER_BASEDATE_ROW)

    blocks = detect_blocks(row_codes)

    dates = []
    data_rows = []
    for row in ws.iter_rows(min_row=DATA_START_ROW, max_row=max_row, max_col=max_col, values_only=True):
        d = row[0]
        if d is None:
            continue
        if isinstance(d, datetime):
            dates.append(d)
            data_rows.append(row)

    results = {}
    for code, start, end in blocks:
        mktcap_idx = ttm_idx = nfy1_idx = nfy2_idx = nfy3_idx = None
        for k in range(start, end):
            item = row_items[k]
            base = row_basedate[k]
            if item == MKTCAP_ITEM:
                mktcap_idx = k
            elif item == TTM_ITEM:
                ttm_idx = k
            elif item == QUARTER_ITEM:
                if base == "NFY1":
                    nfy1_idx = k
                elif base == "NFY2":
                    nfy2_idx = k
                elif base == "NFY3":   # 3년차(지금 2028년) - 2026-12-07 갱신용 파일에 추가됨, 그 날부터 쌓임
                    nfy3_idx = k

        # 신형 파일 전용 - NFY1/NFY2 둘 다 없는(구형 분기형) 종목은 건너뛴다.
        if mktcap_idx is None or (nfy1_idx is None and nfy2_idx is None):
            continue

        name = row_names[start] if start < len(row_names) else code
        series_dates, series_mktcap, series_fy1, series_fy2, series_fy3, series_ttm = [], [], [], [], [], []
        for row_vals, d in zip(data_rows, dates):
            mktcap = row_vals[mktcap_idx]
            if mktcap is None:
                continue
            fy1 = row_vals[nfy1_idx] if nfy1_idx is not None else None
            fy2 = row_vals[nfy2_idx] if nfy2_idx is not None else None
            fy3 = row_vals[nfy3_idx] if nfy3_idx is not None else None
            ttm = row_vals[ttm_idx] if ttm_idx is not None else None
            if fy1 is None and fy2 is None and ttm is None:
                continue
            series_dates.append(d.strftime("%Y-%m-%d"))
            series_mktcap.append(mktcap)
            series_fy1.append(fy1)
            series_fy2.append(fy2)
            series_fy3.append(fy3)
            series_ttm.append(ttm)

        if not series_dates:
            continue
        results[code] = {"name": name, "dates": series_dates, "mktcap": series_mktcap,
                          "fy1": series_fy1, "fy2": series_fy2, "fy3": series_fy3, "ttm": series_ttm}
    return results


def pct_change(series, back):
    """series의 마지막 값 대비 back개 데이터포인트 전 값의 변화율(%). 둘 중 하나라도 없거나
    과거값이 0이면 None(지어내지 않음)."""
    if len(series) <= back:
        return None
    latest = series[-1]
    past = series[-1 - back]
    if latest is None or past is None or past == 0:
        return None
    return round((latest / past - 1) * 100, 2)


def build_summary_row(code, data, sector_map, naver_sector_map, fnguide_map=None):
    dates = data["dates"]
    fy1 = data["fy1"]
    fy2 = data["fy2"]
    ttm = data["ttm"]
    mktcap = data["mktcap"]

    # NFY1은 "그 날짜가 속한 연도", NFY2는 "다음 연도" 컨센서스다(build_op_band.py 확인 내용과
    # 동일). 최신 행 기준이면 각각 올해/내년.
    today = datetime.today()
    this_year, next_year = today.year, today.year + 1
    fng = (fnguide_map or {}).get(code, {})

    # FY2(차년도, 27년) 컨센서스 자체가 없는 종목이 많다("27년은 없는거니까") - 엑셀에 없어도
    # 네이버(FnGuide 소스) 컨센서스가 있으면 그걸로 먼저 보정하고(2026-09-14 추가), 그것도
    # 없으면 TTM(최근 12개월 실적)을 대신 비교 대상으로 쓴다(2026-09-07 사용자 요청). FY1도
    # 같은 논리로 폴백하되, 실제로 FY1이 비는 경우는 드물다. 폴백 여부는 fy1_source/fy2_source에
    # "FY"/"FnGuide"/"TTM"으로 남겨서 화면에 표시 - 어느 걸로 비교했는지 숨기지 않는다.
    # (FnGuide는 "오늘 시점" 값만 있어서 과거 시계열은 못 채우므로 fy1_series/fy2_series는
    # 그대로 두고 latest 값만 교체 - 1일/1주/1개월 변화율은 원래도 결측이라 계산 결과는 그대로.)
    latest_fy1 = fy1[-1]
    fy1_source = "FY"
    fy1_series = fy1
    if latest_fy1 is None and this_year in fng:
        latest_fy1 = fng[this_year] / 1000  # load_fnguide_map은 원 단위 -> 천원으로 환산(fy는 천원)
        fy1_source = "FnGuide"
    if latest_fy1 is None:
        latest_fy1 = ttm[-1]
        fy1_source = "TTM"
        fy1_series = ttm

    latest_fy2 = fy2[-1]
    fy2_source = "FY"
    fy2_series = fy2
    if latest_fy2 is None and next_year in fng:
        latest_fy2 = fng[next_year] / 1000
        fy2_source = "FnGuide"
    if latest_fy2 is None:
        latest_fy2 = ttm[-1]
        fy2_source = "TTM"
        fy2_series = ttm

    # 3년차(NFY3, 지금 2028년) - 2026-12-07 사용자 "28년 추정치도 들어와 있을 거 ... 28년도 추가해주라".
    # 갱신용 파일에만 있어서 2026-12-02부터 쌓인다(1주·1개월 상향률은 그만큼 쌓여야 나옴). 3년 뒤 추정치는
    # 실적이 없어서 TTM으로 대신하지 않는다(엉뚱한 비교가 됨) - 없으면 FnGuide, 그것도 없으면 빈칸.
    fy3 = data.get("fy3") or [None] * len(dates)
    latest_fy3 = fy3[-1]
    fy3_source = "FY" if latest_fy3 is not None else None
    if latest_fy3 is None and (this_year + 2) in fng:
        latest_fy3 = fng[this_year + 2] / 1000
        fy3_source = "FnGuide"

    if latest_fy1 is None and latest_fy2 is None:
        return None

    bare_code = code.lstrip("A")
    sector = naver_sector_map.get(bare_code) or sector_map.get(data["name"])

    row = {
        "code": code, "name": data["name"], "sector": sector,
        "latest_date": dates[-1],
        "mktcap": round(mktcap[-1], 0) if mktcap[-1] is not None else None,
        "fy1": round(latest_fy1, 0) if latest_fy1 is not None else None,
        "fy2": round(latest_fy2, 0) if latest_fy2 is not None else None,
        "fy3": round(latest_fy3, 0) if latest_fy3 is not None else None,
        "fy1_source": fy1_source, "fy2_source": fy2_source, "fy3_source": fy3_source,
    }
    for key, back, _ in LOOKBACKS:
        row[f"fy1_{key}"] = pct_change(fy1_series, back)
        row[f"fy2_{key}"] = pct_change(fy2_series, back)
        row[f"fy3_{key}"] = pct_change(fy3, back)
    # 차년→3년차 성장률(27→28), 부호 처리는 아래 FY1→FY2와 같은 원칙
    row["fy3_vs_fy2_growth"] = None
    row["fy3_vs_fy2_growth_label"] = None
    if latest_fy2 not in (None, 0) and latest_fy3 is not None:
        if latest_fy2 > 0 and latest_fy3 > 0:
            row["fy3_vs_fy2_growth"] = round((latest_fy3 / latest_fy2 - 1) * 100, 2)
        elif latest_fy2 < 0 and latest_fy3 > 0:
            row["fy3_vs_fy2_growth_label"] = "흑자전환"
        elif latest_fy2 > 0 and latest_fy3 < 0:
            row["fy3_vs_fy2_growth_label"] = "적자전환"
        elif latest_fy2 < 0 and latest_fy3 < 0:
            row["fy3_vs_fy2_growth_label"] = "적자지속"
    row["growth3_mixed_ttm"] = fy2_source == "TTM"
    # 27·28년 합산 성장률 = 당해(26) → 3년차(28) 2년 누적(2026-12-07 사용자 "27년 28년 합산 성장률").
    # 연평균(CAGR)은 화면에서 누적값으로 계산해 같이 보여준다. 부호 처리는 위와 같은 원칙.
    row["fy3_vs_fy1_growth"] = None
    row["fy3_vs_fy1_growth_label"] = None
    if latest_fy1 not in (None, 0) and latest_fy3 is not None:
        if latest_fy1 > 0 and latest_fy3 > 0:
            row["fy3_vs_fy1_growth"] = round((latest_fy3 / latest_fy1 - 1) * 100, 2)
        elif latest_fy1 < 0 and latest_fy3 > 0:
            row["fy3_vs_fy1_growth_label"] = "흑자전환"
        elif latest_fy1 > 0 and latest_fy3 < 0:
            row["fy3_vs_fy1_growth_label"] = "적자전환"
        elif latest_fy1 < 0 and latest_fy3 < 0:
            row["fy3_vs_fy1_growth_label"] = "적자지속"
    row["growth13_mixed_ttm"] = fy1_source == "TTM"

    # FY1(당해) 대비 FY2(차년도) 성장률 - "추정치가 시간이 지나며 상향/하향됐는지"(위 컬럼들)와는
    # 다른 지표로, "지금 시점에 내년이 올해보다 얼마나 더 좋아질 걸로 보는지"(2026-09-07 요청).
    # 둘 중 하나라도 TTM 폴백값이면 순수 FY1/FY2 비교가 아니라는 걸 growth_mixed_ttm으로 표시.
    #
    # 부호가 섞이면(적자<->흑자 전환) 단순 비율(fy2/fy1-1)이 정반대로 오해를 부른다(2026-09-15
    # 사용자 지적) - 예: FY1=-100, FY2=+50(적자에서 흑자 전환, 실제로는 개선)인데
    # 50/-100-1 = -150%로 나와서 대폭 "악화"된 것처럼 보임. OP밴드 v2의 부호 처리와 같은
    # 원칙으로, 부호가 다르거나 둘 다 적자인 구간은 숫자 대신 "흑자전환/적자전환/적자지속"
    # 라벨로 보여주고 오해를 부르는 % 자체를 아예 계산하지 않는다.
    row["fy2_vs_fy1_growth"] = None
    row["fy2_vs_fy1_growth_label"] = None
    if latest_fy1 not in (None, 0) and latest_fy2 is not None:
        if latest_fy1 > 0 and latest_fy2 > 0:
            row["fy2_vs_fy1_growth"] = round((latest_fy2 / latest_fy1 - 1) * 100, 2)
        elif latest_fy1 < 0 and latest_fy2 > 0:
            row["fy2_vs_fy1_growth_label"] = "흑자전환"
        elif latest_fy1 > 0 and latest_fy2 < 0:
            row["fy2_vs_fy1_growth_label"] = "적자전환"
        elif latest_fy1 < 0 and latest_fy2 < 0:
            row["fy2_vs_fy1_growth_label"] = "적자지속"
    row["growth_mixed_ttm"] = fy1_source != "FY" or fy2_source != "FY"
    return row


TEMPLATE = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<title>이익추정치 상향 트래커</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/xlsx/0.18.5/xlsx.full.min.js"></script>
<style>
  body {{ font-family: -apple-system, "Malgun Gothic", sans-serif; background:#0f1115; color:#e6e6e6; margin:0; padding:24px; }}
  a.back {{ color:#4dabf7; font-size:13px; text-decoration:none; }}
  h1 {{ font-size:20px; margin:8px 0 4px 0; }}
  .updated {{ color:#9aa0a6; font-size:13px; margin-bottom:20px; }}
  td.rank {{ color:#9aa0a6; text-align:right; font-variant-numeric:tabular-nums; }}
  .filters {{ display:flex; flex-wrap:wrap; gap:14px; align-items:center; margin-bottom:16px;
    background:#1a1d24; border:1px solid #23262e; border-radius:10px; padding:14px 16px; }}
  .filters label {{ font-size:13px; color:#9aa0a6; display:flex; align-items:center; gap:6px; }}
  .filters input, .filters select {{ background:#0f1115; border:1px solid #23262e; color:#e6e6e6;
    border-radius:6px; padding:5px 8px; font-size:13px; }}
  .filters input[type="text"] {{ width:110px; }}
  .filters input[type="number"] {{ width:80px; }}
  .filters button {{ background:#4dabf7; border:none; color:#0f1115; font-weight:600;
    border-radius:6px; padding:6px 12px; font-size:13px; cursor:pointer; }}
  .filters button:hover {{ background:#74c0fc; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; }}
  th, td {{ padding:8px 10px; text-align:right; border-bottom:1px solid #23262e; white-space:nowrap; }}
  th:nth-child(1), td:nth-child(1), th:nth-child(2), td:nth-child(2), th:nth-child(3), td:nth-child(3) {{ text-align:left; }}
  th {{ color:#9aa0a6; font-weight:600; position:sticky; top:0; background:#0f1115; cursor:pointer; user-select:none; }}
  th:hover {{ color:#e6e6e6; }}
  tbody tr:hover {{ background:#1a1d24; cursor:pointer; }}
  .up {{ color:#ff6b6b; }}
  .down {{ color:#4dabf7; }}
  .ttm-tag {{ color:#6b7280; font-size:10px; border:1px solid #23262e; border-radius:4px; padding:1px 4px; }}
  .table-wrap {{ overflow-x:auto; border:1px solid #23262e; border-radius:10px; }}
  .hint {{ color:#6b7280; font-size:12px; margin:10px 0 0 0; }}
</style>
</head>
<body>
  <a class="back" href="index.html">&larr; 홈</a>
  <h1>이익추정치 상향 트래커</h1>
  <div class="updated">최종 갱신: {updated_at} &middot; 원본 파일 기준일 {src_mtime} &middot; {n_stocks}종목 &middot;
    당해({fy1_year}년)/차년({fy2_year}년)/3년차({fy3_year}년) 영업이익 추정치 - 매일 갱신되는 컨센서스 값 그대로, 회계연도 스위칭 없음</div>

  <div class="filters">
    <label>검색 <input type="text" id="fSearch" placeholder="종목명/코드"></label>
    <label>섹터 <select id="fSector"><option value="">전체</option></select></label>
    <label>기준기간
      <select id="fPeriod">
        <option value="1d">1일</option>
        <option value="1w" selected>1주</option>
        <option value="1m">1개월</option>
      </select>
    </label>
    <label>정렬
      <select id="fSort">
        <option value="fy1_desc">{fy1_year}년 상향률 높은순</option>
        <option value="fy2_desc">{fy2_year}년 상향률 높은순</option>
        <option value="fy1_asc">{fy1_year}년 하향률 큰순</option>
        <option value="fy2_asc">{fy2_year}년 하향률 큰순</option>
        <option value="fy3_desc">{fy3_year}년 상향률 높은순</option>
        <option value="fy3_asc">{fy3_year}년 하향률 큰순</option>
        <option value="growth_desc">{fy1_year}년→{fy2_year}년 성장률 높은순</option>
        <option value="growth_asc">{fy1_year}년→{fy2_year}년 성장률 낮은순</option>
        <option value="growth3_desc">{fy2_year}년→{fy3_year}년 성장률 높은순</option>
        <option value="growth3_asc">{fy2_year}년→{fy3_year}년 성장률 낮은순</option>
        <option value="growth13_desc">{fy1_year}년→{fy3_year}년(2년 합산) 성장률 높은순</option>
        <option value="growth13_asc">{fy1_year}년→{fy3_year}년(2년 합산) 성장률 낮은순</option>
      </select>
    </label>
    <label>시가총액 최소(억원) <input type="number" id="fMktcapMin" step="100"></label>
    <label>다운로드 상위 <input type="number" id="fDownloadN" value="50" min="1" step="10" style="width:60px"> 위까지
      <button id="downloadBtn" type="button">엑셀 다운로드</button>
    </label>
  </div>

  <div class="table-wrap">
  <table>
    <thead><tr>
      <th title="지금 고른 정렬·섹터·시가총액 기준 순위(검색해도 이 순위 그대로)">순위</th><th>종목명</th><th>섹터</th>
      <th>{fy1_year}년&rarr;{fy2_year}년 성장률</th>
      <th>{fy2_year}년&rarr;{fy3_year}년 성장률</th>
      <th title="{fy1_year}년 대비 {fy3_year}년 2년 누적, 괄호는 연평균">{fy1_year}년&rarr;{fy3_year}년 (2년 합산)</th>
      <th>{fy1_year}년 영업이익</th><th>{fy2_year}년 영업이익</th><th>{fy3_year}년 영업이익</th>
      <th data-sort="fy1">{fy1_year}년 상향률</th><th data-sort="fy2">{fy2_year}년 상향률</th><th data-sort="fy3">{fy3_year}년 상향률</th>
      <th>시가총액</th><th>코드</th><th>기준일</th>
    </tr></thead>
    <tbody id="tbody"></tbody>
  </table>
  </div>
  <div class="hint">상향률 = (최신값 / N거래일 전 값 - 1) x 100. 데이터가 그만큼 안 쌓인 종목은 "-"로 표시됩니다.
    <span class="ttm-tag">TTM</span> 표시는 해당 연도 컨센서스 자체가 없어서 최근 12개월 실적(TTM)으로 대신 비교했다는 뜻입니다.
    {fy3_year}년(3년차) 추정치는 {fy3_start}부터 쌓기 시작해서 1주·1개월 상향률은 그만큼 데이터가 쌓인 뒤부터 나옵니다. 3년 뒤라 TTM으로 대신하지 않습니다.
    {fy1_year}년&rarr;{fy2_year}년 성장률은 "지금 시점 컨센서스로 내년이 올해보다 얼마나 좋아질 것으로 보는지"이고, 위 상향률(추정치가 최근 얼마나 바뀌었는지)과는 다른 지표입니다.
    <span class="ttm-tag">흑자전환</span>/<span class="ttm-tag">적자전환</span>/<span class="ttm-tag">적자지속</span> 표시는 두 해 중 하나라도 적자라 단순 비율(%)이 부호 때문에 실제와 반대로 보일 수 있어서(예: 적자→흑자 전환인데 계산상 "-150%"처럼 나옴) 숫자 대신 상태로 표시합니다.</div>

<script>
const ROWS = {rows_json};

function fmtMktcap(won) {{
  if (won === null || won === undefined) return '-';
  const eok = won / 1e8;
  const jo = Math.floor(eok / 10000);
  const rest = Math.round(eok - jo * 10000);
  if (jo > 0) return `${{jo}}조 ${{rest.toLocaleString()}}억`;
  return `${{Math.round(eok).toLocaleString()}}억`;
}}
function fmtOp(v, source) {{
  if (v === null || v === undefined) return '-';
  const txt = fmtMktcap(v * 1000); // 원본 단위: 천원 -> 억 표기 재사용 위해 x1000
  // FY 추정치 자체가 없어서 TTM(최근 12개월 실적)이나 FnGuide 교차검증값으로 대신 비교한
  // 경우 표시(2026-09-07 TTM, 2026-09-14 FnGuide) - 어떤 기준으로 비교했는지 안 가리고
  // 그대로 보여준다.
  if (source === 'TTM') return `${{txt}} <span class="ttm-tag">TTM</span>`;
  if (source === 'FnGuide') return `${{txt}} <span class="ttm-tag">FnGuide</span>`;
  return txt;
}}
function cagr(cum) {{ return (Math.sqrt(1 + cum / 100) - 1) * 100; }}
function fmtPct(v) {{
  if (v === null || v === undefined) return '-';
  const cls = v > 0 ? 'up' : (v < 0 ? 'down' : '');
  const sign = v > 0 ? '+' : '';
  return `<span class="${{cls}}">${{sign}}${{v.toFixed(1)}}%</span>`;
}}

let currentRows = [];   // applyFilters()가 마지막으로 그린 행 순서 그대로(현재 정렬/필터 반영) - 다운로드가 이걸 그대로 씀
let currentFy1Key = 'fy1_1w', currentFy2Key = 'fy2_1w', currentFy3Key = 'fy3_1w';

function applyFilters() {{
  const search = document.getElementById('fSearch').value.trim().toLowerCase();
  const sector = document.getElementById('fSector').value;
  const period = document.getElementById('fPeriod').value;
  const sort = document.getElementById('fSort').value;
  const mktcapMin = parseFloat(document.getElementById('fMktcapMin').value);

  // 순위는 섹터·시가총액 필터와 정렬 기준으로 매기고, 검색은 그 뒤에 걸러서
  // 종목을 검색해도 "현재 기준 몇 등"이 그대로 보이게 한다(2026-12-15 사용자 요청).
  let rows = ROWS.filter(r => {{
    if (sector && r.sector !== sector) return false;
    if (!isNaN(mktcapMin) && (r.mktcap === null || r.mktcap / 1e8 < mktcapMin)) return false;
    return true;
  }});

  const fy1key = 'fy1_' + period, fy2key = 'fy2_' + period, fy3key = 'fy3_' + period;
  const [sortField, dir] = sort.split('_');
  const sortKey = sortField === 'fy1' ? fy1key : sortField === 'fy2' ? fy2key : sortField === 'fy3' ? fy3key
    : sortField === 'growth3' ? 'fy3_vs_fy2_growth' : sortField === 'growth13' ? 'fy3_vs_fy1_growth' : 'fy2_vs_fy1_growth';
  rows.sort((a, b) => {{
    const av = a[sortKey], bv = b[sortKey];
    if (av === null && bv === null) return 0;
    if (av === null) return 1;
    if (bv === null) return -1;
    return (av - bv) * (dir === 'desc' ? -1 : 1);
  }});
  let rank = 0;
  rows.forEach(r => {{ r._rank = (r[sortKey] === null || r[sortKey] === undefined) ? null : ++rank; }});
  if (search) rows = rows.filter(r => r.name.toLowerCase().includes(search) || r.code.toLowerCase().includes(search));

  currentRows = rows;
  currentFy1Key = fy1key;
  currentFy2Key = fy2key;
  currentFy3Key = fy3key;

  const tbody = document.getElementById('tbody');
  tbody.innerHTML = rows.map(r => `
    <tr>
      <td class="rank">${{r._rank ?? '-'}}</td>
      <td>${{r.name}}</td>
      <td>${{r.sector ?? '-'}}</td>
      <td>${{r.fy2_vs_fy1_growth_label ? `<span class="ttm-tag">${{r.fy2_vs_fy1_growth_label}}</span>` : fmtPct(r.fy2_vs_fy1_growth)}}${{r.growth_mixed_ttm && (r.fy2_vs_fy1_growth !== null || r.fy2_vs_fy1_growth_label) ? ' <span class="ttm-tag">TTM포함</span>' : ''}}</td>
      <td>${{r.fy3_vs_fy2_growth_label ? `<span class="ttm-tag">${{r.fy3_vs_fy2_growth_label}}</span>` : fmtPct(r.fy3_vs_fy2_growth)}}${{r.growth3_mixed_ttm && (r.fy3_vs_fy2_growth !== null || r.fy3_vs_fy2_growth_label) ? ' <span class="ttm-tag">TTM포함</span>' : ''}}</td>
      <td>${{r.fy3_vs_fy1_growth_label ? `<span class="ttm-tag">${{r.fy3_vs_fy1_growth_label}}</span>` : fmtPct(r.fy3_vs_fy1_growth) + (r.fy3_vs_fy1_growth !== null ? ` <span style="color:#6b7280">(연 ${{cagr(r.fy3_vs_fy1_growth).toFixed(1)}}%)</span>` : '')}}${{r.growth13_mixed_ttm && (r.fy3_vs_fy1_growth !== null || r.fy3_vs_fy1_growth_label) ? ' <span class="ttm-tag">TTM포함</span>' : ''}}</td>
      <td>${{fmtOp(r.fy1, r.fy1_source)}}</td>
      <td>${{fmtOp(r.fy2, r.fy2_source)}}</td>
      <td>${{fmtOp(r.fy3, r.fy3_source)}}</td>
      <td>${{fmtPct(r[fy1key])}}</td>
      <td>${{fmtPct(r[fy2key])}}</td>
      <td>${{fmtPct(r[fy3key])}}</td>
      <td>${{fmtMktcap(r.mktcap)}}</td>
      <td>${{r.code}}</td>
      <td>${{r.latest_date}}</td>
    </tr>
  `).join('');
}}

// 현재 화면에 나온(검색·섹터·시가총액 필터 + 정렬) 순서 그대로 상위 N개를 엑셀로 다운로드.
// "다운로드"라는 버튼 클릭이 명시적 사용자 액션이라 브라우저가 막지 않는다.
function downloadExcel() {{
  const n = parseInt(document.getElementById('fDownloadN').value, 10) || currentRows.length;
  const slice = currentRows.slice(0, n);
  const fy1Label = "{fy1_year}년 추정치", fy2Label = "{fy2_year}년 추정치", fy3Label = "{fy3_year}년 추정치";
  const data = slice.map((r, i) => ({{
    "순위": r._rank,
    "종목명": r.name,
    "섹터": r.sector ?? "",
    "{fy1_year}년→{fy2_year}년 성장률(%)": r.fy2_vs_fy1_growth_label ?? r.fy2_vs_fy1_growth,
    "{fy2_year}년→{fy3_year}년 성장률(%)": r.fy3_vs_fy2_growth_label ?? r.fy3_vs_fy2_growth,
    "{fy1_year}년→{fy3_year}년 2년 합산 성장률(%)": r.fy3_vs_fy1_growth_label ?? r.fy3_vs_fy1_growth,
    "{fy1_year}년→{fy3_year}년 연평균 성장률(%)": r.fy3_vs_fy1_growth !== null ? Math.round(cagr(r.fy3_vs_fy1_growth) * 10) / 10 : null,
    // r.fy1/r.fy2 원본 단위는 천원(Local thou) - 억원 환산은 x1000(원 변환) / 1e8 = /1e5
    [fy1Label + "(억원)"]: r.fy1 !== null ? Math.round(r.fy1 / 1e5) : null,
    [fy1Label + " 소스"]: r.fy1_source,
    [fy2Label + "(억원)"]: r.fy2 !== null ? Math.round(r.fy2 / 1e5) : null,
    [fy2Label + " 소스"]: r.fy2_source,
    [fy3Label + "(억원)"]: r.fy3 !== null ? Math.round(r.fy3 / 1e5) : null,
    [fy3Label + " 소스"]: r.fy3_source,
    ["선택기간 " + fy1Label.replace("추정치","") + "상향률(%)"]: r[currentFy1Key],
    ["선택기간 " + fy2Label.replace("추정치","") + "상향률(%)"]: r[currentFy2Key],
    ["선택기간 " + fy3Label.replace("추정치","") + "상향률(%)"]: r[currentFy3Key],
    "시가총액(억원)": r.mktcap !== null ? Math.round(r.mktcap / 1e8) : null,
    "코드": r.code,
    "기준일": r.latest_date,
  }}));
  const ws = XLSX.utils.json_to_sheet(data);
  const wb = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(wb, ws, "이익추정치상향");
  XLSX.writeFile(wb, `이익추정치상향_상위${{n}}_{fy1_year}_{fy3_year}.xlsx`);
}}
document.getElementById('downloadBtn').addEventListener('click', downloadExcel);

const sectorSelect = document.getElementById('fSector');
[...new Set(ROWS.map(r => r.sector).filter(Boolean))].sort().forEach(s => {{
  const opt = document.createElement('option');
  opt.value = s; opt.textContent = s;
  sectorSelect.appendChild(opt);
}});

['fSearch', 'fSector', 'fPeriod', 'fSort', 'fMktcapMin'].forEach(id => {{
  document.getElementById(id).addEventListener('input', applyFilters);
  document.getElementById(id).addEventListener('change', applyFilters);
}});

applyFilters();
</script>
</body>
</html>
"""


def main():
    wb_path = find_workbook()
    if not wb_path:
        print("data/manual/ 에 '기업 밴드' 워크북이 없습니다.")
        return

    print(f"워크북 로드 중: {wb_path}")
    wb = load_band_workbook()   # 본 파일 + 갱신용 파일 합친 것(2026-10-23)

    all_results = {}
    for sn in wb.sheetnames:
        print(f"처리 중: {sn} ...")
        results = process_sheet(wb[sn])
        for code, data in results.items():
            if code not in all_results:
                all_results[code] = data
        print(f"  {len(results)}개 종목(신형 NFY1/NFY2 보유) 처리")

    print(f"\n총 {len(all_results)}개 종목")

    naver_sector_map = load_naver_sector_map()
    sector_map = load_sector_map()
    print(f"네이버 업종 매핑 {len(naver_sector_map)}종목, 큐레이션 섹터 매핑 {len(sector_map)}종목 로드됨")

    # FnGuide(Naver WiseReport) 컨센서스 교차검증 - 엑셀에 FY1/FY2가 아예 없는 종목을
    # TTM으로 바로 넘기기 전에 먼저 시도한다(2026-09-14, OP밴드 v1에 있던 걸 포팅).
    fnguide_map = load_fnguide_map()
    print(f"FnGuide 보정 데이터 {len(fnguide_map)}종목 로드됨" if fnguide_map
          else "FnGuide 데이터 없음(fetch_op_band_consensus.py 미실행) - TTM 폴백만 사용")

    rows = []
    for code, data in all_results.items():
        row = build_summary_row(code, data, sector_map, naver_sector_map, fnguide_map)
        if row is not None:
            rows.append(row)

    # 커버리지가 끊긴(최신값이 오래된) 종목은 뺀다 - 예전 값끼리 비교하면 "몇 년 전 대비
    # +5000%" 같은 의미 없는 상향률이 나온다(2026-09-07 확인). 전체에서 가장 최근 기준일을
    # 가진 종목들만 남긴다 - 매일 갱신되는 파일이라 살아있는 커버리지는 다 같은 날짜여야 함.
    latest_overall = max((r["latest_date"] for r in rows), default=None)
    before = len(rows)
    rows = [r for r in rows if r["latest_date"] == latest_overall]
    print(f"결과 {before}종목 중 최신 기준일({latest_overall}) 종목만 유지: {len(rows)}종목 "
          f"(커버리지 끊긴 {before - len(rows)}종목 제외)")

    # NFY1은 "그 날짜가 속한 연도", NFY2는 "다음 연도"로 확인됨(2026-09-03) - 데이터의 실제
    # 최신 기준일에서 연도를 뽑아온다(빌드 실행 시각이 아니라 데이터 기준일 기준이어야 연말/
    # 연초 경계에서도 어긋나지 않음).
    fy1_year = int(latest_overall[:4]) if latest_overall else datetime.now().year
    fy2_year = fy1_year + 1
    fy3_year = fy1_year + 2
    # 3년차 추정치가 처음 들어온 날(화면 안내용)
    fy3_start = min((d for data in all_results.values() for d, v in zip(data["dates"], data.get("fy3", [])) if v is not None), default="-")

    src_mtime = datetime.fromtimestamp(os.path.getmtime(wb_path)).strftime("%Y-%m-%d %H:%M")
    html = TEMPLATE.format(
        updated_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
        src_mtime=src_mtime,
        n_stocks=len(rows),
        fy1_year=fy1_year,
        fy2_year=fy2_year,
        fy3_year=fy3_year,
        fy3_start=fy3_start,
        rows_json=json.dumps(rows, ensure_ascii=False),
    )
    os.makedirs(DOCS_DIR, exist_ok=True)
    # 추정치×볼린저 선별 페이지(build_bb_pick.py)가 쓰는 행 데이터(2026-12-15)
    with open(os.path.join(os.path.dirname(OUT_PATH), "..", "data", "screening", "estimate_revision_rows.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"저장 완료: {OUT_PATH}")


if __name__ == "__main__":
    main()
