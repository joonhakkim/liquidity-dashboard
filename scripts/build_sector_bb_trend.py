"""
섹터별 볼린저 밴드 추세 페이지(docs/sector_bb_trend.html) - 2026-12-15 사용자 요청
("섹터내에서 볼밴 상승추세가 많은지 혹은 중간인지 하락인지 혹은 반등하고있는지 ... 4~5가지로", "빌드 페이지를 하나 만들자").

- 종목 밴드 방향은 종목 볼린저 페이지(build_bollinger_stocks.py)와 같다: 주봉 20주, 점수 = (중심선 - 4주 전 중심선) / 최근 20주 평균 σ,
  +0.25 이상 상승 · -0.25 이하 하락 · 그 사이 완만. 주 종가 1,000원 미만인 주는 뺀다(검증과 같은 조건).
- 섹터 분류(위에서부터 먼저 걸리는 것): 상승 추세(상승 밴드 종목 50% 이상) / 하락 추세(하락 50% 이상이고 4주 동안 순(상승-하락)이
  20%p 이상 좋아지지 않음) / 반등(순이 4주 동안 +20%p 이상) / 꺾임(-20%p 이하) / 완만. 종목 8개 미만 섹터는 분류하지 않는다.
- 2011~2026 검증(전종목, 섹터 동일가중, 이후 13주 시장 대비): 상승 추세 +0.4/+1.3%p(2011~17/2018~26), 하락 추세 -0.2/-0.4%p로
  두 기간 방향이 같았고, 반등·꺾임은 4주 뒤 대부분 다른 분류로 바뀌고 방향도 기간마다 달라 '지금 움직임' 표시로만 쓴다.
- 브라우저가 종목별 주간 방향 문자열로 섹터 집계를 다시 계산하므로 시장·시총 필터를 바꿔 볼 수 있다.
- 파이프라인: run_pipeline.py에서 build_bollinger_stocks.py 다음(재시도 포함), 저녁 밴드 갱신 체인에서도 같은 자리.
"""
import json
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from build_bollinger_stocks import N, TREND_TH, load_caps, load_panel  # noqa: E402
from build_relative_strength import assign_sectors  # noqa: E402

BASE_DIR = os.path.join(os.path.dirname(__file__), "..")
OUT_PATH = os.path.join(BASE_DIR, "docs", "sector_bb_trend.html")
ROWS_PATH = os.path.join(BASE_DIR, "data", "screening", "sector_bb_trend_rows.json")
W_KEEP = 60          # 페이지에 넣는 주 수
MIN_PX = 1000


def main():
    P = load_panel(None)
    wide, meta, dates = P["wide"], P["meta"], P["dates"]
    wkey = pd.to_datetime(pd.Series(wide.index), format="%Y%m%d").dt.to_period("W").values
    wk = wide.groupby(wkey).last()
    wlab = pd.Series(dates).groupby(wkey).last().tolist()
    mid = wk.rolling(N, min_periods=N).mean()
    sd = wk.rolling(N, min_periods=N).std(ddof=0)
    sda = sd.rolling(N, min_periods=10).mean()
    tsc = (mid - mid.shift(4)) / sda
    up, lo = mid + 2 * sd, mid - 2 * sd
    pb = ((wk - lo) / (up - lo) * 100).iloc[-1]
    ok = (wk >= MIN_PX) & tsc.notna()
    pbw = (wk - lo) / (up - lo)
    # 반등 = 완만 중 '하단에서 올라오는 중'(종목 볼린저 페이지와 같음): 지난 4주 안 %B 20 이하 -> 지금 30~60, 이번 주 %B 상승
    rbm = (pbw.rolling(4, min_periods=4).min().shift(1) <= 0.20) & (pbw > 0.30) & (pbw <= 0.60) & (pbw > pbw.shift(1))
    pmin4 = (pbw.rolling(4, min_periods=4).min().shift(1) * 100).iloc[-1]   # 지난 4주(이번 주 제외) 최저 %B - 선별 페이지용
    pprev = (pbw.shift(1) * 100).iloc[-1]                                     # 지난주 %B
    lab = np.where(~ok, "-", np.where(tsc >= TREND_TH, "u", np.where(tsc <= -TREND_TH, "d", np.where(rbm, "r", "f"))))
    lab = pd.DataFrame(lab, index=wk.index, columns=wk.columns)
    valid = (lab != "-").sum(axis=1) > 0.5 * lab.shape[1]
    first = int(np.argmax(valid.values))
    start = max(first, len(lab) - W_KEEP)
    lab = lab.iloc[start:]
    weeks = wlab[start:]

    sectors, _ = assign_sectors(meta)
    caps = load_caps(list(wk.columns))
    rows = []
    for c in wk.columns:
        s = "".join(lab[c].values)
        if s.strip("-") == "":
            continue
        sec, src = sectors.get(c, ("미분류", ""))
        last = lab[c].values[-1]
        tw = 0
        if last != "-":
            for ch in lab[c].values[::-1]:
                if ch != last:
                    break
                tw += 1
        t = tsc[c].iloc[-1]
        rows.append({"c": c, "n": meta.at[c, "name"], "s": sec, "m": "P" if meta.at[c, "market"] == "KOSPI" else "Q",
                     "cap": caps.get(c), "L": s, "u": 1 if src == "U" else 0,
                     "tr": None if not np.isfinite(t) else round(float(t), 2),
                     "pb": None if not np.isfinite(pb[c]) else round(float(pb[c]), 1), "tw": tw,
                     "pm": None if not np.isfinite(pmin4[c]) else round(float(pmin4[c]), 1),
                     "pp": None if not np.isfinite(pprev[c]) else round(float(pprev[c]), 1)})
    wi = pd.factorize(wkey)[0].tolist()                       # 일별 날짜 -> 주 번호(종목 차트용, 종목 볼린저 페이지와 같음)
    data = {"asof": dates[-1], "weeks": weeks, "rows": rows, "dates": dates, "wi": wi, "wl": wlab, "ver": datetime.now().strftime("%Y%m%d%H%M")}
    html = TEMPLATE.replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":"))) \
        .replace("__ASOF__", dates[-1]).replace("__UPDATED__", datetime.now().strftime("%Y-%m-%d %H:%M"))
    # 추정치×볼린저 선별 페이지(build_bb_pick.py)가 쓰는 종목별 방향 데이터
    with open(ROWS_PATH, "w", encoding="utf-8") as f:
        json.dump({"asof": dates[-1], "weeks": weeks, "rows": rows, "dates": dates, "wi": wi, "wl": wlab}, f, ensure_ascii=False, separators=(",", ":"))
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        f.write(html)
    nsec = len({r["s"] for r in rows})
    print(f"종목 {len(rows)}개, 섹터 {nsec}개, 주 {len(weeks)}개({weeks[0]}~{weeks[-1]}) | 저장 완료: {OUT_PATH} ({len(html) // 1024}KB)")


TEMPLATE = r"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>섹터별 볼린저 밴드 추세</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<style>
  body { font-family: -apple-system, "Malgun Gothic", sans-serif; background:#0f1115; color:#e6e6e6; margin:0; padding:24px; }
  a.back { color:#4dabf7; font-size:13px; text-decoration:none; }
  h1 { font-size:20px; margin:8px 0 4px 0; }
  .updated { color:#9aa0a6; font-size:13px; margin-bottom:14px; }
  .ctl { display:flex; gap:10px; flex-wrap:wrap; align-items:center; font-size:12px; color:#c9ccd1; margin-bottom:12px; }
  .ctl select, .ctl input { background:#0f1115; color:#e6e6e6; border:1px solid #2a2e37; border-radius:6px; padding:5px 7px; font-family:inherit; font-size:12px; }
  .cards { display:grid; grid-template-columns:repeat(auto-fit, minmax(150px, 1fr)); gap:12px; margin-bottom:14px; }
  .card { background:#1a1d24; border:1px solid #23262e; border-radius:12px; padding:12px 14px; font-size:12px; color:#9aa0a6; cursor:pointer; }
  .card:hover, .card.active { border-color:#4dabf7; }
  .card .val { font-size:20px; font-weight:700; color:#e6e6e6; margin:4px 0; }
  .card .nm { font-size:11px; color:#c9ccd1; line-height:1.5; max-height:50px; overflow:hidden; }
  .box { background:#12151b; border:1px solid #23262e; border-radius:12px; padding:14px 16px; margin-bottom:16px; }
  .desc { font-size:12px; color:#9aa0a6; margin-bottom:8px; line-height:1.6; }
  .tblwrap { overflow-x:auto; }
  table { border-collapse:collapse; width:100%; font-size:12px; }
  th, td { padding:5px 7px; border-bottom:1px solid #23262e; text-align:right; white-space:nowrap; }
  th:nth-child(-n+2), td:nth-child(-n+2) { text-align:left; }
  th { color:#9aa0a6; font-weight:normal; cursor:pointer; position:sticky; top:0; background:#12151b; z-index:1; } th.sorted { color:#4dabf7; }
  tr.sr { cursor:pointer; } tr.sr:hover { background:#1a1f28; } tr.sr.open { background:#1a1f28; }
  tr.dim td { color:#5c6270; }
  .pos { color:#ff8787; } .neg { color:#74a7ff; } .sub { color:#7c828b; }
  .tag { display:inline-block; padding:1px 8px; border-radius:999px; font-size:11px; }
  .k_up { background:#c92a2a; color:#fff; } .k_rb { background:#5c2b2b; color:#ffc9c9; } .k_mx { background:#2a2e37; color:#c9ced6; }
  .k_fd { background:#1f3256; color:#c5d8ff; } .k_dn { background:#1c5bd6; color:#fff; } .k_na { background:#1a1d24; color:#6b7280; }
  .tu { background:#5c2b2b; color:#ffc9c9; } .tf { background:#2a2e37; color:#c9ced6; } .tdn { background:#1f3256; color:#c5d8ff; } .fl { background:#e8590c; color:#fff; } .trb { background:#3b2f4a; color:#e5dbff; }
  .bar3 { display:inline-flex; width:100px; height:9px; border-radius:3px; overflow:hidden; vertical-align:middle; background:#23262e; }
  .bar3 i { display:block; height:100%; }
  .detail td { background:#0f1115; text-align:left; white-space:normal; padding:12px; }
  .cw { position:relative; height:240px; margin-bottom:10px; }
  .slist { display:grid; grid-template-columns:repeat(auto-fill, minmax(230px, 1fr)); gap:4px 14px; font-size:12px; }
  .slist div { white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .slist div.it { cursor:pointer; border-radius:4px; padding:1px 3px; } .slist div.it:hover { background:#1a1f28; }
  #ov { display:none; position:fixed; inset:0; background:rgba(0,0,0,.7); z-index:50; overflow:auto; } #ov.open { display:block; }
  #pn { background:#12151b; border:1px solid #2a2e37; border-radius:12px; max-width:1000px; margin:30px auto; padding:16px 18px; }
  #pn h2 { font-size:17px; margin:0 0 4px 0; } #pn .info { font-size:12px; color:#9aa0a6; margin-bottom:10px; line-height:1.6; }
  .phead { display:flex; justify-content:space-between; align-items:flex-start; gap:10px; flex-wrap:wrap; }
  .pbtn button, .pbtn a { background:#2a2e37; color:#e6e6e6; border:0; border-radius:6px; padding:6px 12px; cursor:pointer; margin-left:4px; font-family:inherit; font-size:12px; text-decoration:none; display:inline-block; }
  .cw.big { height:360px; } .lg { font-size:11px; color:#9aa0a6; margin:4px 0 8px 0; line-height:1.7; } .lg b { font-weight:normal; }
  .halves { display:grid; grid-template-columns:1fr 1fr; gap:14px; align-items:start; }
  .half { min-width:0; } .half h2 { font-size:15px; margin:0 0 4px 0; }
  .half .cards { grid-template-columns:repeat(auto-fit, minmax(105px, 1fr)); gap:8px; } .half .card { padding:9px 10px; } .half .card .val { font-size:17px; }
  .half .card .nm { max-height:34px; font-size:10.5px; }
  .b3n { font-size:10px; color:#7c828b; display:block; margin-top:1px; }
  @media (max-width: 1350px) { .halves { grid-template-columns:1fr; } }
  .note { font-size:12px; color:#9aa0a6; line-height:1.7; background:#12151b; border:1px solid #23262e; border-radius:12px; padding:14px 16px; }
  .note table { width:auto; margin:6px 0; } .note td, .note th { padding:3px 10px; }
  @media (max-width: 640px) { body { padding:14px; } .bar3 { width:70px; } }
</style>
</head>
<body>
<a class="back" href="index.html">&larr; 홈</a>
<h1>섹터별 볼린저 밴드 추세</h1>
<div class="updated">기준일 __ASOF__ · 갱신 __UPDATED__ · 종목 볼린저 페이지와 같은 <b>주봉 20주</b> 밴드 방향을 섹터별로 모아 5가지로 분류</div>

<div class="box">
  <div class="ctl">
    <select id="mkt"><option value="">전체 시장</option><option value="P">코스피</option><option value="Q">코스닥</option></select>
    <select id="cap"><option value="0" selected>시총 전체</option><option value="1000">1,000억 이상</option><option value="2000">2,000억 이상</option><option value="5000">5,000억 이상</option></select>
    <span class="sub">섹터 종목 8개 미만은 분류하지 않음 · 검증은 '시총 전체' 기준</span>
  </div>
  <div class="desc" id="mktline" style="margin-bottom:0"></div>
</div>
<div class="halves">
  <div class="box half" id="hU"><h2>우리 유니버스 섹터 <span class="sub" id="cntU"></span></h2>
    <div class="desc">'섹터 정리' 파일(우리 유니버스)에 있는 종목을 그 파일의 섹터로 묶은 것</div>
    <div class="cards" id="cards_U"></div><div class="tblwrap"><table id="tbl_U"></table></div></div>
  <div class="box half" id="hN"><h2>네이버 업종 섹터 <span class="sub" id="cntN"></span></h2>
    <div class="desc">우리 유니버스에 없는 나머지 종목을 네이버 업종으로 묶은 것(한 종목은 한쪽에만 들어감)</div>
    <div class="cards" id="cards_N"></div><div class="tblwrap"><table id="tbl_N"></table></div></div>
</div>

<div id="ov"><div id="pn">
  <div class="phead"><div><h2 id="pt"></h2><div class="info" id="pi"></div></div>
    <div class="pbtn"><button id="pv">← 이전</button><button id="nx">다음 →</button><a id="full" target="_blank">봉 차트·기간 조절 ↗</a><button id="cl">닫기</button></div></div>
  <div class="cw big"><canvas id="pc"></canvas></div>
  <div class="lg"><b style="color:#e6e6e6">━ 주봉 종가</b> · <b style="color:#ffa94d">┅ 20주 중심선</b> · <b style="color:#748ffc">━ 상단·하단(±2σ)</b> ·
    아래 막대 = 그 주 밴드 방향(<b style="color:#ff8787">빨강 상승</b> / 회색 완만 / <b style="color:#74a7ff">파랑 하락</b>, 4주 중심선 변화 ÷ 20주 평균 σ가 ±0.25 밖이면 방향 있음)</div>
  <div class="cw" style="height:110px"><canvas id="pc2"></canvas></div>
</div></div>

<div class="note">
  <b>분류</b>(위에서부터 먼저 걸리는 것) · 종목 밴드 방향은 종목 볼린저 페이지와 같습니다: (20주 중심선 − 4주 전 중심선) ÷ 최근 20주 평균 σ가 +0.25 이상 상승, −0.25 이하 하락, 그 사이 완만.<br>
  <span class="tag k_up">상승 추세</span> 섹터 종목의 50% 이상이 상승 밴드 ·
  <span class="tag k_dn">하락 추세</span> 50% 이상이 하락 밴드이고 4주 동안 나아지지 않음 ·
  <span class="tag k_rb">반등</span> 순(상승 비중 − 하락 비중)이 4주 동안 +20%p 이상 ·
  <span class="tag k_fd">꺾임</span> 순이 4주 동안 −20%p 이하 ·
  <span class="tag k_mx">완만</span> 그 밖(지금 완만 섹터 대부분은 완만 종목이 과반, 2026-12-15 혼조에서 이름만 바꿈)<br>
  <b>시장 대비</b> = 섹터 순 − 필터 안 전체 종목 순. 절대 기준 분류라 시장 전체가 좋아지면 반등 섹터가 많아지므로, 섹터끼리 비교할 땐 시장 대비 열을 같이 보세요.<br>
  <b>검증</b>(2011~2026 전종목 주봉, 종목 8개 이상 섹터, 섹터 동일가중, 이후 13주 시장 대비 초과수익 %p):
  <table><tr><th>분류</th><th>비중</th><th>2011~17</th><th>2018~26</th><th>4주 뒤 같은 분류</th></tr>
  <tr><td>상승 추세</td><td>19%</td><td>+0.4</td><td>+1.3</td><td>66%</td></tr>
  <tr><td>하락 추세</td><td>27%</td><td>−0.2</td><td>−0.4</td><td>61%</td></tr>
  <tr><td>반등</td><td>16%</td><td>+0.4</td><td>+0.1</td><td>21% (38%는 완만로)</td></tr>
  <tr><td>꺾임</td><td>12%</td><td>−0.3</td><td>+0.2</td><td>16% (28%는 하락 추세로)</td></tr>
  <tr><td>완만</td><td>26%</td><td>+0.2</td><td>+0.4</td><td>44%</td></tr></table>
  상승 추세·하락 추세만 두 기간 방향이 같았고(차이 폭은 작음), 반등·꺾임은 오래 가지 않고 방향도 기간마다 달라서 "지금 이렇게 움직이는 중" 표시로 보시면 됩니다.
  섹터 분류는 지금 기준을 과거에 그대로 적용했습니다. 섹터를 누르면 상승·하락 비중 추이와 종목 목록이 열립니다.
  종목 <span class="tag trb">반등</span> = 밴드 완만인데 지난 4주 안에 하단 근처(%B 20 이하)였다가 지금 %B 30~60으로 올라오는 중(섹터 집계에선 완만으로 셈). 이후 13주 시장 대비 +0.75%p(두 기간 모두 플러스).
  <span class="tag fl">반등 주의</span> = 하락 밴드인데 종가가 중심선 위(종목 검증에서 이후 13주 시장 대비 −0.7~−3%p).
</div>

<script>
const D = __DATA__;
const $ = id => document.getElementById(id);
const W = D.weeks.length;
const K = {up:['상승 추세','k_up'], rb:['반등','k_rb'], mx:['완만','k_mx'], fd:['꺾임','k_fd'], dn:['하락 추세','k_dn'], na:['종목 부족','k_na']};
const KORD = ['up','rb','mx','fd','dn'];
const TD = {u:['상승','tu'], r:['반등','trb'], f:['완만','tf'], d:['하락','tdn']};
const MIN_N = 8;
let CURL = [], SI = -1, pch = null, pch2 = null;
const HS = {U:{kf:'', sortK:'net', sortDir:-1, openS:null, chart:null, S:[]}, N:{kf:'', sortK:'net', sortDir:-1, openS:null, chart:null, S:[]}};
let M = null;
const f0 = v => v==null ? '-' : v.toFixed(0);
const pc = (v, d=0) => v==null||isNaN(v) ? '<span class="sub">-</span>' : `<span class="${v>0?'pos':v<0?'neg':''}">${v>0?'+':''}${v.toFixed(d)}</span>`;

function agg(rs) {
  const U = new Array(W).fill(0), F = new Array(W).fill(0), Dn = new Array(W).fill(0);
  rs.forEach(r => { for (let i = 0; i < W; i++) { const ch = r.L[i]; if (ch==='u') U[i]++; else if (ch==='f' || ch==='r') F[i]++; else if (ch==='d') Dn[i]++; } });
  const n = U.map((u,i) => u + F[i] + Dn[i]);
  const up = U.map((u,i) => n[i] ? u/n[i]*100 : null), dn = Dn.map((d,i) => n[i] ? d/n[i]*100 : null), fl = F.map((f,i) => n[i] ? f/n[i]*100 : null);
  const net = up.map((u,i) => u==null ? null : u - dn[i]);
  const kind = net.map((x,i) => {
    if (x==null || n[i] < MIN_N || i < 4 || net[i-4]==null) return 'na';
    const dd = x - net[i-4];
    if (up[i] >= 50) return 'up';
    if (dn[i] >= 50 && dd < 20) return 'dn';
    if (dd >= 20) return 'rb';
    if (dd <= -20) return 'fd';
    return 'mx';
  });
  return {n, up, dn, fl, net, kind};
}
function spark(a, b) {
  const v = a.slice(-26), w = 90, h = 26, lo = -100, hi = 100;
  const y = x => (h - (x - lo) / (hi - lo) * h).toFixed(1);
  const path = arr => arr.map((x,i) => x==null ? '' : `${i && arr[i-1]!=null ? 'L' : 'M'}${(i/(arr.length-1)*w).toFixed(1)},${y(x)}`).join('');
  return `<svg width="${w}" height="${h}" style="vertical-align:middle"><line x1="0" x2="${w}" y1="${y(0)}" y2="${y(0)}" stroke="#2a2e37"/>`
    + `<path d="${path(b.slice(-26))}" fill="none" stroke="#7c828b" stroke-width="1" stroke-dasharray="2,2"/>`
    + `<path d="${path(v)}" fill="none" stroke="${v[v.length-1]>=0?'#ff8787':'#74a7ff'}" stroke-width="1.6"/></svg>`;
}
function runLen(kind) { const last = kind[W-1]; let k = 0; for (let i = W-1; i >= 0 && kind[i]===last; i--) k++; return k; }

function sectorsOf(R, Mk) {
  const by = {}; R.forEach(r => (by[r.s] = by[r.s] || []).push(r));
  return Object.entries(by).filter(([s]) => s !== '미분류').map(([s, rs]) => {
    const a = agg(rs), i = W-1;
    return {s, rs, a, kind: a.kind[i], prev: a.kind[i-1], run: runLen(a.kind), n: a.n[i], up: a.up[i], fl: a.fl[i], dn: a.dn[i], net: a.net[i],
            d2: a.net[i]!=null && a.net[i-2]!=null ? a.net[i] - a.net[i-2] : null,
            d4: a.net[i]!=null && a.net[i-4]!=null ? a.net[i] - a.net[i-4] : null, rel: a.net[i]!=null && Mk.net[i]!=null ? a.net[i] - Mk.net[i] : null,
            fail: rs.filter(r => r.L[W-1]==='d' && r.pb!=null && r.pb>=50).length, rbn: rs.filter(r => r.L[W-1]==='r').length};
  }).filter(x => x.n > 0);
}
function render() {
  const mkt = $('mkt').value, minCap = +$('cap').value;
  const R = D.rows.filter(r => (!mkt || r.m===mkt) && (minCap<=0 || (r.cap!=null && r.cap>=minCap)));
  M = agg(R);
  const i = W-1, md2 = M.net[i] - M.net[i-2], md4 = M.net[i] - M.net[i-4];
  $('mktline').innerHTML = `<b>필터 안 전체 ${M.n[i].toLocaleString()}종목</b>(양쪽 합) · 상승 ${M.up[i].toFixed(0)}% · 완만 ${M.fl[i].toFixed(0)}% · 하락 ${M.dn[i].toFixed(0)}% · 순 ${pc(M.net[i])}%p (2주 변화 ${pc(md2)}%p · 4주 변화 ${pc(md4)}%p) · 시장 전체 분류 <span class="tag ${K[M.kind[i]][1]}">${K[M.kind[i]][0]}</span> · 기준일 ${D.asof} · '시장 대비'는 양쪽 모두 이 전체 값 기준`;
  ['U','N'].forEach(h => { const Rh = R.filter(r => r.u === (h==='U' ? 1 : 0));
    HS[h].S = sectorsOf(Rh, M); $('cnt'+h).textContent = `· ${Rh.filter(r => r.L[W-1] !== '-').length.toLocaleString()}종목`; renderHalf(h); });
}
function renderHalf(h) {
  const st = HS[h], S = st.S;
  const cnt = k => S.filter(x => x.kind===k);
  $('cards_'+h).innerHTML = KORD.map(k => { const xs = cnt(k).sort((a,b) => b.net - a.net);
    return `<div class="card ${st.kf===k?'active':''}" data-k="${k}"><span class="tag ${K[k][1]}">${K[k][0]}</span><div class="val">${xs.length}</div><div class="nm">${xs.slice(0,6).map(x=>x.s).join(', ') || '<span class="sub">없음</span>'}</div></div>`; }).join('')
    + `<div class="card ${st.kf===''?'active':''}" data-k="">전체<div class="val">${S.filter(x=>x.kind!=='na').length}</div><div class="nm">8종목 미만 ${cnt('na').length}</div></div>`;
  document.querySelectorAll(`#cards_${h} .card`).forEach(el => el.onclick = () => { st.kf = el.dataset.k; st.openS = null; renderHalf(h); });
  let L = S.filter(x => !st.kf || x.kind===st.kf);
  const ko = {up:0, rb:1, mx:2, fd:3, dn:4, na:5}, sk = st.sortK;
  L.sort((a,b) => { if ((a.kind==='na') !== (b.kind==='na')) return a.kind==='na' ? 1 : -1;
    if (sk==='s') return a.s.localeCompare(b.s,'ko') * st.sortDir;
    let x = a[sk], y = b[sk]; if (sk==='kind') { x = ko[x]; y = ko[y]; }
    if (x==null && y==null) return 0; if (x==null) return 1; if (y==null) return -1; return (x - y) * st.sortDir; });
  const COLS = [['s','섹터'],['kind','분류'],['run','지속(주)'],['n','종목'],['up','상승·완만·하락%'],['net','순'],['d2','2주 변화'],['d4','4주 변화'],['rel','시장 대비'],['rbn','종목 반등'],['fail','반등 주의'],['sp','순 26주(점선=시장)']];
  let t = '<tr>' + COLS.map(([k,l]) => `<th data-k="${k}" class="${k===sk?'sorted':''}">${l}${k===sk?(st.sortDir<0?' ▼':' ▲'):''}</th>`).join('') + '</tr>';
  L.forEach(x => {
    const kk = K[x.kind], p = K[x.prev] || K.na;
    t += `<tr class="sr ${x.kind==='na'?'dim':''} ${st.openS===x.s?'open':''}" data-s="${x.s}"><td><b>${x.s}</b></td>
      <td><span class="tag ${kk[1]}">${kk[0]}</span>${x.prev!==x.kind && x.kind!=='na' ? `<span class="b3n">지난주 ${p[0]}</span>` : ''}</td>
      <td>${x.kind==='na'?'-':x.run}</td><td>${x.n}</td>
      <td><span class="bar3"><i style="width:${x.up}%;background:#e03131"></i><i style="width:${x.fl}%;background:#495057"></i><i style="width:${x.dn}%;background:#1c7ed6"></i></span><span class="b3n">${f0(x.up)} · ${f0(x.fl)} · ${f0(x.dn)}</span></td>
      <td>${pc(x.net)}</td><td>${pc(x.d2)}</td><td>${pc(x.d4)}</td><td>${pc(x.rel)}</td><td>${x.rbn||'<span class="sub">-</span>'}</td><td>${x.fail||'<span class="sub">-</span>'}</td><td>${spark(x.a.net, M.net)}</td></tr>`;
    if (st.openS === x.s) t += `<tr class="detail"><td colspan="${COLS.length}">${detail(x, h)}</td></tr>`;
  });
  $('tbl_'+h).innerHTML = t;
  document.querySelectorAll(`#tbl_${h} th`).forEach(th => th.onclick = () => { const k = th.dataset.k; if (k==='sp') return;
    if (k===st.sortK) st.sortDir = -st.sortDir; else { st.sortK = k; st.sortDir = (k==='s'||k==='kind') ? 1 : -1; } renderHalf(h); });
  document.querySelectorAll(`#tbl_${h} tr.sr`).forEach(tr => tr.onclick = () => { st.openS = st.openS===tr.dataset.s ? null : tr.dataset.s; renderHalf(h); });
  if (st.chart) { st.chart.destroy(); st.chart = null; }
  if (st.openS) { const x = S.find(y => y.s===st.openS);
    if (x) { st.chart = drawChart(x, 'sc_'+h); const rs = st.list;
      document.querySelectorAll(`#tbl_${h} .slist .it`).forEach(el => el.onclick = e => { e.stopPropagation(); CURL = rs; openStock(+el.dataset.j); }); } }
}
function detail(x, h) {
  const rs = x.rs.filter(r => r.L[W-1] !== '-').sort((a,b) => (b.tr??-9) - (a.tr??-9));
  const item = r => { const t = TD[r.L[W-1]]; const f = r.L[W-1]==='d' && r.pb!=null && r.pb>=50;
    return `<div><span class="tag ${t[1]}">${t[0]}</span> ${r.n} <span class="sub">${r.tr==null?'':(r.tr>0?'+':'')+r.tr.toFixed(2)} · ${r.tw}주째 · %B ${r.pb==null?'-':r.pb.toFixed(0)}${r.cap!=null?' · '+r.cap.toLocaleString()+'억':''}</span>${f?' <span class="tag fl">반등 주의</span>':''}</div>`; };
  HS[h].list = rs;
  return `<div class="desc"><b>${x.s}</b> 섹터 안 종목들의 밴드 방향 비중 추이(최근 ${W}주, 매주 그 주 기준으로 다시 센 값)</div><div class="cw"><canvas id="sc_${h}"></canvas></div>
    <div class="lg"><b style="color:#ff8787">━ 빨강 = 상승 밴드 종목 비중(%)</b> · <b style="color:#74a7ff">━ 파랑 = 하락 밴드 종목 비중(%)</b> ·
      <b style="color:#ffd43b">━ 노랑 = 순(빨강 − 파랑)</b>: 0 위면 상승 종목이 더 많고 아래면 하락 종목이 더 많음. 노랑이 4주 동안 +20 넘게 오르면 '반등', −20 넘게 내리면 '꺾임' ·
      <b style="color:#adb5bd">┅ 회색 점선 = 시장 전체 순</b>(필터 안 전 종목): 노랑이 회색 위면 시장보다 강한 섹터 ·
      빨강이 50을 넘으면 '상승 추세', 파랑이 50을 넘으면 '하락 추세'. 완만 비중 = 100 − 빨강 − 파랑.</div>
    <div class="desc">종목(방향 점수 높은 순) · <b>종목을 누르면 그 종목의 주봉 볼린저 밴드</b>가 열립니다</div>
    <div class="slist">${rs.map((r,j) => item(r).replace('<div>', `<div class="it" data-j="${j}">`)).join('')}</div>`;
}
function drawChart(x, id) {
  const ds = (label, data, color, dash, w) => ({label, data, borderColor:color, backgroundColor:color, borderDash:dash||[], borderWidth:w||1.6, pointRadius:0, spanGaps:true, tension:.2});
  return new Chart($(id), {type:'line', data:{labels:D.weeks.map(d => d.slice(2)), datasets:[
      ds('상승 밴드 비중%', x.a.up, '#ff8787'), ds('하락 밴드 비중%', x.a.dn, '#74a7ff'), ds('순(상승−하락)', x.a.net, '#ffd43b', [], 2.2), ds('시장 순', M.net, '#868e96', [4,3], 1.2)]},
    options:{responsive:true, maintainAspectRatio:false, animation:false, interaction:{mode:'index', intersect:false},
      plugins:{legend:{labels:{color:'#c9ccd1', boxWidth:12, font:{size:11}}}, tooltip:{callbacks:{label: c => `${c.dataset.label}: ${c.parsed.y==null?'-':c.parsed.y.toFixed(0)}`}}},
      scales:{x:{ticks:{color:'#9aa0a6', maxTicksLimit:8, maxRotation:0, font:{size:10}}, grid:{color:'#23262e'}},
              y:{min:-100, max:100, ticks:{color:'#9aa0a6', font:{size:10}}, grid:{color:'#23262e'}}}}});
}
// ---- 종목 주봉 볼린저 차트(종목 볼린저 페이지와 같은 json) ----
const cache = {};
function loadJ(r) {
  if (cache[r.c]) return Promise.resolve(cache[r.c]);
  return fetch(`bollinger_stock_data/${r.c}.json?t=${D.ver}`).then(x => x.json()).then(j => {
    const L = D.dates.length, e0 = j.d ? D.dates.indexOf(j.d) : L - 1, E = e0 < 0 ? L - 1 : e0;
    const c = Array(L).fill(null); j.c.forEach((v, i) => { const t = E - j.c.length + 1 + i; if (t >= 0) c[t] = v; });
    const NW = D.wl.length, w = Array(NW).fill(null);
    for (let i = 0; i < L; i++) if (c[i] != null) w[D.wi[i]] = c[i];
    return (cache[r.c] = w);
  });
}
function bandsW(c, n, k) {
  const L = c.length, mid = Array(L).fill(null), up = Array(L).fill(null), lo = Array(L).fill(null), sd = Array(L).fill(null);
  for (let i = n - 1; i < L; i++) { let s = 0, s2 = 0, ok = true;
    for (let j = i - n + 1; j <= i; j++) { const v = c[j]; if (v == null) { ok = false; break; } s += v; s2 += v * v; }
    if (!ok) continue; const m = s / n, q = Math.sqrt(Math.max(0, s2 / n - m * m)); mid[i] = m; up[i] = m + k * q; lo[i] = m - k * q; sd[i] = q; }
  // 방향 점수 = (중심선 - 4주 전) / 최근 20주 평균 σ (평균은 값 있는 주가 10개 이상일 때)
  const sc = Array(L).fill(null);
  for (let i = 0; i < L; i++) { if (mid[i]==null || i < 4 || mid[i-4]==null) continue;
    let s = 0, m = 0; for (let j = Math.max(0, i - n + 1); j <= i; j++) if (sd[j] != null) { s += sd[j]; m++; }
    if (m >= 10 && s > 0) sc[i] = (mid[i] - mid[i-4]) / (s / m); }
  return {mid, up, lo, sc};
}
function openStock(j) {
  if (j < 0 || j >= CURL.length) return; SI = j; const r = CURL[j];
  loadJ(r).then(c => {
    const b = bandsW(c, 20, 2), lab = D.wl.map(d => d.slice(2)), t = TD[r.L[W-1]];
    $('pt').innerHTML = `${r.n} <span class="sub" style="font-size:13px">${r.c} · ${r.m==='P'?'코스피':'코스닥'} · ${r.s}</span> 밴드 <span class="tag ${t[1]}">${t[0]}</span>`;
    const last = c.length - 1;
    $('pi').innerHTML = `방향 점수 ${r.tr==null?'-':(r.tr>0?'+':'')+r.tr.toFixed(2)} · ${r.tw}주째 · %B ${r.pb==null?'-':r.pb.toFixed(0)} · 주 종가 ${c[last]==null?'-':Math.round(c[last]).toLocaleString()}`
      + ` · 상단 ${b.up[last]==null?'-':Math.round(b.up[last]).toLocaleString()} / 중심 ${b.mid[last]==null?'-':Math.round(b.mid[last]).toLocaleString()} / 하단 ${b.lo[last]==null?'-':Math.round(b.lo[last]).toLocaleString()}`
      + (r.cap!=null ? ` · 시총 ${r.cap.toLocaleString()}억` : '') + ` · ${j+1} / ${CURL.length}` + (r.L[W-1]==='d' && r.pb>=50 ? ' <span class="tag fl">반등 주의</span>' : '');
    $('full').href = `bollinger_stocks.html#${r.c}`;
    if (pch) pch.destroy(); if (pch2) pch2.destroy();
    const ln = (label, data, color, dash, w) => ({label, data, borderColor:color, backgroundColor:color, borderDash:dash||[], borderWidth:w||1.4, pointRadius:0, spanGaps:false, tension:0});
    const xs = {ticks:{color:'#9aa0a6', maxTicksLimit:10, maxRotation:0, font:{size:10}}, grid:{color:'#23262e'}};
    pch = new Chart($('pc'), {type:'line', data:{labels:lab, datasets:[ln('상단', b.up, '#748ffc'), ln('하단', b.lo, '#748ffc'), ln('중심선', b.mid, '#ffa94d', [5,3], 1.6), ln('주봉 종가', c, '#e6e6e6', [], 1.8)]},
      options:{responsive:true, maintainAspectRatio:false, animation:false, interaction:{mode:'index', intersect:false},
        plugins:{legend:{display:false}, tooltip:{callbacks:{label: x => `${x.dataset.label}: ${x.parsed.y==null?'-':Math.round(x.parsed.y).toLocaleString()}`}}},
        scales:{x:xs, y:{ticks:{color:'#9aa0a6', font:{size:10}}, grid:{color:'#23262e'}}}}});
    pch2 = new Chart($('pc2'), {type:'bar', data:{labels:lab, datasets:[{label:'방향 점수', data:b.sc,
        backgroundColor:b.sc.map(v => v==null ? '#2a2e37' : v>=0.25 ? '#ff6b6b' : v<=-0.25 ? '#4dabf7' : '#495057')}]},
      options:{responsive:true, maintainAspectRatio:false, animation:false, plugins:{legend:{display:false}, tooltip:{callbacks:{label: x => `방향 점수 ${x.parsed.y==null?'-':x.parsed.y.toFixed(2)}`}}},
        scales:{x:{...xs, ticks:{...xs.ticks, display:false}}, y:{ticks:{color:'#9aa0a6', font:{size:10}}, grid:{color:'#23262e'}}}}});
    $('ov').classList.add('open');
  }).catch(() => { $('pt').textContent = r.n; $('pi').textContent = '차트 데이터를 불러오지 못했습니다'; $('ov').classList.add('open'); });
}
const closeS = () => $('ov').classList.remove('open');
$('cl').onclick = closeS; $('pv').onclick = () => openStock(SI - 1); $('nx').onclick = () => openStock(SI + 1);
$('ov').onclick = e => { if (e.target.id === 'ov') closeS(); };
document.addEventListener('keydown', e => { if (!$('ov').classList.contains('open')) return;
  if (e.key === 'Escape') closeS(); else if (e.key === 'ArrowLeft') openStock(SI - 1); else if (e.key === 'ArrowRight') openStock(SI + 1); });

['mkt','cap'].forEach(id => $(id).addEventListener('input', render));
render();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
