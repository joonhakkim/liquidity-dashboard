"""
추세선(Finviz식) 페이지(docs/trendlines.html) - 2026-12-04 사용자 요청("핀비즈는 빌드 따로 만들어줘, 볼린저밴드 따로 이거 따로").

Finviz 차트의 자동 추세선(TA 모드)을 사용자가 준 사진 9장(KO·AAPL·BE·MSFT·SNSK·IONQ·NVDA 등)으로 보고 추정한 규칙
(Finviz는 알고리즘을 공개하지 않음 - 아래는 추정):
- 최근 WIN(180)봉, 고가·저가 기준 피벗(앞뒤 PIV(4)봉보다 높은 고가 / 낮은 저가, 마지막 2봉까지 허용).
- 후보선 = 피벗 두 개(간격 8봉 이상, 둘째 점은 최근 120봉 안)를 이은 선 중 두 점 사이 봉이 선을 뚫지 않는 것(허용 0.3%).
- 점수 = 선 근처(±1.5%)에 닿는 피벗 수 x 1000 + 길이 + 최근성. 저항·지지 각각 최고 1개만(2026-12-04 사용자 "최대 2개 선, 하나의 박스").
- 깨져도 오늘까지 연장(MSFT 지지선 이탈, IONQ 저항 돌파 사례). 기울기가 거의 없으면(180봉 동안 3% 미만) 수평선(NVDA 이중 천장).
- 같은 가격대(±1.5%)에 3번 이상(5봉 이상 간격, 30봉 이상 걸쳐) 닿은 곳은 따로 가로선(KO 85, MSFT 360).
- 모양 이름: 저항·지지 대표선 기울기(끝점 기준 하루 %, ±0.03% 밖이면 기울어짐)로 채널/쐐기/삼각형/박스권.
봉: KRX 시가·고가·저가(fetch_ohlc_prices.py, 최근 약 1년). 그 밖(장중 잠정·시총 이어붙인 날)은 전일 종가를 시가로 본 근사 봉.
가격·분할 보정·섹터·시총은 종목 볼린저 밴드 페이지(build_bollinger_stocks.load_panel)와 같고, 종목 상세 json도 그 페이지 것
(docs/bollinger_stock_data)을 같이 쓴다(저장소 용량 때문에 따로 만들지 않음).
파이프라인: run_pipeline.py·밴드 갱신 체인·장중 잠정(live_beat_days.py 10시·13시)에서 build_bollinger_stocks 다음.
"""
import json
import os
import sys
from datetime import datetime

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
from build_bollinger_stocks import assign_sectors, load_caps, load_ohlc, load_panel, rnd  # noqa: E402

BASE_DIR = os.path.join(os.path.dirname(__file__), "..")
OUT_PATH = os.path.join(BASE_DIR, "docs", "trendlines.html")
WIN, PIV, GAP, RECENT = 180, 4, 8, 120
TOL_V, TOL_T, FLAT, SLOPE_F = 0.003, 0.015, 0.03, 0.03


def pivots(A, s0, end, hi):
    out = []
    for i in range(s0, end + 1):
        v = A[i]
        if not np.isfinite(v):
            continue
        r = min(PIV, end - i)
        if r < 2:
            continue
        left, right = A[max(s0, i - PIV):i], A[i + 1:i + r + 1]
        left, right = left[np.isfinite(left)], right[np.isfinite(right)]
        if hi:
            ok = not (right > v).any() and not (left >= v).any()
        else:
            ok = not (right < v).any() and not (left <= v).any()
        if ok:
            out.append(i)
    return np.array(out, dtype=int)


def fit(P, A, hi, s0, end, C):
    cand = []
    for x in range(len(P)):
        a = P[x]
        for z in range(x + 1, len(P)):
            b = P[z]
            if b - a < GAP or b < end - RECENT:
                continue
            sl = (A[b] - A[a]) / (b - a)
            if A[a] + sl * (end - a) <= 0:
                continue
            seg = A[a + 1:b]
            y = A[a] + sl * np.arange(1, b - a)
            m = np.isfinite(seg)
            if (seg[m] > y[m] * (1 + TOL_V)).any() if hi else (seg[m] < y[m] * (1 - TOL_V)).any():
                continue
            k = P[P >= a]
            yk = A[a] + sl * (k - a)
            tc = int((np.abs(A[k] - yk) / yk <= TOL_T).sum())
            # 박스용: 둘째 점 뒤 ~ 3봉 전까지 종가가 선을 2% 넘게 뚫었으면 '깨진 선'(최근 3봉 돌파·이탈은 허용)
            tp = np.arange(b + 1, end - 2)
            brk = False
            if len(tp):
                cp, yp = C[tp], A[a] + sl * (tp - a)
                m2 = np.isfinite(cp)
                brk = bool((cp[m2] > yp[m2] * 1.02).any() if hi else (cp[m2] < yp[m2] * 0.98).any())
            cand.append({"a": int(a), "b": int(b), "y0": float(A[a]), "sl": float(sl), "tc": tc, "hi": hi, "brk": brk,
                         "sc": tc * 1000 + (b - a) + (b - s0) * 0.5})
    if not cand:
        return []
    # 지금 가격을 감싸는(안 깨진) 선 우선 - 사용자 "하나의 박스"(2026-12-04, SK하이닉스처럼 크게 깨진 지지선이 남던 문제)
    cand.sort(key=lambda c: (c["brk"], -c["sc"]))
    f = cand[0]
    # 2026-12-04 사용자 "최대한 2개의 선만, 하나의 박스를 만드는 거지" -> 저항 1개 + 지지 1개만(보조선은 안 씀)
    return [f]


def yv(ln, t):
    return ln["y0"] + ln["sl"] * (t - ln["a"])


def analyze(H, L, C, end):
    s0 = max(0, end - WIN + 1)
    PH, PL = pivots(H, s0, end, True), pivots(L, s0, end, False)
    lines = fit(PH, H, True, s0, end, C) + fit(PL, L, False, s0, end, C)
    for ln in lines:
        if abs(ln["sl"] * (end - ln["a"])) / ln["y0"] < FLAT:
            ln["y0"] = (ln["y0"] + ln["y0"] + ln["sl"] * (ln["b"] - ln["a"])) / 2
            ln["sl"], ln["flat"] = 0.0, True
    cur = C[end]
    allp = [(i, H[i]) for i in PH] + [(i, L[i]) for i in PL]
    hz = None
    for _, p in allp:
        near = [(j, q) for j, q in allp if abs(q - p) / p <= TOL_T]
        ix = sorted(j for j, _ in near)
        cnt, last = 0, -99
        for j in ix:
            if j - last >= 5:
                cnt, last = cnt + 1, j
        if cnt >= 3 and ix[-1] - ix[0] >= 30:
            lvl = sum(q for _, q in near) / len(near)
            sc = cnt * 1000 - abs(lvl - cur) / cur * 100
            if hz is None or sc > hz["sc"]:
                hz = {"lvl": lvl, "sc": sc, "cnt": cnt}
    R = next((ln for ln in lines if ln["hi"]), None)
    S = next((ln for ln in lines if not ln["hi"]), None)
    rel = lambda ln: ln["sl"] / yv(ln, end) * 100 if ln else None  # noqa: E731
    rr, ss = rel(R), rel(S)
    pat = ""
    if R and S:
        ru, rd, su, sd = rr > SLOPE_F, rr < -SLOPE_F, ss > SLOPE_F, ss < -SLOPE_F
        if ru and su:
            pat = "상승 쐐기" if rr < ss * 0.6 else "상승 확장" if rr > ss * 1.6 else "상승 채널"
        elif rd and sd:
            pat = "하락 채널" if rr * 1.6 < ss < rr * 0.6 else "하락 쐐기" if rr < ss else "하락 확장"
        elif not ru and not rd and su:
            pat = "상승 삼각형"
        elif rd and not su and not sd:
            pat = "하락 삼각형"
        elif rd and su:
            pat = "대칭 삼각형"
        elif not ru and not rd and not su and not sd:
            pat = "박스권"
        else:                       # 위가 오르거나 아래가 내리며 벌어지는 나머지 경우
            pat = "확장"
    elif R:
        pat = "저항선만"
    elif S:
        pat = "지지선만"

    def cross(ln, up):
        # 최근 10봉 안에서 종가가 선을 위로(저항) / 아래로(지지) 뚫은 날이 며칠 전인지
        for t in range(end, max(ln["a"], end - 9), -1):
            y1, y0 = yv(ln, t), yv(ln, t - 1)
            if not (np.isfinite(C[t]) and np.isfinite(C[t - 1])):
                continue
            if (C[t] > y1 and C[t - 1] <= y0) if up else (C[t] < y1 and C[t - 1] >= y0):
                return end - t
        return -1

    out = {"pat": pat, "s0": s0, "ln": [[ln["a"], round(ln["y0"], 4), round(ln["sl"], 6), "f" if ln.get("flat") else ("r" if ln["hi"] else "s"),
                                         ln["tc"]] for ln in lines]}
    if R:
        y = yv(R, end)
        out.update(rd=round((y / cur - 1) * 100, 1), rt=R["tc"], rx=cross(R, True), rb=1 if cur > y else 0)
    if S:
        y = yv(S, end)
        out.update(sd=round((y / cur - 1) * 100, 1), stc=S["tc"], sx=cross(S, False), sb=1 if cur < y else 0)
    if hz:
        out.update(hz=round(hz["lvl"], 2), hc=hz["cnt"], hd=round((hz["lvl"] / cur - 1) * 100, 1))
    return out


def main(live=None):
    P = load_panel(live)
    wide, meta, fac, dates, live_on = P["wide"], P["meta"], P["fac"], P["dates"], P["live_on"]
    codes = list(wide.columns)
    ohlc = load_ohlc(wide.index, wide.columns, fac)
    sectors, _ = assign_sectors(meta)
    caps = load_caps(codes)
    Cw = wide.values
    Ow = ohlc["o"].values if ohlc else np.full(Cw.shape, np.nan)
    Hw = ohlc["h"].values if ohlc else np.full(Cw.shape, np.nan)
    Lw = ohlc["l"].values if ohlc else np.full(Cw.shape, np.nan)
    end = len(wide) - 1
    rows = []
    for j, c in enumerate(codes):
        C = Cw[:, j]
        if np.isfinite(C[max(0, end - 59):end + 1]).sum() < 60:
            continue
        if np.nanstd(C[end - 19:end + 1]) == 0:      # 거래정지 등 20일 내내 가격이 그대로인 종목
            continue
        prev = np.concatenate([[np.nan], C[:-1]])
        o = np.where(np.isfinite(Ow[:, j]), Ow[:, j], np.where(np.isfinite(prev), prev, C))
        H = np.where(np.isfinite(Hw[:, j]), np.fmax(Hw[:, j], np.fmax(o, C)), np.fmax(o, C))
        L = np.where(np.isfinite(Lw[:, j]), np.fmin(Lw[:, j], np.fmin(o, C)), np.fmin(o, C))
        H[~np.isfinite(C)] = np.nan
        L[~np.isfinite(C)] = np.nan
        a = analyze(H, L, C, end)
        sec, src = sectors.get(c, ("미분류", ""))
        x = C
        rows.append({"c": c, "n": meta.at[c, "name"], "m": "P" if meta.at[c, "market"] == "KOSPI" else "Q", "s": sec,
                     "u": 1 if src == "U" else 0, "cap": caps.get(c), "px": rnd(x[-1]),
                     "d1": None if not np.isfinite(x[-2]) else round((x[-1] / x[-2] - 1) * 100, 2),
                     "d20": None if not np.isfinite(x[-21]) else round((x[-1] / x[-21] - 1) * 100, 1), **a})
    label = dates[-1] + (f" 장중 잠정 {live['ts']}" if live_on else "")
    out = {"asof": dates[-1], "ver": dates[-1] + (live["ts"].replace(":", "") if live_on else "c"), "live": live_on,
           "dates": dates, "rows": rows}
    html = (TEMPLATE.replace("__UPDATED__", datetime.now().strftime("%Y-%m-%d %H:%M")).replace("__ASOF__", label)
            .replace("__DATA__", json.dumps(out, ensure_ascii=False, separators=(",", ":"))))
    with open(OUT_PATH, "w", encoding="utf-8") as fh:
        fh.write(html)
    from collections import Counter
    pc = Counter(r["pat"] for r in rows)
    print(f"종목 {len(rows)}개 기준일 {label} | " + ", ".join(f"{k or '없음'} {v}" for k, v in pc.most_common()) +
          f" | 저항 돌파(5일) {sum(1 for r in rows if 0 <= r.get('rx', -1) < 5)}, 지지 이탈(5일) {sum(1 for r in rows if 0 <= r.get('sx', -1) < 5)}"
          f" | 저장 완료: {OUT_PATH} ({len(html) // 1024}KB)")


TEMPLATE = r"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>자동 추세선</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<style>
  body { font-family: -apple-system, "Malgun Gothic", sans-serif; background:#0f1115; color:#e6e6e6; margin:0; padding:24px; }
  a.back { color:#4dabf7; font-size:13px; text-decoration:none; }
  h1 { font-size:20px; margin:8px 0 4px 0; }
  .updated { color:#9aa0a6; font-size:13px; margin-bottom:14px; }
  .ctl { display:flex; gap:10px; flex-wrap:wrap; align-items:center; font-size:12px; color:#c9ccd1; margin-bottom:12px; }
  .ctl select, .ctl input { background:#0f1115; color:#e6e6e6; border:1px solid #2a2e37; border-radius:6px; padding:5px 7px; font-family:inherit; font-size:12px; }
  .ctl input[type=search] { width:170px; }
  .seg { display:flex; flex-wrap:wrap; gap:4px; }
  .seg button { background:#1a1d24; border:1px solid #2a2e37; color:#c9ccd1; padding:5px 11px; border-radius:999px; cursor:pointer; font-size:12px; font-family:inherit; }
  .seg button.active { background:#4dabf7; color:#0f1115; border-color:#4dabf7; font-weight:bold; }
  .cards { display:grid; grid-template-columns:repeat(auto-fit, minmax(150px, 1fr)); gap:12px; margin-bottom:14px; }
  .card { background:#1a1d24; border:1px solid #23262e; border-radius:12px; padding:12px 14px; font-size:12px; color:#9aa0a6; cursor:pointer; }
  .card:hover { border-color:#4dabf7; } .card.on { border-color:#4dabf7; }
  .card .val { font-size:20px; font-weight:700; color:#e6e6e6; margin:4px 0; }
  .box { background:#12151b; border:1px solid #23262e; border-radius:12px; padding:14px 16px; margin-bottom:16px; }
  .desc { font-size:12px; color:#9aa0a6; margin-bottom:8px; line-height:1.6; }
  table { border-collapse:collapse; width:100%; font-size:12px; }
  th, td { padding:5px 7px; border-bottom:1px solid #23262e; text-align:right; white-space:nowrap; }
  th:nth-child(-n+3), td:nth-child(-n+3) { text-align:left; }
  th { color:#9aa0a6; font-weight:normal; cursor:pointer; position:sticky; top:0; background:#12151b; z-index:1; } th.sorted { color:#4dabf7; }
  tr.st { cursor:pointer; } tr.st:hover { background:#1a1f28; }
  .pos { color:#ff8787; } .neg { color:#74a7ff; } .sub { color:#7c828b; }
  .tag { display:inline-block; padding:1px 7px; border-radius:999px; font-size:11px; background:#2a2e37; color:#c9ccd1; }
  .tu { background:#5c2b2b; color:#ffc9c9; } .td { background:#1f3256; color:#c5d8ff; } .tb { background:#c92a2a; color:#fff; } .tx { background:#1c5bd6; color:#fff; }
  .tblwrap { overflow:auto; max-height:70vh; }
  .more { margin-top:8px; text-align:center; } .more button { background:#1a1d24; border:1px solid #2a2e37; color:#c9ccd1; padding:6px 16px; border-radius:8px; cursor:pointer; }
  .note { font-size:12px; color:#9aa0a6; line-height:1.75; background:#1a1d24; border-radius:10px; padding:12px 16px; } .note b { color:#ffa94d; }
  #overlay { display:none; position:fixed; inset:0; background:#000b; z-index:10; overflow:auto; }
  #overlay.open { display:block; }
  #panel { background:#12151b; border:1px solid #2a2e37; border-radius:12px; max-width:1150px; margin:24px auto; padding:16px 18px; }
  #panel h2 { font-size:17px; margin:0 0 4px 0; } #panel .info { font-size:12px; color:#9aa0a6; margin-bottom:8px; line-height:1.6; }
  .phead { display:flex; justify-content:space-between; align-items:flex-start; gap:10px; flex-wrap:wrap; }
  .pbtn button { background:#2a2e37; color:#e6e6e6; border:0; border-radius:6px; padding:6px 12px; cursor:pointer; margin-left:4px; font-family:inherit; }
  .cw { position:relative; height:440px; margin-bottom:6px; } .cw.s { height:90px; }
  .legend { font-size:11px; color:#9aa0a6; margin:0 0 8px 0; } .legend span { margin-right:12px; }
  @media (max-width: 640px) { body { padding:16px; } .cw { height:300px; } #panel { margin:0; border-radius:0; } .ctl input[type=search] { width:120px; } }
</style>
</head>
<body>
<a class="back" href="index.html">&larr; 홈</a>
<h1>자동 추세선 (Finviz식)</h1>
<div class="updated">기준일 __ASOF__ · 갱신 __UPDATED__ · 최근 180봉 고가·저가로 저항·지지 추세선을 자동으로 긋고 모양(채널·쐐기·삼각형)을 분류</div>

<div class="cards" id="cards"></div>

<div class="box">
  <div class="ctl">
    <input type="search" id="q" placeholder="종목명·코드 검색">
    <select id="mkt"><option value="">전체 시장</option><option value="P">코스피</option><option value="Q">코스닥</option></select>
    <select id="cap"><option value="0">시총 전체</option><option value="500">500억 이상</option><option value="1000">1,000억 이상</option>
      <option value="2000" selected>2,000억 이상</option><option value="5000">5,000억 이상</option><option value="10000">1조 이상</option></select>
    <select id="sec"><option value="">전체 섹터</option></select>
    <select id="pat"><option value="">모든 모양</option></select>
  </div>
  <div class="ctl"><div class="seg" id="stf"></div></div>
  <div class="desc" id="cnt"></div>
  <div class="tblwrap"><table id="tbl"></table></div>
  <div class="more" id="more"></div>
</div>

<div class="note">
  <b>어떻게 긋나</b> · Finviz 차트의 자동 추세선을 사진 9장(KO·AAPL·BE·MSFT·SNSK·IONQ·NVDA 등)으로 보고 추정한 규칙입니다(Finviz 원본 로직은 비공개라 똑같지는 않음).
  최근 180봉에서 앞뒤 4봉보다 높은 고가(낮은 저가)를 고점(저점)으로 잡고, 두 점을 이은 선 중 그 사이 봉이 선을 뚫지 않으면서 <b>가장 많은 고점(저점)에 닿는(±1.5%) 선</b>을 고릅니다.
  <b>선은 저항 1개 + 지지 1개만</b> 그려 하나의 박스(채널·쐐기·삼각형)로 봅니다(Finviz는 보조선을 더 긋기도 하지만 사용자 요청으로 2개만). 갱신 때마다 다시 고르고, 지금 가격을 감싸는 선(둘째 점 이후 종가가 2% 넘게 뚫지 않은 선, 최근 3봉 돌파·이탈은 허용)을 우선합니다. 그런 선이 없을 때만 깨진 선을 그립니다.
  거의 평평한 선은 회색 수평선(이중 천장·바닥). 같은 가격대에 3번 이상 닿은 곳은 차트엔 안 그리고 표의 '가격대까지%'로만 보여줍니다.<br>
  <b>모양</b> = 저항·지지 대표선의 기울기로: 둘 다 오르고 평행 = 상승 채널, 둘 다 오르며 좁혀짐 = 상승 쐐기, 저항 수평 + 지지 상승 = 상승 삼각형, 저항 하락 + 지지 상승 = 대칭 삼각형, 둘 다 수평 = 박스권 등.
  <b>저항선까지·지지선까지</b> = 오늘 그 선 높이가 지금 가격보다 몇 % 위·아래인지(저항선까지가 음수면 이미 위로 돌파, 지지선까지가 양수면 아래로 이탈). <b>닿음</b> = 그 선에 닿은 고점(저점) 수.
  <b>최근 신호</b> = 최근 10봉 안에 종가가 저항선을 위로 뚫은 날 / 지지선을 아래로 뚫은 날이 며칠 전인지(0 = 오늘).<br>
  봉은 KRX 시가·고가·저가(최근 약 1년). 장중(10시·13시) 잠정·시총으로 이어 붙인 날은 시고저가 없어 전일 종가를 시가로 본 빈 몸통으로 근사합니다. 볼린저 밴드는 '종목 볼린저 밴드' 페이지에 따로 있습니다.
</div>

<div id="overlay"><div id="panel">
  <div class="phead">
    <div><h2 id="pt"></h2><div class="info" id="pi"></div></div>
    <div class="pbtn"><button id="prev">← 이전</button><button id="next">다음 →</button><button id="cls">닫기</button></div>
  </div>
  <div class="ctl"><div class="seg" id="per"></div><label><input type="checkbox" id="ma" checked> 이동평균 20·50·200</label></div>
  <div class="legend"><span style="color:#da77f2">━ 저항 추세선</span><span style="color:#3bc9db">━ 지지 추세선</span><span style="color:#adb5bd">━ 수평(같은 높이 고점·저점)</span><span style="color:#e599f7">─ 20일</span><span style="color:#ffa94d">─ 50일</span><span style="color:#a9a37a">─ 200일</span></div>
  <div class="cw"><canvas id="c1"></canvas></div>
</div></div>

<script>
const D = __DATA__;
const $ = id => document.getElementById(id);
const FILTERS = [['all','전체'],['rx','저항선 돌파(5일 내)'],['rnear','저항선 근접(3% 이내)'],['snear','지지선 근접(3% 이내)'],['sx','지지선 이탈(5일 내)'],['rb','저항선 위'],['sb','지지선 아래'],['hz','가격대 근접(3% 이내)']];
let flt = 'all', sortK = 'cap', sortDir = -1, shown = 300, LIST = [], patSel = '';
const fmt = (v, d=1) => v==null ? '-' : v.toLocaleString(undefined,{minimumFractionDigits:d, maximumFractionDigits:d});
const pc = (v, d=1) => v==null ? '<span class="sub">-</span>' : `<span class="${v>0?'pos':v<0?'neg':''}">${v>0?'+':''}${fmt(v,d)}</span>`;
const PATC = {'상승 채널':'tu','상승 쐐기':'tu','상승 삼각형':'tu','상승 확장':'tu','하락 채널':'td','하락 쐐기':'td','하락 삼각형':'td','하락 확장':'td'};
const patTag = p => p ? `<span class="tag ${PATC[p]||''}">${p}</span>` : '<span class="sub">-</span>';

[...new Set(D.rows.map(r => r.s))].sort((a,b)=>a.localeCompare(b,'ko')).forEach(s => { const o = document.createElement('option'); o.value = o.textContent = s; $('sec').appendChild(o); });
const PATS = ['상승 채널','상승 쐐기','상승 삼각형','박스권','대칭 삼각형','하락 삼각형','하락 쐐기','하락 채널','상승 확장','하락 확장','확장','저항선만','지지선만'];
PATS.forEach(p => { const o = document.createElement('option'); o.value = o.textContent = p; $('pat').appendChild(o); });
FILTERS.forEach(([k,l]) => { const b = document.createElement('button'); b.textContent = l; b.dataset.k = k; if (k===flt) b.className='active';
  b.onclick = () => { flt = k; document.querySelectorAll('#stf button').forEach(x=>x.classList.toggle('active', x.dataset.k===k)); shown = 300; render(); }; $('stf').appendChild(b); });

function base() {
  const q = $('q').value.trim(), mkt = $('mkt').value, minCap = +$('cap').value, sec = $('sec').value;
  return D.rows.filter(r => (!mkt || r.m===mkt) && (minCap<=0 || (r.cap!=null && r.cap>=minCap)) && (!sec || r.s===sec) && (!q || r.n.includes(q) || r.c.includes(q)));
}
function pass(r) {
  if ($('pat').value && r.pat !== $('pat').value) return false;
  switch (flt) {
    case 'rx': return r.rx!=null && r.rx>=0 && r.rx<5; case 'sx': return r.sx!=null && r.sx>=0 && r.sx<5;
    case 'rnear': return r.rd!=null && r.rd>=0 && r.rd<=3; case 'snear': return r.sd!=null && r.sd<=0 && r.sd>=-3;
    case 'rb': return r.rb===1; case 'sb': return r.sb===1; case 'hz': return r.hd!=null && Math.abs(r.hd)<=3; default: return true;
  }
}
function cards(B) {
  const c = f => B.filter(f).length;
  const items = [['상승 채널'],['상승 쐐기'],['상승 삼각형'],['박스권'],['대칭 삼각형'],['하락 삼각형'],['하락 쐐기'],['하락 채널']].map(([p]) => [p, c(r => r.pat===p)]);
  $('cards').innerHTML = items.map(([p,v]) => `<div class="card ${$('pat').value===p?'on':''}" data-p="${p}">${p}<div class="val">${v.toLocaleString()}</div>${(v/(B.length||1)*100).toFixed(1)}%</div>`).join('')
    + `<div class="card" data-f="rx">저항선 돌파(5일 내)<div class="val">${c(r=>r.rx!=null&&r.rx>=0&&r.rx<5)}</div>종가가 저항 추세선 위로</div>`
    + `<div class="card" data-f="sx">지지선 이탈(5일 내)<div class="val">${c(r=>r.sx!=null&&r.sx>=0&&r.sx<5)}</div>종가가 지지 추세선 아래로</div>`;
  document.querySelectorAll('#cards .card[data-p]').forEach(el => el.onclick = () => { $('pat').value = $('pat').value===el.dataset.p ? '' : el.dataset.p; shown = 300; render(); });
  document.querySelectorAll('#cards .card[data-f]').forEach(el => el.onclick = () => document.querySelector(`#stf button[data-k="${el.dataset.f}"]`).click());
}
const COLS = [['n','종목'],['s','섹터'],['m','시장'],['cap','시총(억)'],['px','종가'],['d1','1일%'],['d20','20일%'],['pat','모양'],['rd','저항선까지%'],['rt','저항 닿음'],
              ['sd','지지선까지%'],['stc','지지 닿음'],['sig','최근 신호'],['hd','가격대까지%']];
const sig = r => { const a = []; if (r.rx!=null && r.rx>=0) a.push(`<span class="tag tb">저항 돌파 ${r.rx===0?'오늘':r.rx+'일 전'}</span>`);
  if (r.sx!=null && r.sx>=0) a.push(`<span class="tag tx">지지 이탈 ${r.sx===0?'오늘':r.sx+'일 전'}</span>`); return a.join(' ') || '<span class="sub">-</span>'; };
function render() {
  const B = base(); cards(B);
  LIST = B.filter(pass);
  const k = sortK;
  LIST.sort((a,b) => { let x = a[k], y = b[k]; if (k==='sig') { x = Math.min(a.rx>=0?a.rx:99, a.sx>=0?a.sx:99); y = Math.min(b.rx>=0?b.rx:99, b.sx>=0?b.sx:99); x = x===99?null:-x; y = y===99?null:-y; }
    if (x==null && y==null) return 0; if (x==null) return 1; if (y==null) return -1;
    return (typeof x === 'string' ? x.localeCompare(y,'ko') : x - y) * sortDir; });
  $('cnt').textContent = `${LIST.length.toLocaleString()}종목 (기준일 ${D.asof}) · 열 이름을 누르면 정렬 · 종목을 누르면 차트(← → 로 넘기기)`;
  const head = '<tr>' + COLS.map(([k,l]) => `<th data-k="${k}" class="${k===sortK?'sorted':''}">${l}${k===sortK?(sortDir<0?' ▼':' ▲'):''}</th>`).join('') + '</tr>';
  $('tbl').innerHTML = head + LIST.slice(0, shown).map((r,i) => `<tr class="st" data-i="${i}"><td>${r.n} <span class="sub">${r.c}</span></td><td>${r.s}${r.u?'':' <span class="sub">·N</span>'}</td>
    <td>${r.m==='P'?'코스피':'코스닥'}</td><td>${r.cap==null?'-':r.cap.toLocaleString()}</td><td>${r.px==null?'-':r.px.toLocaleString()}</td><td>${pc(r.d1,2)}</td><td>${pc(r.d20)}</td>
    <td>${patTag(r.pat)}</td><td>${pc(r.rd)}</td><td>${r.rt??'-'}</td><td>${pc(r.sd)}</td><td>${r.stc??'-'}</td><td>${sig(r)}</td>
    <td>${r.hd==null?'<span class="sub">-</span>':pc(r.hd)+` <span class="sub">(${r.hc}번)</span>`}</td></tr>`).join('');
  $('more').innerHTML = LIST.length > shown ? `<button>${(LIST.length - shown).toLocaleString()}종목 더 보기</button>` : '';
  if (LIST.length > shown) $('more').firstChild.onclick = () => { shown += 500; render(); };
  document.querySelectorAll('#tbl th').forEach(th => th.onclick = () => { const k = th.dataset.k; if (k===sortK) sortDir = -sortDir; else { sortK = k; sortDir = ['n','s','m','pat'].includes(k) ? 1 : -1; } render(); });
  document.querySelectorAll('#tbl tr.st').forEach(tr => tr.onclick = () => openAt(+tr.dataset.i));
}
['q','mkt','cap','sec','pat'].forEach(id => $(id).addEventListener('input', () => { shown = 300; render(); }));

// ---- 차트 ----
const PERIODS = [['6달',126],['1년',250],['2년',9999]];
let per = 250, CUR = null, idx = -1, charts = [];
PERIODS.forEach(([l,n]) => { const b = document.createElement('button'); b.textContent = l; b.dataset.n = n; if (n===per) b.className = 'active';
  b.onclick = () => { per = n; document.querySelectorAll('#per button').forEach(x=>x.classList.toggle('active', +x.dataset.n===n)); draw(); }; $('per').appendChild(b); });
$('ma').onchange = () => draw();
const cache = {};
function load(r) {
  if (cache[r.c]) return Promise.resolve(cache[r.c]);
  return fetch(`bollinger_stock_data/${r.c}.json?t=${D.ver}`).then(x => x.json()).then(j => {
    const L = D.dates.length, e0 = j.d ? D.dates.indexOf(j.d) : L - 1, E = e0 < 0 ? L - 1 : e0;
    const put = src => { const a = Array(L).fill(null); if (src) src.forEach((v, i) => { const t = E - src.length + 1 + i; if (t >= 0) a[t] = v; }); return a; };
    const d = {c: put(j.c), o: put(j.o), h: put(j.h), l: put(j.l)};
    if (E < L - 1 && D.live && r.px != null) d.c[L - 1] = r.px;
    return (cache[r.c] = d);
  });
}
function openAt(i) {
  if (i < 0 || i >= LIST.length) return;
  idx = i; const r = LIST[i];
  load(r).then(d => { CUR = {r, d}; draw(); $('overlay').classList.add('open'); history.replaceState(null, '', '#' + r.c); });
}
function openCode(code) {
  let i = LIST.findIndex(r => r.c === code);
  if (i < 0) { const r = D.rows.find(x => x.c === code); if (!r) return; LIST = [r].concat(LIST); i = 0; }
  openAt(i);
}
function closeP() { $('overlay').classList.remove('open'); history.replaceState(null, '', location.pathname + location.search); }
$('cls').onclick = closeP; $('prev').onclick = () => openAt(idx - 1); $('next').onclick = () => openAt(idx + 1);
$('overlay').onclick = e => { if (e.target.id === 'overlay') closeP(); };
document.addEventListener('keydown', e => { if (!$('overlay').classList.contains('open')) return;
  if (e.key === 'Escape') closeP(); else if (e.key === 'ArrowLeft') openAt(idx - 1); else if (e.key === 'ArrowRight') openAt(idx + 1); });

Chart.register({id: 'candles', beforeDatasetsDraw(ch) {
  const K = ch.$candles; if (!K) return;
  const xs = ch.scales.x, ys = ch.scales.y, ctx = ch.ctx, n = K.c.length, w = Math.max(1, Math.min(9, xs.width / n * 0.65));
  ctx.save(); ctx.beginPath(); ctx.rect(ch.chartArea.left, ch.chartArea.top, ch.chartArea.width, ch.chartArea.height); ctx.clip();
  for (let i = 0; i < n; i++) { const c = K.c[i]; if (c == null) continue;
    const o = K.o[i], h = K.h[i], l = K.l[i], x = xs.getPixelForValue(i), col = c >= o ? '#ff6b6b' : '#4dabf7';
    ctx.strokeStyle = col; ctx.fillStyle = col; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(x, ys.getPixelForValue(h)); ctx.lineTo(x, ys.getPixelForValue(l)); ctx.stroke();
    const y1 = ys.getPixelForValue(Math.max(o, c)), y2 = ys.getPixelForValue(Math.min(o, c)), hh = Math.max(1, y2 - y1);
    if (K.ap[i]) ctx.strokeRect(x - w / 2, y1, w, hh); else ctx.fillRect(x - w / 2, y1, w, hh); }
  ctx.restore(); }});
const sma = (c, n) => c.map((_, i) => { if (i < n - 1) return null; let s = 0; for (let j = i - n + 1; j <= i; j++) { if (c[j] == null) return null; s += c[j]; } return s / n; });

function draw() {
  if (!CUR) return;
  const {r, d} = CUR, c = d.c, L = c.length;
  const O = Array(L).fill(null), H = Array(L).fill(null), Lo = Array(L).fill(null), AP = Array(L).fill(false);
  for (let i = 0; i < L; i++) { const cc = c[i]; if (cc == null) continue;
    let o = d.o[i], h = d.h[i], l = d.l[i];
    if (o == null || h == null || l == null) { o = (i > 0 && c[i - 1] != null) ? c[i - 1] : cc; h = Math.max(o, cc); l = Math.min(o, cc); AP[i] = true; }
    O[i] = o; H[i] = Math.max(h, o, cc); Lo[i] = Math.min(l, o, cc); }
  let s = Math.max(0, L - per); while (s < L && c[s] == null) s++;
  const lab = D.dates.slice(s), sl = a => a.slice(s);
  const ds = [];
  const LC = {r:'#da77f2', s:'#3bc9db', f:'#adb5bd'}, LN = {r:'저항 추세선', s:'지지 추세선', f:'수평선'};
  (r.ln || []).forEach(([a, y0, slp, kind, tc]) => ds.push({label: `${LN[kind]}(${tc}번 닿음)`, data: lab.map((_, i) => { const t = s + i; return t >= Math.max(a, r.s0) ? y0 + slp * (t - a) : null; }),
    borderColor: LC[kind], borderWidth: 1.7, pointRadius: 0, fill: false}));
  if ($('ma').checked) [[20,'#e599f7'],[50,'#ffa94d'],[200,'#a9a37a']].forEach(([n, col]) => ds.push({label: n + '일선', data: sl(sma(c, n)), borderColor: col, borderWidth: 1, pointRadius: 0, fill: false}));
  const cs = sl(c), os_ = sl(O), hs = sl(H), ls = sl(Lo), aps = sl(AP);
  ds.push({label:'종가', data: cs, borderColor: 'transparent', pointRadius: 0, fill: false},
          {label:'_h', data: hs, borderColor: 'transparent', pointRadius: 0}, {label:'_l', data: ls, borderColor: 'transparent', pointRadius: 0});
  $('pt').innerHTML = `${r.n} <span class="sub" style="font-size:13px">${r.c} · ${r.m==='P'?'코스피':'코스닥'} · ${r.s}</span> ${patTag(r.pat)}`;
  const parts = [`종가 ${r.px==null?'-':r.px.toLocaleString()} (${r.d1==null?'-':(r.d1>0?'+':'')+r.d1+'%'})`, `시총 ${r.cap==null?'-':r.cap.toLocaleString()+'억'}`];
  if (r.rd != null) parts.push(r.rb ? `<b style="color:#ff8787">저항선 위 (${fmt(-r.rd)}% 위)</b>` : `저항선까지 ${pc(r.rd)}%`);
  if (r.sd != null) parts.push(r.sb ? `<b style="color:#74a7ff">지지선 아래 (${fmt(r.sd)}% 아래)</b>` : `지지선까지 ${pc(r.sd)}%`);
  if (r.hz != null) parts.push(`가격대 ${Math.round(r.hz).toLocaleString()} (${pc(r.hd)}%, ${r.hc}번)`);
  $('pi').innerHTML = parts.join(' · ') + ` · ${sig(r)} · ${idx+1} / ${LIST.length}`;
  charts.forEach(ch => ch.destroy()); charts = [];
  // 세로축은 봉 범위에 맞춘다 - 많이 깨진 추세선이 축을 늘려 봉이 납작해지지 않게(선은 화면 밖으로 잘림)
  const hv = hs.filter(v => v != null), lv = ls.filter(v => v != null), pmax = Math.max(...hv), pmin = Math.min(...lv), pad = (pmax - pmin) * 0.06;
  const ymin = Math.max(0, pmin - pad), ymax = pmax + pad;
  const grid = {color:'#23262e'}, tick = {color:'#9aa0a6', font:{size:11}}, xs = {ticks:{...tick, maxTicksLimit:9, maxRotation:0}, grid};
  const c1 = new Chart($('c1'), {type:'line', data:{labels: lab, datasets: ds}, options:{responsive:true, maintainAspectRatio:false, animation:false,
    interaction:{mode:'index', intersect:false}, plugins:{legend:{display:false}, tooltip:{filter: x => x.dataset.label[0] !== '_' && x.parsed.y != null,
      callbacks:{label: x => `${x.dataset.label}: ${Math.round(x.parsed.y).toLocaleString()}`,
        afterBody: it => { const i = it[0] ? it[0].dataIndex : -1; if (i < 0 || cs[i] == null) return '';
          return aps[i] ? '(시고저 없음 - 전일 종가로 근사)' : `시 ${os_[i].toLocaleString()} · 고 ${hs[i].toLocaleString()} · 저 ${ls[i].toLocaleString()} · 종 ${cs[i].toLocaleString()}`; }}}},
    scales:{x: xs, y: {ticks: tick, grid, position: 'right', min: ymin, max: ymax}}}});
  c1.$candles = {c: cs, o: os_, h: hs, l: ls, ap: aps}; c1.update('none'); charts.push(c1);
}

render();
if (location.hash.length === 7) openCode(location.hash.slice(1));
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
