# -*- coding: utf-8 -*-
"""
추정치 × 볼린저 선별 페이지 (docs/bb_pick.html)

2026-12-15 사용자 요청:
  "이익추정치 상향에서 26~28 수익률 순위가 높은 기업 200위 중에 볼린저 밴드 섹터가 상승 OR 완만 OR 반등 추세이고,
   해당 기업 자체가 상승·완만 추세인 기업" 중에서
  "상승 추세 - 중앙 근처에 있는 기업들 / 반등 추세 - 하단에 근접한 기업들 이걸 뽑아내고 싶거든 ... 빌드업 페이지를 하나 만들자"
  반등 정의: "하단에서 올라오는 걸 반등으로, 추세 자체는 완만일 수는 있어도"

선별 순서
  1) 이익추정치 트래커의 2026->2028(2년 합산) 영업이익 성장률 높은 순 상위 N(기본 200, 숫자 값 있는 종목만)
  2) 섹터 볼린저 분류(섹터별 볼린저 추세 페이지와 같은 규칙, 우리 유니버스·네이버 반쪽 따로)가 상승 추세·반등·완만
  3) 종목 밴드 방향이 상승 또는 완만(반등 포함)
  -> A: 종목 밴드 상승 + %B 40~60(중심선 근처)
     B: 종목 반등 = 밴드 완만 + 지난 4주 안에 %B 20 이하였다가 지금 30~60, 이번 주 %B 상승

데이터: build_estimate_revision.py 와 build_sector_bb_trend.py 가 data/screening/ 에 남기는 json 두 개.
차트: docs/bollinger_stock_data/{code}.json (종목 볼린저 페이지와 같은 파일).
"""
import io
import json
import os
from datetime import datetime

BASE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
EST_PATH = os.path.join(BASE_DIR, "data", "screening", "estimate_revision_rows.json")
BB_PATH = os.path.join(BASE_DIR, "data", "screening", "sector_bb_trend_rows.json")
OUT_PATH = os.path.join(BASE_DIR, "docs", "bb_pick.html")
MIN_N = 8


def sector_kinds(rows, W):
    """(섹터, 출처) -> 이번 주 분류. 섹터별 볼린저 추세 페이지 JS agg()와 같은 규칙(시총·시장 필터 없음)."""
    by = {}
    for r in rows:
        by.setdefault((r["s"], r["u"]), []).append(r)
    out = {}
    for key, rs in by.items():
        def at(i):
            u = sum(1 for r in rs if r["L"][i] == "u")
            d = sum(1 for r in rs if r["L"][i] == "d")
            f = sum(1 for r in rs if r["L"][i] in "fr")
            n = u + d + f
            return n, (u / n * 100 if n else None), (d / n * 100 if n else None), (f / n * 100 if n else None)
        n, up, dn, fl = at(W - 1)
        n4, up4, dn4, _ = at(W - 5)
        if not n or n < MIN_N or up4 is None:
            k = "na"
            dd = None
        else:
            dd = (up - dn) - (up4 - dn4)
            k = "up" if up >= 50 else "dn" if (dn >= 50 and dd < 20) else "rb" if dd >= 20 else "fd" if dd <= -20 else "mx"
        out[key] = {"k": k, "n": n, "up": None if up is None else round(up), "fl": None if fl is None else round(fl),
                    "dn": None if dn is None else round(dn), "d4": None if dd is None else round(dd)}
    return out


def main():
    est = json.load(io.open(EST_PATH, encoding="utf-8"))
    bb = json.load(io.open(BB_PATH, encoding="utf-8"))
    W = len(bb["weeks"])
    SK = sector_kinds([r for r in bb["rows"] if r["s"] != "미분류"], W)
    B = {r["c"]: r for r in bb["rows"]}

    E = [r for r in est if r.get("fy3_vs_fy1_growth") is not None]
    E.sort(key=lambda r: -r["fy3_vs_fy1_growth"])
    out = []
    for i, r in enumerate(E, 1):
        c = str(r["code"]).lstrip("A")
        b = B.get(c)
        sk = SK.get((b["s"], b["u"])) if b and b["s"] != "미분류" else None
        e5 = lambda v: None if v is None else round(v / 1e5)          # 천원 -> 억원
        p1 = lambda v: None if v is None else round(v, 1)
        out.append({
            "rk": i, "c": c, "n": r["name"], "es": r.get("sector"),
            "g12": p1(r.get("fy2_vs_fy1_growth")), "g23": p1(r.get("fy3_vs_fy2_growth")), "g13": p1(r["fy3_vs_fy1_growth"]),
            "o1": e5(r.get("fy1")), "o2": e5(r.get("fy2")), "o3": e5(r.get("fy3")),
            "w1": p1(r.get("fy1_1w")), "w2": p1(r.get("fy2_1w")), "w3": p1(r.get("fy3_1w")),
            "cap": None if r.get("mktcap") is None else round(r["mktcap"] / 1e8),
            "ed": r.get("latest_date"),
            # 볼린저(없으면 None)
            "s": b["s"] if b else None, "u": b["u"] if b else None, "m": b["m"] if b else None,
            "L": b["L"] if b else None, "td": b["L"][-1] if b else None,
            "tr": b.get("tr") if b else None, "tw": b.get("tw") if b else None,
            "pb": b.get("pb") if b else None, "pm": b.get("pm") if b else None, "pp": b.get("pp") if b else None,
            "sk": sk["k"] if sk else "na", "sup": sk["up"] if sk else None, "sfl": sk["fl"] if sk else None,
            "sdn": sk["dn"] if sk else None, "sd4": sk["d4"] if sk else None,
        })
    ed = max((r["ed"] for r in out if r["ed"]), default="-")
    data = {"rows": out, "asof": bb["asof"], "est_asof": ed, "weeks": bb["weeks"], "dates": bb["dates"], "wi": bb["wi"],
            "wl": bb["wl"], "ver": datetime.now().strftime("%Y%m%d%H%M"), "n_est": len(est)}
    html = TEMPLATE.replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":"))) \
        .replace("__ASOF__", bb["asof"]).replace("__EASOF__", str(ed)).replace("__UPDATED__", datetime.now().strftime("%Y-%m-%d %H:%M"))
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        f.write(html)
    top = out[:200]
    ok = [r for r in top if r["sk"] in ("up", "rb", "mx") and r["td"] in ("u", "f", "r")]
    na = [r for r in ok if r["td"] == "u" and r["pb"] is not None and 40 <= r["pb"] <= 60]
    nb = [r for r in ok if r["sk"] == "rb" and r["pb"] is not None and r["pb"] <= 20]
    print(f"성장률 순위 {len(out)}종목(추정치 {ed}, 볼린저 {bb['asof']}) | 상위200 통과 {len(ok)} -> A {len(na)} · B {len(nb)} | 저장 완료: {OUT_PATH} ({len(html) // 1024}KB)")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>추정치 × 볼린저 선별</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<style>
  body { font-family: -apple-system, "Malgun Gothic", sans-serif; background:#0f1115; color:#e6e6e6; margin:0; padding:24px; }
  a.back { color:#4dabf7; font-size:13px; text-decoration:none; }
  h1 { font-size:20px; margin:8px 0 4px 0; }
  .updated { color:#9aa0a6; font-size:13px; margin-bottom:14px; }
  .ctl { display:flex; gap:12px; flex-wrap:wrap; align-items:center; font-size:12px; color:#c9ccd1; }
  .ctl input[type=number], .ctl select { background:#0f1115; color:#e6e6e6; border:1px solid #2a2e37; border-radius:6px; padding:5px 7px; font-family:inherit; font-size:12px; width:70px; }
  .ctl label { white-space:nowrap; } .ctl .grp { display:inline-flex; gap:8px; align-items:center; border:1px solid #23262e; border-radius:8px; padding:4px 8px; }
  .box { background:#12151b; border:1px solid #23262e; border-radius:12px; padding:14px 16px; margin-bottom:16px; }
  .box h2 { font-size:16px; margin:0 0 4px 0; } .desc { font-size:12px; color:#9aa0a6; margin-bottom:8px; line-height:1.6; }
  .funnel { display:flex; gap:6px; flex-wrap:wrap; align-items:center; font-size:12px; color:#9aa0a6; margin-top:10px; }
  .funnel .st { background:#1a1d24; border:1px solid #23262e; border-radius:8px; padding:6px 10px; } .funnel .st b { color:#e6e6e6; font-size:15px; margin-left:4px; }
  .funnel .ar { color:#4a4f5a; }
  .tblwrap { overflow-x:auto; }
  table { border-collapse:collapse; width:100%; font-size:12px; }
  th, td { padding:5px 7px; border-bottom:1px solid #23262e; text-align:right; white-space:nowrap; }
  th:nth-child(2), td:nth-child(2), th:nth-child(3), td:nth-child(3) { text-align:left; }
  th { color:#9aa0a6; font-weight:normal; cursor:pointer; position:sticky; top:0; background:#12151b; z-index:1; } th.sorted { color:#4dabf7; }
  tr.sr { cursor:pointer; } tr.sr:hover { background:#1a1f28; }
  .pos { color:#ff8787; } .neg { color:#74a7ff; } .sub { color:#7c828b; }
  .tag { display:inline-block; padding:1px 8px; border-radius:999px; font-size:11px; }
  .k_up { background:#c92a2a; color:#fff; } .k_rb { background:#5c2b2b; color:#ffc9c9; } .k_mx { background:#2a2e37; color:#c9ced6; }
  .k_fd { background:#1f3256; color:#c5d8ff; } .k_dn { background:#1c5bd6; color:#fff; } .k_na { background:#1a1d24; color:#6b7280; }
  .tu { background:#5c2b2b; color:#ffc9c9; } .tf { background:#2a2e37; color:#c9ced6; } .tdn { background:#1f3256; color:#c5d8ff; } .trb { background:#3b2f4a; color:#e5dbff; }
  .pbbar { display:inline-block; position:relative; width:70px; height:8px; background:#23262e; border-radius:3px; vertical-align:middle; margin-right:5px; }
  .pbbar i { position:absolute; top:-2px; width:3px; height:12px; border-radius:1px; } .pbbar s { position:absolute; left:50%; top:0; width:1px; height:8px; background:#ffa94d; }
  .pbbar u { position:absolute; top:0; height:8px; background:#3b2f4a; text-decoration:none; }
  .two { display:grid; grid-template-columns:1fr 1fr; gap:14px; align-items:start; } .two .box { min-width:0; }
  @media (max-width: 1400px) { .two { grid-template-columns:1fr; } }
  details.box summary { cursor:pointer; font-size:15px; } details.box[open] summary { margin-bottom:8px; }
  #ov { display:none; position:fixed; inset:0; background:rgba(0,0,0,.7); z-index:50; overflow:auto; } #ov.open { display:block; }
  #pn { background:#12151b; border:1px solid #2a2e37; border-radius:12px; max-width:1000px; margin:30px auto; padding:16px 18px; }
  #pn h2 { font-size:17px; margin:0 0 4px 0; } #pn .info { font-size:12px; color:#9aa0a6; margin-bottom:10px; line-height:1.6; }
  .phead { display:flex; justify-content:space-between; align-items:flex-start; gap:10px; flex-wrap:wrap; }
  .pbtn button, .pbtn a { background:#2a2e37; color:#e6e6e6; border:0; border-radius:6px; padding:6px 12px; cursor:pointer; margin-left:4px; font-family:inherit; font-size:12px; text-decoration:none; display:inline-block; }
  .cw { position:relative; height:110px; } .cw.big { height:360px; } .lg { font-size:11px; color:#9aa0a6; margin:4px 0 8px 0; line-height:1.7; } .lg b { font-weight:normal; }
  .note { font-size:12px; color:#9aa0a6; line-height:1.7; background:#12151b; border:1px solid #23262e; border-radius:12px; padding:14px 16px; }
  .note table { width:auto; margin:6px 0; } .note td, .note th { padding:3px 10px; text-align:left; }
  @media (max-width: 640px) { body { padding:14px; } }
</style>
</head>
<body>
<a class="back" href="index.html">&larr; 홈</a>
<h1>추정치 × 볼린저 선별</h1>
<div class="updated">추정치 기준 __EASOF__ · 볼린저 기준 __ASOF__(주봉 20주) · 갱신 __UPDATED__</div>

<div class="box">
  <div class="ctl">
    <span class="grp">① 2026→2028 영업이익 성장률 상위 <input type="number" id="topn" value="200" min="10" step="10">위</span>
    <span class="grp">② 섹터 분류 <label><input type="checkbox" class="skf" value="up" checked>상승 추세</label><label><input type="checkbox" class="skf" value="rb" checked>반등</label><label><input type="checkbox" class="skf" value="mx" checked>완만</label><label><input type="checkbox" class="skf" value="fd">꺾임</label><label><input type="checkbox" class="skf" value="dn">하락 추세</label></span>
    <span class="grp">③ 종목 밴드 상승·완만(반등 포함)</span>
    <span class="grp">A 중심선 근처 %B <input type="number" id="alo" value="40" step="5"> ~ <input type="number" id="ahi" value="60" step="5"></span>
    <span class="grp">B 섹터 반등 + 하단 근처 %B ≤ <input type="number" id="bhi" value="20" step="5"></span>
    <label>시총 <select id="cap" style="width:auto"><option value="0">전체</option><option value="1000">1,000억+</option><option value="2000">2,000억+</option><option value="5000">5,000억+</option></select></label>
  </div>
  <div class="funnel" id="funnel"></div>
</div>

<div class="two">
  <div class="box"><h2><span class="tag tu">상승</span> A · 상승 추세 + 중심선 근처 <span class="sub" id="cA"></span></h2>
    <div class="desc">종목 밴드가 상승(방향 점수 +0.25 이상)인데 종가가 중심선 근처(%B 40~60)까지 내려와 있는 종목 - 올라가는 밴드 안에서 쉬는 자리</div>
    <div class="tblwrap"><table id="tA"></table></div></div>
  <div class="box"><h2><span class="tag k_rb">섹터 반등</span> B · 반등 섹터 안 하단 근처 종목 <span class="sub" id="cB"></span></h2>
    <div class="desc">섹터 볼린저 분류가 '반등'인 섹터에서, 종목 밴드는 상승·완만이고 종가가 밴드 하단 근처(%B 20 이하, 하단 아래 포함)인 종목 - 섹터는 돌아서는데 아직 아래에 있는 종목</div>
    <div class="tblwrap"><table id="tB"></table></div></div>
</div>
<div class="box"><h2><span class="tag trb">반등</span> 참고 · 하단에서 올라오는 중 <span class="sub" id="cR"></span></h2>
  <div class="desc">종목 밴드 '반등'(완만인데 지난 4주 안에 %B 20 이하였다가 지금 30~60으로 올라오는 중) - 섹터는 ②에서 고른 분류 전체, B에 든 종목은 뺌</div>
  <div class="tblwrap"><table id="tR"></table></div></div>
<details class="box"><summary>그 밖 통과 종목 <span class="sub" id="cC"></span> <span class="sub" style="font-size:12px">· ①②③은 통과했지만 A·B·참고 자리는 아닌 종목</span></summary>
  <div class="tblwrap"><table id="tC"></table></div></details>

<div id="ov"><div id="pn">
  <div class="phead"><div><h2 id="pt"></h2><div class="info" id="pi"></div></div>
    <div class="pbtn"><button id="pv">← 이전</button><button id="nx">다음 →</button><a id="full" target="_blank">봉 차트·기간 조절 ↗</a><button id="cl">닫기</button></div></div>
  <div class="cw big"><canvas id="pc"></canvas></div>
  <div class="lg"><b style="color:#e6e6e6">━ 주봉 종가</b> · <b style="color:#ffa94d">┅ 20주 중심선</b> · <b style="color:#748ffc">━ 상단·하단(±2σ)</b> ·
    아래 막대 = 그 주 밴드 방향(<b style="color:#ff8787">빨강 상승</b> / 회색 완만 / <b style="color:#74a7ff">파랑 하락</b>)</div>
  <div class="cw"><canvas id="pc2"></canvas></div>
</div></div>

<div class="note">
  <b>순서</b> ① 이익추정치 상향 트래커의 <b>2026→2028(2년 합산) 영업이익 성장률</b> 높은 순(숫자로 나오는 종목만, 흑자전환 등 상태 표시 종목 제외 · 순위는 섹터·시총 필터 없이 전체에서 매김) →
  ② <b>섹터 볼린저 분류</b>(섹터별 볼린저 추세 페이지와 같은 규칙, 시총 전체 기준, 우리 유니버스 섹터·네이버 섹터 따로) →
  ③ <b>종목 밴드 방향</b>이 상승 또는 완만(반등 포함, 하락 제외) → A(상승 + 중심선 근처)·B(섹터 반등 + 하단 근처)로 나눔. B는 2026-12-15 사용자 요청으로 '섹터 반등 + 밴드 하단 종목'으로 바꿈(전 B였던 '하단에서 올라오는 중'은 참고 칸).<br>
  밴드 방향 = (20주 중심선 − 4주 전 중심선) ÷ 최근 20주 평균 σ: +0.25 이상 상승, −0.25 이하 하락, 그 사이 완만. %B = (종가 − 하단) ÷ (상단 − 하단) × 100(50 = 중심선).<br>
  <b>검증</b>(2011~2026 전종목 주봉, 추정치 조건 없이 볼린저 자리만, 이후 13주 시장 대비 초과수익 %p):
  <table><tr><th>자리</th><th>전체 중 비중</th><th>13주 초과</th><th>2011~17</th><th>2018~26</th></tr>
  <tr><td>A 상승 + %B 40~60</td><td>5.2%</td><td>+0.30</td><td>+0.05</td><td>+0.48</td></tr>
  <tr><td>B 섹터 반등 + 상승·완만 + %B ≤20</td><td>0.6%</td><td>−0.46</td><td>−0.43</td><td>−0.48</td></tr>
  <tr><td>참고: 섹터 반등 + %B ≤20(하락 밴드 포함)</td><td>1.6%</td><td>+0.22</td><td>+0.25</td><td>+0.21</td></tr>
  <tr><td>참고 반등(완만, 하단에서 올라오는 중)</td><td>2.0%</td><td>+0.75</td><td>+0.70</td><td>+0.78</td></tr>
  <tr><td>참고 반등 중 섹터도 반등</td><td>0.3%</td><td>+1.18</td><td>+1.92</td><td>+0.92</td></tr>
  <tr><td>참고: 같은 모양인데 밴드가 하락(%B 30~50)</td><td>3.6%</td><td>−0.36</td><td>−0.82</td><td>−0.12</td></tr>
  <tr><td>참고: 상승 + 상단(%B 80+)</td><td>12.5%</td><td>+0.40</td><td>+0.62</td><td>+0.23</td></tr></table>
  두 자리 모두 차이 폭은 작습니다(종목 하나의 13주 수익률 흩어짐에 비하면 미미). 추정치 조건까지 넣은 과거 검증은 과거 컨센서스 데이터가 없어 하지 못했습니다.
  종목을 누르면 주봉 볼린저 밴드가 열립니다.
</div>

<script>
const D = __DATA__;
const $ = id => document.getElementById(id);
const W = D.weeks.length;
const K = {up:['상승 추세','k_up'], rb:['반등','k_rb'], mx:['완만','k_mx'], fd:['꺾임','k_fd'], dn:['하락 추세','k_dn'], na:['종목 부족','k_na']};
const TD = {u:['상승','tu'], r:['반등','trb'], f:['완만','tf'], d:['하락','tdn'], '-':['-','k_na']};
const ST = {A:{k:'rk', d:1}, B:{k:'rk', d:1}, R:{k:'rk', d:1}, C:{k:'rk', d:1}};
let SETS = {A:[], B:[], R:[], C:[]}, CURL = [], SI = -1, pch = null, pch2 = null;
const pc = (v, d=0) => v==null||isNaN(v) ? '<span class="sub">-</span>' : `<span class="${v>0?'pos':v<0?'neg':''}">${v>0?'+':''}${v.toFixed(d)}</span>`;
const num = v => v==null ? '<span class="sub">-</span>' : v.toLocaleString();
const gr = v => v==null ? '<span class="sub">-</span>' : (v >= 1000 ? `<span class="pos">+${Math.round(v).toLocaleString()}%</span>` : pc(v, 0) + '%');

function pbBar(r) {
  if (r.pb == null) return '<span class="sub">-</span>';
  const x = v => Math.max(0, Math.min(100, v));
  const lo = r.pm != null ? x(r.pm) : null;
  return `<span class="pbbar">${lo!=null && r.td==='r' ? `<u style="left:${lo}%;width:${Math.max(0, x(r.pb)-lo)}%"></u>` : ''}<s></s>`
    + `${lo!=null && r.td==='r' ? `<i style="left:calc(${lo}% - 1px);background:#74a7ff"></i>` : ''}<i style="left:calc(${x(r.pb)}% - 1px);background:#e6e6e6"></i></span>${r.pb.toFixed(0)}`;
}
function render() {
  const N = +$('topn').value || 200, cap = +$('cap').value, alo = +$('alo').value, ahi = +$('ahi').value, bhi = +$('bhi').value;
  const sks = [...document.querySelectorAll('.skf:checked')].map(e => e.value);
  const top = D.rows.slice(0, N).filter(r => !cap || (r.cap != null && r.cap >= cap));
  const s2 = top.filter(r => sks.includes(r.sk));
  const s3 = s2.filter(r => ['u','f','r'].includes(r.td));
  SETS.A = s3.filter(r => r.td==='u' && r.pb!=null && r.pb >= alo && r.pb <= ahi);
  SETS.B = s3.filter(r => r.sk==='rb' && r.pb!=null && r.pb <= bhi);
  SETS.R = s3.filter(r => r.td==='r' && !SETS.B.includes(r));
  SETS.C = s3.filter(r => !SETS.A.includes(r) && !SETS.B.includes(r) && !SETS.R.includes(r));
  const nNoBB = top.filter(r => !r.L).length;
  $('funnel').innerHTML = `<span class="st">추정치 성장률 순위 대상<b>${D.rows.length}</b></span><span class="ar">→</span>`
    + `<span class="st">① 상위 ${N}위${cap ? ` · 시총 ${cap.toLocaleString()}억+` : ''}<b>${top.length}</b></span><span class="ar">→</span>`
    + `<span class="st">② 섹터 통과<b>${s2.length}</b></span><span class="ar">→</span><span class="st">③ 종목 밴드 통과<b>${s3.length}</b></span><span class="ar">→</span>`
    + `<span class="st"><span class="tag tu">A</span><b>${SETS.A.length}</b></span><span class="st"><span class="tag k_rb">B</span><b>${SETS.B.length}</b></span><span class="st">참고 반등<b>${SETS.R.length}</b></span><span class="st">그 밖<b>${SETS.C.length}</b></span>`
    + (nNoBB ? `<span class="sub">· 볼린저 데이터 없는 종목 ${nNoBB}개(상장 20주 미만 등)는 ②에서 빠짐</span>` : '');
  ['A','B','R','C'].forEach(t => drawT(t));
}
const COLS = [['rk','순위'],['n','종목'],['s','섹터'],['sk','섹터 분류'],['td','밴드'],['tr','방향 점수'],['tw','지속(주)'],['pb','%B'],['pm','4주 최저 %B'],
  ['g13','26→28'],['g12','26→27'],['g23','27→28'],['o1','26E OP'],['o3','28E OP'],['w1','26E 1주'],['w2','27E 1주'],['cap','시총(억)']];
function drawT(t) {
  const st = ST[t], L = SETS[t].slice();
  L.sort((a,b) => { let x = a[st.k], y = b[st.k];
    if (typeof x === 'string' || typeof y === 'string') return String(x??'').localeCompare(String(y??''),'ko') * st.d;
    if (x==null && y==null) return 0; if (x==null) return 1; if (y==null) return -1; return (x - y) * st.d; });
  $('c'+t).textContent = `· ${L.length}종목`;
  let h = '<tr>' + COLS.map(([k,l]) => `<th data-k="${k}" class="${k===st.k?'sorted':''}">${l}${k===st.k?(st.d<0?' ▼':' ▲'):''}</th>`).join('') + '</tr>';
  L.forEach((r, j) => { const sk = K[r.sk] || K.na, td = TD[r.td] || TD['-'];
    h += `<tr class="sr" data-j="${j}"><td>${r.rk}</td><td><b>${r.n}</b> <span class="sub">${r.c}</span></td>
      <td>${r.s ?? '-'} <span class="sub">${r.u===1?'U':r.u===0?'N':''}</span></td>
      <td><span class="tag ${sk[1]}" title="섹터 상승 ${r.sup??'-'}% · 완만 ${r.sfl??'-'}% · 하락 ${r.sdn??'-'}% · 순 4주 변화 ${r.sd4??'-'}%p">${sk[0]}</span></td>
      <td><span class="tag ${td[1]}">${td[0]}</span></td><td>${pc(r.tr, 2)}</td><td>${r.tw ?? '-'}</td><td style="text-align:left">${pbBar(r)}</td><td>${r.pm==null?'-':r.pm.toFixed(0)}</td>
      <td>${gr(r.g13)}</td><td>${gr(r.g12)}</td><td>${gr(r.g23)}</td><td>${num(r.o1)}</td><td>${num(r.o3)}</td><td>${pc(r.w1,1)}</td><td>${pc(r.w2,1)}</td><td>${num(r.cap)}</td></tr>`; });
  if (!L.length) h += `<tr><td colspan="${COLS.length}" class="sub" style="text-align:center;padding:14px">해당 종목 없음</td></tr>`;
  $('t'+t).innerHTML = h;
  document.querySelectorAll(`#t${t} th`).forEach(th => th.onclick = () => { const k = th.dataset.k;
    if (k === st.k) st.d = -st.d; else { st.k = k; st.d = ['rk','n','s','sk','td','pm'].includes(k) ? 1 : -1; } drawT(t); });
  document.querySelectorAll(`#t${t} tr.sr`).forEach(tr => tr.onclick = () => { CURL = L; openStock(+tr.dataset.j); });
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
  const sc = Array(L).fill(null);
  for (let i = 0; i < L; i++) { if (mid[i]==null || i < 4 || mid[i-4]==null) continue;
    let s = 0, m = 0; for (let j = Math.max(0, i - n + 1); j <= i; j++) if (sd[j] != null) { s += sd[j]; m++; }
    if (m >= 10 && s > 0) sc[i] = (mid[i] - mid[i-4]) / (s / m); }
  return {mid, up, lo, sc};
}
function openStock(j) {
  if (j < 0 || j >= CURL.length) return; SI = j; const r = CURL[j];
  loadJ(r).then(c => {
    const b = bandsW(c, 20, 2), lab = D.wl.map(d => d.slice(2)), t = TD[r.td] || TD['-'], sk = K[r.sk] || K.na;
    $('pt').innerHTML = `${r.n} <span class="sub" style="font-size:13px">${r.c} · ${r.m==='P'?'코스피':'코스닥'} · ${r.s ?? '-'}</span> 밴드 <span class="tag ${t[1]}">${t[0]}</span> 섹터 <span class="tag ${sk[1]}">${sk[0]}</span>`;
    const last = c.length - 1, f = v => v==null ? '-' : Math.round(v).toLocaleString();
    $('pi').innerHTML = `추정치 순위 ${r.rk}위 · 26→28 ${r.g13==null?'-':(r.g13>0?'+':'')+Math.round(r.g13).toLocaleString()+'%'} · 26E OP ${num(r.o1)}억 → 28E ${num(r.o3)}억<br>`
      + `방향 점수 ${r.tr==null?'-':(r.tr>0?'+':'')+r.tr.toFixed(2)} · ${r.tw ?? '-'}주째 · %B ${r.pb==null?'-':r.pb.toFixed(0)} (지난주 ${r.pp==null?'-':r.pp.toFixed(0)}, 지난 4주 최저 ${r.pm==null?'-':r.pm.toFixed(0)}) · 주 종가 ${f(c[last])}`
      + ` · 상단 ${f(b.up[last])} / 중심 ${f(b.mid[last])} / 하단 ${f(b.lo[last])}` + (r.cap!=null ? ` · 시총 ${r.cap.toLocaleString()}억` : '') + ` · ${j+1} / ${CURL.length}`;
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
['topn','cap','alo','ahi'].forEach(id => $(id).addEventListener('input', render));
document.querySelectorAll('.skf').forEach(e => e.addEventListener('change', render));
render();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
