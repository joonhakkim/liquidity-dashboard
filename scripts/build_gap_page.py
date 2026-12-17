"""
희망가 괴리율 페이지(docs/gap.html) - 2026-12-17 사용자 요청(바탕화면 '성장률 및 괴리율.xlsx'를 홈페이지로).
괴리율 = (현재가 - 희망가) / 현재가 (엑셀과 같은 식, 0 이하면 희망가 도달).
- 종목·기본 희망가·성장률: data/manual/gap_targets.csv (엑셀에서 옮김. 바꾸면 이 스크립트를 다시 실행)
- 현재가: docs/live/gap_prices.json (live_gap_prices.py, 장중 2시간마다)를 페이지가 읽음
- 희망가 수정: 페이지 안에서 고치면 그 브라우저(localStorage 'gap_targets_v1')에만 저장. 모두에게 적용하려면 '수정한 희망가 복사' 내용을 받아 csv에 반영.
"""
import json
import os
from datetime import datetime

import pandas as pd

BASE_DIR = os.path.join(os.path.dirname(__file__), "..")
CSV = os.path.join(BASE_DIR, "data", "manual", "gap_targets.csv")
PX = os.path.join(BASE_DIR, "docs", "live", "gap_prices.json")
OUT = os.path.join(BASE_DIR, "docs", "gap.html")


def main():
    d = pd.read_csv(CSV, dtype={"code": str})
    rows = [{"r": int(x.rank), "s": x.sector, "n": x.name, "c": x.code.zfill(6), "t": float(x.target), "a": float(x.g27), "b": float(x.g28)}
            for x in d[["rank", "sector", "name", "code", "target", "g27", "g28"]].rename(columns={}).itertuples(index=False)]
    px = json.load(open(PX, encoding="utf-8"))
    html = (TEMPLATE.replace("__ROWS__", json.dumps(rows, ensure_ascii=False, separators=(",", ":")))
            .replace("__PX__", json.dumps(px, ensure_ascii=False, separators=(",", ":")))
            .replace("__LISTDATE__", datetime.fromtimestamp(os.path.getmtime(CSV)).strftime("%Y-%m-%d")))
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"저장 완료: {OUT} ({len(rows)}종목, 현재가 {px['built']})")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>희망가 괴리율</title>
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
  .note { font-size:12px; color:#9aa0a6; line-height:1.8; background:#12151b; border:1px solid #23262e; border-radius:12px; padding:12px 16px; }
  @media (max-width: 720px) { body { padding:12px; } .cards { grid-template-columns:repeat(2, 1fr); } .ctl .sp { display:none; } th, td { padding:6px 3px; } .box { padding:6px; } .bar { display:none; } td input { width:70px; font-size:16px; padding:5px 4px; } .rs { width:18px; padding:2px 0; }
    th:nth-child(1), td:nth-child(1):not([colspan]), th:nth-child(2), td:nth-child(2), th:nth-child(5), td:nth-child(5), th:nth-child(7), td:nth-child(7), th:nth-child(8), td:nth-child(8) { display:none; } .mo { display:inline; } }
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

<div class="note">
  <b>괴리율</b> = (현재가 − 희망가) ÷ 현재가. 현재가에서 이만큼 내려오면 희망가이고, 0% 이하면 이미 희망가에 도달한 것입니다.<br>
  <b>희망가 수정</b>: 칸을 눌러 숫자를 바꾸고 Enter를 누르면 괴리율이 바로 다시 계산됩니다. 수정한 칸은 주황색이고 ↺를 누르면 원래 값으로 돌아갑니다.<br>
  수정한 값은 <b>이 브라우저에만</b> 저장됩니다. 다른 PC·휴대폰이나 다른 사람 화면에는 보이지 않습니다.<br>
  <b>27년·28년</b>은 영업이익 추정치의 전년 대비 성장률입니다. 순위 번호는 원본 엑셀 그대로라 중간에 빠진 번호가 있습니다.<span class="mo"> 휴대폰 화면에서는 순위·섹터·등락률·성장률 열을 숨깁니다(가로로 돌리거나 PC에서 보세요).</span>
</div>
</div>
<script>
const ROWS = __ROWS__;
let PX = __PX__;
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
    return `<tr data-c="${r.c}" class="${g!=null&&g<=0?'hit':''}"><td class="sub">${r.r}</td><td class="sub">${r.s}</td><td><b>${r.n}</b></td><td>${won(price(r))}</td><td>${sign(ret(r))}</td>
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
$('tb').addEventListener('click', e => { if (!e.target.classList.contains('rs')) return; const [tr, r] = rowOf(e.target); delete ED[r.c]; save(); $('msg').textContent = `${r.n} 희망가를 ${won(r.t)}원으로 되돌림`; paint(tr, r); });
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
render(); load(); setInterval(load, 10 * 60 * 1000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
