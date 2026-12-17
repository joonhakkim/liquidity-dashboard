"""
희망가 괴리율 페이지(docs/gap.html) - 2026-12-17 사용자 요청(바탕화면 '성장률 및 괴리율.xlsx'를 홈페이지로).
괴리율 = (현재가 - 희망가) / 현재가 (엑셀과 같은 식, 0 이하면 희망가 도달).
- 종목·기본 희망가·성장률: data/manual/gap_targets.csv (엑셀에서 옮김. 바꾸면 이 스크립트를 다시 실행)
- 현재가: docs/live/gap_prices.json (live_gap_prices.py, 장중 2시간마다)를 페이지가 읽음
- 희망가 수정: 페이지 안에서 고치면 그 브라우저(localStorage 'gap_targets_v1')에만 저장. 모두에게 적용하려면 '수정한 희망가 복사' 내용을 받아 csv에 반영.
- 기업명을 누르면 주봉 볼린저 밴드(20주·2σ, 선별 페이지와 같은 계산). 저장된 종가(docs/bollinger_stock_data, 전 거래일까지)에
  gap_prices.json 현재가를 이번 주 값으로 붙여 지금 기준으로 그린다. 날짜 표를 페이지에 넣으므로 build_sector_bb_trend.py 다음에
  매일 다시 빌드해야 한다(run_pipeline·run_band_evening에 연결).
"""
import json
import os
from datetime import datetime

import pandas as pd

BASE_DIR = os.path.join(os.path.dirname(__file__), "..")
CSV = os.path.join(BASE_DIR, "data", "manual", "gap_targets.csv")
PX = os.path.join(BASE_DIR, "docs", "live", "gap_prices.json")
BB = os.path.join(BASE_DIR, "data", "screening", "sector_bb_trend_rows.json")   # 날짜·주 번호 표
OUT = os.path.join(BASE_DIR, "docs", "gap.html")


LIST_DATE = "2026-12-17"   # 종목 목록·성장률 기준일(엑셀 저장일) - csv를 새 엑셀로 바꾸면 같이 고칠 것


def main():
    d = pd.read_csv(CSV, dtype={"code": str})
    rows = [{"r": int(x.rank), "s": x.sector, "n": x.name, "c": x.code.zfill(6), "t": float(x.target), "a": float(x.g27), "b": float(x.g28)}
            for x in d[["rank", "sector", "name", "code", "target", "g27", "g28"]].rename(columns={}).itertuples(index=False)]
    px = json.load(open(PX, encoding="utf-8"))
    bb = json.load(open(BB, encoding="utf-8"))
    cal = {"dates": bb["dates"], "wi": bb["wi"], "wl": bb["wl"], "ver": datetime.now().strftime("%Y%m%d%H%M")}
    html = (TEMPLATE.replace("__ROWS__", json.dumps(rows, ensure_ascii=False, separators=(",", ":")))
            .replace("__PX__", json.dumps(px, ensure_ascii=False, separators=(",", ":")))
            .replace("__CAL__", json.dumps(cal, separators=(",", ":")))
            .replace("__LISTDATE__", LIST_DATE))
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"저장 완료: {OUT} ({len(rows)}종목, 현재가 {px['built']})")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>희망가 괴리율</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<style>
  body { font-family: -apple-system, "Malgun Gothic", sans-serif; background:#0f1115; color:#e6e6e6; margin:0; padding:24px; }
  .wrap { max-width:1100px; margin:0 auto; }
  a.back { color:#4dabf7; font-size:13px; text-decoration:none; }
  h1 { font-size:20px; margin:8px 0 4px 0; }
  .updated { color:#9aa0a6; font-size:13px; margin-bottom:14px; line-height:1.6; }
  .updated b { color:#e6e6e6; font-weight:normal; }
  .cards { display:grid; grid-template-columns:repeat(5, 1fr); gap:10px; margin-bottom:14px; }
  .card { background:#12151b; border:1px solid #23262e; border-radius:10px; padding:10px 12px; cursor:pointer; font:inherit; color:inherit; text-align:left; }
  .card:hover { border-color:#3a404c; } .card.active { border-color:#4dabf7; }
  .card .l { font-size:12px; color:#9aa0a6; } .card .v { font-size:20px; margin-top:2px; }
  .ctl { display:flex; gap:8px; flex-wrap:wrap; align-items:center; margin-bottom:10px; }
  .ctl input, .ctl select, .ctl button { background:#12151b; color:#e6e6e6; border:1px solid #2a2e37; border-radius:6px; padding:7px 10px; font-family:inherit; font-size:13px; }
  .ctl button { cursor:pointer; } .ctl button:hover:not(:disabled) { background:#1a1f28; } .ctl button:disabled { color:#5a606b; cursor:default; }
  .ctl .sp { flex:1; }
  .msg { font-size:12px; color:#8ce99a; min-height:18px; margin-bottom:4px; }
  .box { background:#12151b; border:1px solid #23262e; border-radius:12px; padding:6px 10px; margin-bottom:16px; overflow-x:auto; }
  table { border-collapse:collapse; width:100%; font-size:13px; font-variant-numeric:tabular-nums; }
  th, td { padding:6px 9px; border-bottom:1px solid #23262e; text-align:right; white-space:nowrap; }
  th:nth-child(2), td:nth-child(2), th:nth-child(3), td:nth-child(3) { text-align:left; }
  th { color:#9aa0a6; font-weight:normal; cursor:pointer; font-size:12px; } th.sorted { color:#4dabf7; }
  tr.hit td { background:#14231a; }
  tbody tr:hover td { background:#1a1f28; }
  .pos { color:#ff8787; } .neg { color:#74a7ff; } .sub { color:#8a9099; }
  td input { width:92px; text-align:right; background:#0f1115; color:#e6e6e6; border:1px solid #2a2e37; border-radius:6px; padding:5px 7px; font:inherit; }
  td input:focus { outline:none; border-color:#4dabf7; } td input.ed { border-color:#ffa94d; color:#ffd8a8; } td input.bad { border-color:#ff6b6b; }
  .rs { background:none; border:0; color:#ffa94d; cursor:pointer; font-size:13px; padding:2px 4px; width:22px; } .rs.off { visibility:hidden; }
  .bar { display:inline-block; width:70px; height:6px; background:#23262e; border-radius:3px; margin-right:8px; vertical-align:middle; overflow:hidden; } .bar i { display:block; height:6px; background:#748ffc; }
  .mo { display:none; } .msg.err { color:#ff8787; }
  .tag { display:inline-block; padding:1px 8px; border-radius:999px; font-size:11px; background:#2b8a3e; color:#fff; margin-right:6px; }
  .nm { background:none; border:0; padding:0; color:inherit; font:inherit; font-weight:bold; cursor:pointer; } .nm:hover, .nm:focus-visible { color:#4dabf7; text-decoration:underline; }
  .tu { background:#5c2b2b; color:#ffc9c9; } .tf { background:#2a2e37; color:#c9ced6; } .tdn { background:#1f3256; color:#c5d8ff; } .trb { background:#3b2f4a; color:#e5dbff; }
  #ov { display:none; position:fixed; inset:0; background:rgba(0,0,0,.7); z-index:50; overflow:auto; } #ov.open { display:block; }
  #pn { background:#12151b; border:1px solid #2a2e37; border-radius:12px; max-width:1000px; margin:30px auto; padding:16px 18px; }
  #pn h2 { font-size:17px; margin:0 0 4px 0; } #pn .info { font-size:12px; color:#9aa0a6; margin-bottom:10px; line-height:1.7; } #pn .info b { color:#e6e6e6; font-weight:normal; }
  .phead { display:flex; justify-content:space-between; align-items:flex-start; gap:10px; flex-wrap:wrap; }
  .pbtn button, .pbtn a { background:#2a2e37; color:#e6e6e6; border:0; border-radius:6px; padding:6px 12px; cursor:pointer; margin-left:4px; font-family:inherit; font-size:12px; text-decoration:none; display:inline-block; }
  .cw { position:relative; height:110px; } .cw.big { height:360px; } .lg { font-size:11px; color:#9aa0a6; margin:4px 0 8px 0; line-height:1.7; } .lg b { font-weight:normal; }
  .note { font-size:12px; color:#9aa0a6; line-height:1.8; background:#12151b; border:1px solid #23262e; border-radius:12px; padding:12px 16px; }
  @media (max-width: 720px) { body { padding:12px; } .cards { grid-template-columns:repeat(2, 1fr); } .ctl .sp { display:none; } th, td { padding:6px 3px; } .box { padding:6px; } .bar { display:none; } td input { width:70px; font-size:16px; padding:5px 4px; } .rs { width:18px; padding:2px 0; }
    th:nth-child(1), td:nth-child(1):not([colspan]), th:nth-child(2), td:nth-child(2), th:nth-child(5), td:nth-child(5), th:nth-child(7), td:nth-child(7), th:nth-child(8), td:nth-child(8) { display:none; } .mo { display:inline; } #pn { margin:0; border-radius:0; padding:12px; } .cw.big { height:300px; } .pbtn button, .pbtn a { margin:0 4px 4px 0; } }
</style>
</head>
<body><div class="wrap">
<a class="back" href="index.html">&larr; 홈</a>
<h1>희망가 괴리율</h1>
<div class="updated">현재가 <b id="pts"></b> · 거래일 09·11·13·15시와 장 마감 뒤, 저녁 8시 이후에 자동 갱신 · 종목·성장률 __LISTDATE__ 기준</div>

<div class="cards" id="cards"></div>
<div class="ctl">
  <input id="q" type="search" placeholder="종목명 검색" aria-label="종목명 검색">
  <select id="sec" aria-label="섹터"></select>
  <span class="sp"></span>
  <button id="copy">수정한 희망가 복사</button>
  <button id="csv">CSV 내려받기</button>
  <button id="reset">수정 전부 되돌리기</button>
</div>
<div class="msg" id="msg" role="status"></div>
<div class="box"><table><thead><tr id="hd"></tr></thead><tbody id="tb"></tbody></table></div>

<div id="ov"><div id="pn" role="dialog" aria-modal="true" aria-labelledby="pt">
  <div class="phead"><div><h2 id="pt"></h2><div class="info" id="pi"></div></div>
    <div class="pbtn"><button id="pv">← 이전</button><button id="nx">다음 →</button><a id="full" target="_blank">봉 차트·기간 조절 ↗</a><button id="cl">닫기</button></div></div>
  <div class="cw big"><canvas id="pc"></canvas></div>
  <div class="lg"><b style="color:#e6e6e6">━ 주봉 종가</b>(마지막 점 = 현재가) · <b style="color:#ffa94d">┅ 20주 중심선</b> · <b style="color:#748ffc">━ 상단·하단(±2σ)</b> · <b style="color:#69db7c">┅ 희망가</b> ·
    아래 막대 = 그 주 밴드 방향(<b style="color:#ff8787">빨강 상승</b> / 회색 완만 / <b style="color:#74a7ff">파랑 하락</b>)</div>
  <div class="cw"><canvas id="pc2"></canvas></div>
</div></div>

<div class="note">
  <b>볼린저 밴드</b>: 기업명을 누르면 주봉 20주·2σ 밴드가 열립니다. 마지막 점은 위에 적힌 시각의 현재가이고, %B는 밴드 안 위치(0 = 하단, 50 = 중심선, 100 = 상단)입니다.<br>
  <b>괴리율</b> = (현재가 − 희망가) ÷ 현재가. 현재가에서 이만큼 내려오면 희망가이고, 0% 이하면 이미 희망가에 도달한 것입니다.<br>
  <b>희망가 수정</b>: 칸을 눌러 숫자를 바꾸고 Enter를 누르면 괴리율이 바로 다시 계산됩니다. 수정한 칸은 주황색이고 ↺를 누르면 원래 값으로 돌아갑니다.<br>
  수정한 값은 <b>이 브라우저에만</b> 저장됩니다. 다른 PC·휴대폰이나 다른 사람 화면에는 보이지 않습니다.<br>
  <b>27년·28년</b>은 영업이익 추정치의 전년 대비 성장률입니다. 순위 번호는 원본 엑셀 그대로라 중간에 빠진 번호가 있습니다.<span class="mo"> 휴대폰 화면에서는 순위·섹터·등락률·성장률 열을 숨깁니다(가로로 돌리거나 PC에서 보세요).</span>
</div>
</div>
<script>
const ROWS = __ROWS__;
let PX = __PX__;
const D = __CAL__;
const KEY = 'gap_targets_v1';
const $ = id => document.getElementById(id);
let ED = {};
try { ED = JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) { ED = {}; }
ROWS.forEach(r => { if (ED[r.c] === r.t) delete ED[r.c]; });
let sk = 'r', sd = 1, bk = '';
const won = v => v == null ? '-' : Math.round(v).toLocaleString();
const tgt = r => ED[r.c] != null ? ED[r.c] : r.t;
const price = r => PX.px[r.c] ? PX.px[r.c][0] : null;
const ret = r => PX.px[r.c] ? PX.px[r.c][1] : null;
const gap = r => { const p = price(r); return p ? (p - tgt(r)) / p * 100 : null; };
const BK = [['', '전체', () => true], ['h', '희망가 도달', g => g != null && g <= 0], ['a', '10% 이내', g => g > 0 && g <= 10], ['b', '10~20%', g => g > 10 && g <= 20], ['c', '20% 초과', g => g > 20]];
const COLS = [['r','순위'],['s','섹터'],['n','기업명'],['p','현재가'],['d','등락률'],['t','희망가'],['a','27년'],['b','28년'],['g','괴리율']];
const val = {r:r=>r.r, s:r=>r.s, n:r=>r.n, p:price, d:ret, t:tgt, a:r=>r.a, b:r=>r.b, g:gap};
const sign = v => v == null ? '<span class="sub">-</span>' : `<span class="${v>0?'pos':v<0?'neg':''}">${v>0?'+':''}${v.toFixed(2)}%</span>`;
const gr = v => `<span class="${v<0?'neg':''}">${Math.round(v*100).toLocaleString()}%</span>`;
const gapHtml = g => g == null ? '-' : (g <= 0 ? '<span class="tag">도달</span>' : `<span class="bar"><i style="width:${Math.min(100, g*2)}%"></i></span>`) + g.toFixed(1) + '%';
function save() { try { localStorage.setItem(KEY, JSON.stringify(ED)); return true; } catch (e) { $('msg').textContent = '이 브라우저에서는 저장이 막혀 있어 새로고침하면 수정이 사라집니다'; return false; } }
function cards() {
  $('cards').innerHTML = BK.map(([k,l,f]) => `<button class="card ${bk===k?'active':''}" data-k="${k}"><div class="l">${l}</div><div class="v">${ROWS.filter(r => f(gap(r))).length}</div></button>`).join('');
  document.querySelectorAll('.card').forEach(e => e.onclick = () => { bk = e.dataset.k; render(); });
  const n = Object.keys(ED).length;
  $('copy').disabled = $('reset').disabled = !n; $('copy').textContent = n ? `수정한 희망가 복사 (${n})` : '수정한 희망가 복사';
  $('pts').textContent = PX.built;
}
function list() {
  const q = $('q').value.trim().toLowerCase(), s = $('sec').value, f = BK.find(b => b[0] === bk)[2];
  return ROWS.filter(r => (!q || r.n.toLowerCase().includes(q)) && (!s || r.s === s) && f(gap(r))).sort((x, y) => {
    const a = val[sk](x), b = val[sk](y); if (a == null) return 1; if (b == null) return -1;
    return (typeof a === 'string' ? a.localeCompare(b, 'ko') : a - b) * sd || x.r - y.r; });
}
function render() {
  cards();
  $('hd').innerHTML = COLS.map(([k,l]) => `<th data-k="${k}" class="${k===sk?'sorted':''}">${l}${k===sk?(sd>0?' ▲':' ▼'):''}</th>`).join('');
  document.querySelectorAll('#hd th').forEach(t => t.onclick = () => { const k = t.dataset.k; if (k === sk) sd = -sd; else { sk = k; sd = (k==='a'||k==='b'||k==='d'||k==='p') ? -1 : 1; } render(); });
  const L = list();
  $('tb').innerHTML = L.map(r => { const g = gap(r);
    return `<tr data-c="${r.c}" class="${g!=null&&g<=0?'hit':''}"><td class="sub">${r.r}</td><td class="sub">${r.s}</td><td><button class="nm" title="볼린저 밴드 보기">${r.n}</button></td><td>${won(price(r))}</td><td>${sign(ret(r))}</td>
      <td><button class="rs ${ED[r.c]!=null?'':'off'}" title="원래 값 ${won(r.t)}으로" aria-label="${r.n} 희망가 되돌리기">↺</button><input inputmode="numeric" class="${ED[r.c]!=null?'ed':''}" value="${won(tgt(r))}" aria-label="${r.n} 희망가"></td>
      <td>${gr(r.a)}</td><td>${gr(r.b)}</td><td class="g">${gapHtml(g)}</td></tr>`; }).join('') || '<tr><td colspan="9" class="sub" style="text-align:center;padding:20px">조건에 맞는 종목이 없습니다</td></tr>';
}
// 수정한 줄만 바꾼다(입력 중에 줄 순서가 바뀌지 않게, 다시 정렬은 제목을 누를 때)
function paint(tr, r) {
  const g = gap(r), e = ED[r.c] != null, i = tr.querySelector('input');
  i.value = won(tgt(r)); i.className = e ? 'ed' : ''; tr.querySelector('.rs').classList.toggle('off', !e);
  tr.querySelector('.g').innerHTML = gapHtml(g); tr.classList.toggle('hit', g != null && g <= 0); cards();
}
const rowOf = el => { const tr = el.closest('tr'); return [tr, ROWS.find(r => r.c === tr.dataset.c)]; };
$('tb').addEventListener('change', e => { if (e.target.tagName !== 'INPUT') return;
  const [tr, r] = rowOf(e.target), v = Number(e.target.value.replace(/[,\s원]/g, ''));
  if (!(v > 0) || !isFinite(v)) { e.target.classList.add('bad'); $('msg').className = 'msg err'; $('msg').textContent = `${r.n}: 0보다 큰 숫자를 넣어 주세요`; return; }
  $('msg').className = 'msg'; $('msg').textContent = '';
  if (v === r.t) delete ED[r.c]; else ED[r.c] = v;
  if (save()) $('msg').textContent = `${r.n} 희망가 ${won(v)}원 저장됨`;
  paint(tr, r); });
$('tb').addEventListener('keydown', e => { if (e.target.tagName === 'INPUT' && e.key === 'Enter') e.target.blur(); });
$('tb').addEventListener('focusin', e => { if (e.target.tagName === 'INPUT') e.target.select(); });
$('tb').addEventListener('click', e => { if (e.target.classList.contains('nm')) { CURL = [...document.querySelectorAll('#tb tr[data-c]')].map(t => ROWS.find(r => r.c === t.dataset.c)); openStock(CURL.indexOf(rowOf(e.target)[1])); return; }
  if (!e.target.classList.contains('rs')) return; const [tr, r] = rowOf(e.target); delete ED[r.c]; save(); $('msg').textContent = `${r.n} 희망가를 ${won(r.t)}원으로 되돌림`; paint(tr, r); });
$('copy').onclick = () => { const t = ROWS.filter(r => ED[r.c] != null).map(r => `${r.n}\t${won(r.t)} → ${won(ED[r.c])}`).join('\n');
  (navigator.clipboard ? navigator.clipboard.writeText(t) : Promise.reject()).then(() => $('msg').textContent = '수정한 희망가를 복사했습니다').catch(() => prompt('아래 내용을 복사하세요', t)); };
$('csv').onclick = () => { const L = list(), q = v => `"${String(v).replace(/"/g, '""')}"`;
  const t = '\ufeff' + [['순위','섹터','기업명','종목코드','현재가','희망가','27년','28년','괴리율(%)'], ...L.map(r => [r.r, q(r.s), q(r.n), `="${r.c}"`, price(r) ?? '', tgt(r), r.a, r.b, gap(r) == null ? '' : gap(r).toFixed(2)])].map(x => x.join(',')).join('\r\n');
  const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([t], {type:'text/csv'})); a.download = `희망가_괴리율_${PX.built.slice(0,10)}.csv`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000); };
$('reset').onclick = () => { if (!confirm(`수정한 희망가 ${Object.keys(ED).length}개를 모두 원래 값으로 되돌릴까요?`)) return; ED = {}; save(); $('msg').textContent = '모두 원래 값으로 되돌렸습니다'; render(); };
$('sec').innerHTML = '<option value="">전체 섹터</option>' + [...new Set(ROWS.map(r => r.s))].sort((a,b) => a.localeCompare(b,'ko')).map(s => `<option>${s}</option>`).join('');
$('q').oninput = $('sec').onchange = render;
function load() { fetch(`live/gap_prices.json?t=${Date.now()}`).then(x => x.ok ? x.json() : Promise.reject()).then(j => {
  if (!j.px || j.built <= PX.built) return; PX = j;
  if (document.activeElement && document.activeElement.closest('#tb')) { const a = document.activeElement; a.addEventListener('blur', () => setTimeout(render), {once:true}); cards(); } else render(); }).catch(() => {}); }
// ---- 종목 주봉 볼린저(추정치×볼린저 선별 페이지와 같은 계산 + 현재가를 이번 주 값으로) ----
let CURL = [], SI = -1, pch = null, pch2 = null;
const cache = {};
const monday = d => { const t = new Date(d + 'T00:00:00Z'); t.setUTCDate(t.getUTCDate() - (t.getUTCDay() + 6) % 7); return t.toISOString().slice(0, 10); };
function loadJ(r) {
  if (cache[r.c]) return Promise.resolve(cache[r.c]);
  return fetch(`bollinger_stock_data/${r.c}.json?t=${D.ver}`).then(x => x.ok ? x.json() : Promise.reject()).then(j => {
    const L = D.dates.length, e0 = j.d ? D.dates.indexOf(j.d) : L - 1, E = e0 < 0 ? L - 1 : e0;
    const c = Array(L).fill(null); j.c.forEach((v, i) => { const t = E - j.c.length + 1 + i; if (t >= 0) c[t] = v; });
    const w = Array(D.wl.length).fill(null);
    for (let i = 0; i < L; i++) if (c[i] != null) w[D.wi[i]] = c[i];
    return (cache[r.c] = w);
  });
}
// 저장된 종가보다 현재가 날짜가 새로우면 이번 주 값으로 붙인다(같은 주면 덮어쓰고, 새 주면 한 칸 추가)
function withLive(r, w) {
  const c = w.slice(), lab = D.wl.slice(), day = (PX.ts || PX.built).slice(0, 10), last = D.dates[D.dates.length - 1], p = price(r);
  if (p != null && day > last) { if (monday(day) === monday(last)) { c[c.length - 1] = p; lab[lab.length - 1] = day; } else { c.push(p); lab.push(day); } }
  return [c, lab];
}
function bandsW(c, n, k) {
  const L = c.length, A = () => Array(L).fill(null), mid = A(), up = A(), lo = A(), sd = A(), pb = A(), sc = A();
  for (let i = n - 1; i < L; i++) { let s = 0, s2 = 0, ok = true;
    for (let j = i - n + 1; j <= i; j++) { const v = c[j]; if (v == null) { ok = false; break; } s += v; s2 += v * v; }
    if (!ok) continue; const m = s / n, q = Math.sqrt(Math.max(0, s2 / n - m * m)); mid[i] = m; up[i] = m + k * q; lo[i] = m - k * q; sd[i] = q; if (q > 0) pb[i] = (c[i] - lo[i]) / (up[i] - lo[i]) * 100; }
  for (let i = 4; i < L; i++) { if (mid[i] == null || mid[i-4] == null) continue;
    let s = 0, m = 0; for (let j = Math.max(0, i - n + 1); j <= i; j++) if (sd[j] != null) { s += sd[j]; m++; }
    if (m >= 10 && s > 0) sc[i] = (mid[i] - mid[i-4]) / (s / m); }
  return {mid, up, lo, pb, sc};
}
function stateOf(b, i) {   // 상승/하락 ±0.25, 반등 = 완만 + 지난 4주 %B 20 이하 -> 지금 30~60으로 상승
  const s = b.sc[i]; if (s == null) return ['밴드 계산 전', 'tf'];
  if (s >= 0.25) return ['상승', 'tu']; if (s <= -0.25) return ['하락', 'tdn'];
  const p = b.pb.slice(i - 4, i), q = b.pb[i];
  return p.every(v => v != null) && Math.min(...p) <= 20 && q > 30 && q <= 60 && q > b.pb[i-1] ? ['반등', 'trb'] : ['완만', 'tf'];
}
function openStock(j) {
  if (j < 0 || j >= CURL.length) return; SI = j; const r = CURL[j];
  const full = $('full'); full.href = `bollinger_stocks.html#${r.c}`;
  loadJ(r).then(w => {
    if (SI !== j) return;
    const [c, wl] = withLive(r, w), b = bandsW(c, 20, 2), i = c.length - 1, t = stateOf(b, i), g = gap(r), T = tgt(r);
    $('pt').innerHTML = `${r.n} <span class="sub" style="font-size:13px;font-weight:normal">${r.c} · ${r.s}</span> <span class="tag ${t[1]}">${t[0]}</span>`;
    const lo = b.lo[i], vs = lo ? (T / lo - 1) * 100 : null;
    $('pi').innerHTML = `현재가 <b>${won(c[i])}</b> (${PX.built}) · 희망가 <b>${won(T)}</b> · 괴리율 <b>${g == null ? '-' : g.toFixed(1) + '%'}</b> · ${j+1} / ${CURL.length}<br>`
      + `상단 ${won(b.up[i])} / 중심 ${won(b.mid[i])} / 하단 ${won(lo)} · %B <b>${b.pb[i] == null ? '-' : b.pb[i].toFixed(0)}</b> · 방향 점수 ${b.sc[i] == null ? '-' : (b.sc[i] > 0 ? '+' : '') + b.sc[i].toFixed(2)}`
      + (vs == null ? '' : ` · 희망가는 하단보다 <b>${Math.abs(vs).toFixed(1)}% ${vs >= 0 ? '위' : '아래'}</b>`);
    if (pch) pch.destroy(); if (pch2) pch2.destroy();
    const lab = wl.map(d => d.slice(2));
    const ln = (label, data, color, dash, w) => ({label, data, borderColor:color, backgroundColor:color, borderDash:dash||[], borderWidth:w||1.4, pointRadius:0, spanGaps:false, tension:0});
    const xs = {ticks:{color:'#9aa0a6', maxTicksLimit:10, maxRotation:0, font:{size:10}}, grid:{color:'#23262e'}};
    const px = ln('주봉 종가', c, '#e6e6e6', [], 1.8); px.pointRadius = c.map((_, k) => k === i ? 3.5 : 0);
    $('ov').classList.add('open');
    pch = new Chart($('pc'), {type:'line', data:{labels:lab, datasets:[ln('상단', b.up, '#748ffc'), ln('하단', b.lo, '#748ffc'), ln('중심선', b.mid, '#ffa94d', [5,3], 1.6), ln('희망가', c.map(() => T), '#69db7c', [3,3], 1.3), px]},
      options:{responsive:true, maintainAspectRatio:false, animation:false, interaction:{mode:'index', intersect:false},
        plugins:{legend:{display:false}, tooltip:{callbacks:{label: x => `${x.dataset.label}: ${won(x.parsed.y)}`}}},
        scales:{x:xs, y:{ticks:{color:'#9aa0a6', font:{size:10}}, grid:{color:'#23262e'}}}}});
    pch2 = new Chart($('pc2'), {type:'bar', data:{labels:lab, datasets:[{label:'방향 점수', data:b.sc,
        backgroundColor:b.sc.map(v => v==null ? '#2a2e37' : v>=0.25 ? '#ff6b6b' : v<=-0.25 ? '#4dabf7' : '#495057')}]},
      options:{responsive:true, maintainAspectRatio:false, animation:false, plugins:{legend:{display:false}, tooltip:{callbacks:{label: x => `방향 점수 ${x.parsed.y==null?'-':x.parsed.y.toFixed(2)}`}}},
        scales:{x:{...xs, ticks:{...xs.ticks, display:false}}, y:{ticks:{color:'#9aa0a6', font:{size:10}}, grid:{color:'#23262e'}}}}});
  }).catch(() => { $('pt').textContent = r.n; $('pi').textContent = '차트 데이터를 불러오지 못했습니다'; if (pch) { pch.destroy(); pch = null; } if (pch2) { pch2.destroy(); pch2 = null; } $('ov').classList.add('open'); });
}
const closeS = () => $('ov').classList.remove('open');
$('cl').onclick = closeS; $('pv').onclick = () => openStock(SI - 1); $('nx').onclick = () => openStock(SI + 1);
$('ov').onclick = e => { if (e.target.id === 'ov') closeS(); };
document.addEventListener('keydown', e => { if (!$('ov').classList.contains('open')) return;
  if (e.key === 'Escape') closeS(); else if (e.key === 'ArrowLeft') openStock(SI - 1); else if (e.key === 'ArrowRight') openStock(SI + 1); });
render(); load(); setInterval(load, 10 * 60 * 1000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
