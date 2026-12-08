"""
지주사 스크리닝 페이지 (docs/holdco.html) - 2026-12-08 사용자 요청
"C:\\매크로파일\\이평선 정리\\이전 파일\\데이터파일(이평선, ETF, 지주) 07.14.xlsm 지주사 스크리닝 똑같은 로직으로 대부분 지주사들 보고 싶은데 홈페이지에 빌드 하나 추가".

엑셀 로직(시트 '지주사 스크리닝', 지주사마다 한 블록):
  상장 지분가치 L = Σ(자회사 시가총액 × 지분율)
  밴드 하단 시총 = L × 25% + 지분외 가치,  밴드 상단 시총 = L × 50%(일부 60·70%) + 지분외 가치
  밴드 가격 = 현재가 × 밴드 시총 / 현재 시총
  판정: 현재가 > (하단 가격 + 상단 가격)/2 → "밴드 상단", 아니면 "밴드 하단"
여기서는
  - 지분율·보유 주식 수를 손으로 적는 대신 DART 타법인출자 현황(fetch_holdco_dart.py)에서 가져오고, 출자 대상 이름을 상장사 이름에 맞춰
    상장 지분만 골라 L을 계산한다(보유 주식 수 × 지금 주가. DART 주식 수가 지분율과 크게 어긋나면 지분율 × 시총).
  - 엑셀에 적힌 21개 지주사는 엑셀의 밴드 비율·지분외 가치(07.14 입력값)를 그대로 쓴다. 나머지는 25%/50%, 지분외 가치 0.
    페이지에서 비율을 바꿔 볼 수 있고, '비상장 지분 장부가를 지분외 가치로' 체크도 있다.
  - 대상: 엑셀 목록 + 이름에 홀딩스/지주가 들어간 회사 + 상장 지분가치가 자기 시총의 50% 이상(그리고 500억 이상)인 회사.
  - 시총/지분가치 비율의 일별 추이(지금 보유 주식 수를 과거에도 들고 있었다고 가정)로 25%/50% 선 대비 어디 있었는지 차트로 본다.
"""
import json
import os
import re
import time
from datetime import date, datetime, timedelta

import pandas as pd
import requests
from dotenv import load_dotenv

BASE = os.path.join(os.path.dirname(__file__), "..")
load_dotenv(os.path.join(BASE, ".env"))
CACHE = os.path.join(BASE, "data", "screening", "cache")
DART = os.path.join(CACHE, "holdco_dart.pkl")
SNAP = os.path.join(CACHE, "krx_snapshot.pkl")
MKTCAP = os.path.join(CACHE, "op_band_mktcap_daily.pkl")
OUT = os.path.join(BASE, "docs", "holdco.html")
SUMMARY = os.path.join(BASE, "data", "screening", "holdco_summary.csv")

# 엑셀(07.14) 블록별 설정: 이름 -> (하단 비율, 상단 비율, 지분외 가치 원)
SHEET = {
    "삼성생명": (0.25, 0.5, 12e12), "HD현대": (0.25, 0.5, 460996603 * 3 * 1000), "GS": (0.25, 0.5, 1.8e12 * 4),
    "삼성화재": (0.25, 0.5, 9e12), "한진칼": (0.25, 0.5, 0), "삼성물산": (0.25, 0.6, 0), "KT": (0.25, 0.5, 20807 * 6 * 1e8),
    "효성": (0.25, 0.5, 0), "CJ": (0.25, 0.5, 5e12), "LG": (0.25, 0.5, 0), "SK": (0.25, 0.6, 0),
    "POSCO홀딩스": (0.25, 0.5, 32.719e12), "LS": (0.25, 0.5, 2.5e12), "한화": (0.25, 0.5, 0), "카카오": (0.25, 0.5, 440242465351 * 20),
    "두산": (0.25, 0.5, 14.334e12), "롯데지주": (0.25, 0.5, 0), "현대지에프홀딩스": (0.25, 0.7, 0), "원익홀딩스": (0.25, 0.5, 0),
    "SK스퀘어": (0.25, 0.6, 0),
}

# DART 출자 대상 이름이 상장사 이름과 다르게 적히는 경우(정규화 후 비교)
ALIAS = {"엘에스일렉트릭": "LSELECTRIC", "LS일렉트릭": "LSELECTRIC", "포스코홀딩스": "POSCO홀딩스", "네이버": "NAVER",
         "에쓰오일": "SOIL", "에스오일": "SOIL", "케이티": "KT", "케이티앤지": "KT&G", "케이티엔지": "KT&G",
         "에스케이": "SK", "엘지": "LG", "지에스": "GS", "씨제이": "CJ", "엘에스": "LS", "에이치디현대": "HD현대",
         "한국조선해양": "HD한국조선해양", "현대중공업": "HD현대중공업", "에스케이씨": "SKC", "엔에이치엔": "NHN",
         "삼성생명보험": "삼성생명", "삼성화재해상보험": "삼성화재", "현대자동차": "현대차", "기아자동차": "기아",
         "현대해상화재보험": "현대해상", "한화생명보험": "한화생명", "동양생명보험": "동양생명", "미래에셋생명보험": "미래에셋생명",
         "한국전력공사": "한국전력", "DB손해보험": "DB손해보험", "삼성중공업": "삼성중공업", "에스케이하이닉스": "SK하이닉스"}

LETTER = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                  ["에이", "비", "씨", "디", "이", "에프", "지", "에이치", "아이", "제이", "케이", "엘", "엠", "엔", "오", "피", "큐", "알",
                   "에스", "티", "유", "브이", "더블유", "엑스", "와이", "제트"]))
# 이름에 홀딩스·지주가 없는 지주회사(지주회사 체제 그룹 지배회사)
# 자회사가 모두 비상장이라 상장 지분가치가 0인 지주사 - 경영참여 출자 장부가를 지분가치로 쓴다(2026-12-09 사용자 "지주에 세아베스틸지주도 추가")
BOOK_BASED = {"세아베스틸지주"}
KNOWN = {"한국앤컴퍼니", "한미사이언스", "대웅", "코오롱", "HDC", "DL", "동원산업", "풀무원", "BGF", "휴온스글로벌", "에코프로",
         "다우기술", "SK디스커버리", "DB", "HS효성", "경동인베스트", "서연", "디와이", "아세아", "SK", "LG", "GS", "CJ", "LS",
         "한화", "두산", "HD현대", "한진칼", "효성", "삼성물산", "SK스퀘어", "카카오", "KT", "삼성생명", "삼성화재"}
HOLD_RE = re.compile(r"홀딩스|지주|홀딩|Holdings", re.I)


def norm(s):
    s = str(s or "")
    s = re.sub(r"\([^)]*\)|（[^）]*）|\[[^\]]*\]", "", s)      # (주), (*1), (구 ...)
    s = s.replace("㈜", "").replace("주식회사", "").replace("보통주", "")
    s = re.sub(r"[\s\.\,\-·&'’]", "", s)
    return s.upper()


def translit(s):
    """대문자 약자(4자 이하)를 한글 자모 이름으로: LG화학 -> 엘지화학, SK하이닉스 -> 에스케이하이닉스."""
    return re.sub(r"(?<![A-Z])[A-Z]{1,4}(?![A-Z])", lambda m: "".join(LETTER[c] for c in m.group(0)), s)


def krx_snapshot():
    """가장 최근 영업일의 KRX 전 종목(우선주 포함) 이름·종가·시총·상장주식수. 하루 한 번 받아 캐시."""
    if os.path.exists(SNAP):
        x = pd.read_pickle(SNAP)
        if (datetime.now() - x["fetched"]).total_seconds() < 6 * 3600:
            return x["df"], x["date"]
    key = os.environ.get("KRX_OPEN_API_KEY")
    d = date.today()
    for _ in range(10):
        d -= timedelta(days=1) if _ else timedelta(days=0)
        if d.weekday() >= 5:
            continue
        parts = []
        for ep in ("stk_bydd_trd", "ksq_bydd_trd"):
            try:
                r = requests.get(f"https://data-dbg.krx.co.kr/svc/apis/sto/{ep}", params={"basDd": f"{d:%Y%m%d}"},
                                 headers={"AUTH_KEY": key}, timeout=30)
                rows = r.json().get("OutBlock_1", []) if r.status_code == 200 else []
            except Exception:
                rows = []
            if rows:
                parts.append(pd.DataFrame(rows))
        if len(parts) == 2:
            df = pd.concat(parts, ignore_index=True)
            df["code"] = df["ISU_CD"].astype(str).str.zfill(6)
            for c in ("TDD_CLSPRC", "MKTCAP", "LIST_SHRS"):
                df[c] = pd.to_numeric(df[c].astype(str).str.replace(",", ""), errors="coerce")
            df = df[["code", "ISU_NM", "MKT_NM", "TDD_CLSPRC", "MKTCAP", "LIST_SHRS"]].rename(
                columns={"ISU_NM": "name", "MKT_NM": "market", "TDD_CLSPRC": "price", "MKTCAP": "mktcap", "LIST_SHRS": "shares"})
            pd.to_pickle({"df": df, "date": d.strftime("%Y-%m-%d"), "fetched": datetime.now()}, SNAP)
            return df, d.strftime("%Y-%m-%d")
        time.sleep(0.3)
    if os.path.exists(SNAP):
        x = pd.read_pickle(SNAP)
        return x["df"], x["date"]
    raise SystemExit("KRX 스냅샷을 못 받음")


def name_index(snap):
    idx = {}
    for code, nm in zip(snap["code"], snap["name"]):
        n = norm(nm)
        for v in {n, translit(n)}:
            idx.setdefault(v, code)
    return idx


def match(inv_name, idx):
    n = norm(inv_name)
    n = ALIAS.get(n, n)
    for v in (n, translit(n)):
        if v in idx:
            return idx[v]
    # 앞에 붙은 영문 표기 등: '엘지전자' 같은 건 위에서 처리. 끝의 '우'(우선주) 표기 차이는 그대로 둔다.
    return None


def main():
    if not os.path.exists(DART):
        raise SystemExit("holdco_dart.pkl 없음 - fetch_holdco_dart.py 먼저")
    dart = pd.read_pickle(DART)["rows"]
    snap, snap_date = krx_snapshot()
    snap = snap.set_index("code")
    idx = name_index(snap.reset_index())
    mc = pd.read_pickle(MKTCAP)
    mc.columns = [c[1:] if c.startswith("A") else c for c in mc.columns]
    mc = mc.dropna(how="all")
    last_date = mc.index[-1]
    mc_now = mc.iloc[-1]

    def cur_mktcap(code):
        v = mc_now.get(code)
        if v is not None and pd.notna(v):
            return float(v)
        if code in snap.index and pd.notna(snap.at[code, "mktcap"]):
            return float(snap.at[code, "mktcap"])
        return None

    def list_shares(code):
        return float(snap.at[code, "shares"]) if code in snap.index and pd.notna(snap.at[code, "shares"]) else None

    sheet_codes = {}
    for nm in SHEET:
        c = match(nm, idx)
        if c:
            sheet_codes[c] = nm
        else:
            print(f"  엑셀 지주사 이름 매칭 실패: {nm}")

    names = snap["name"].to_dict()
    # PBR용 최근 자본총계(연결 우선, 비지배지분 포함 - PBR 밴드 페이지와 같은 값, fetch_equity_dart.py)
    eq_latest = {}
    eqp = os.path.join(CACHE, "equity_dart.pkl")
    if os.path.exists(eqp):
        for (c, per), v in pd.read_pickle(eqp)["eq"].items():
            if v and v > 0 and (c not in eq_latest or per > eq_latest[c][0]):
                eq_latest[c] = (per, float(v))
    out, unmatched = [], []
    for code, rec in dart.items():
        own_mc = cur_mktcap(code)
        own_sh = list_shares(code)
        if not own_mc or not own_sh:
            continue
        subs, unl_book = [], 0.0
        for it in rec["items"]:
            sc = match(it["name"], idx)
            if sc == code:
                continue
            if sc is None:
                if names.get(code) in BOOK_BASED and it["book"] and "경영" in it["purpose"]:
                    subs.append({"code": "", "name": it["name"], "dart_name": it["name"], "ratio": (it["pct"] or 100) / 100,
                                 "pct": it["pct"], "value": float(it["book"]), "purpose": it["purpose"], "how": "장부가",
                                 "mktcap": None, "pbr": None})
                    continue
                if it["book"]:
                    unl_book += it["book"]
                if (it["book"] or 0) >= 5e10 and "경영" in it["purpose"]:
                    unmatched.append((names.get(code), it["name"], it["book"]))
                continue
            sub_mc, sub_sh = cur_mktcap(sc), list_shares(sc)
            if not sub_mc or not sub_sh:
                continue
            ratio, how = None, "주식수"
            pct = it["pct"]
            if it["shares"]:
                ratio = it["shares"] / sub_sh
                if pct is not None and pct > 0.5:
                    if not (0.6 < ratio * 100 / pct < 1.6):
                        ratio, how = pct / 100, "지분율"      # 분할·병합 등으로 주식 수가 안 맞으면 지분율로
                elif pct is not None and ratio * 100 > max(1.0, pct * 3 + 0.5):
                    ratio = None                               # 지분율 0%대인데 주식 수가 크게 나오면 단위 오류로 보고 버림
                elif pct is None and it["book"] and ratio * sub_mc > 5 * it["book"] + 1e10:
                    ratio = None                               # 지분율 없이 주식 수만 있고 장부가와 너무 다르면 버림(단위 오류)
            elif pct:
                ratio, how = pct / 100, "지분율"
            if not ratio or ratio <= 0 or ratio > 1.0001:
                if it["book"]:
                    unl_book += it["book"]
                continue
            cc = sc if sc in eq_latest else sc[:5] + "0"          # 우선주면 보통주 회사 자본으로
            cmc = cur_mktcap(cc) if cc != sc else sub_mc
            sub_pbr = round(cmc / eq_latest[cc][1], 2) if cc in eq_latest and cmc else None
            subs.append({"code": sc, "name": names.get(sc, it["name"]), "dart_name": it["name"], "ratio": ratio,
                         "pct": it["pct"], "value": ratio * sub_mc, "purpose": it["purpose"], "how": how,
                         "mktcap": round(cmc) if cmc else None, "pbr": sub_pbr})
        L = sum(s["value"] for s in subs)
        nm = names.get(code, code)
        in_sheet = code in sheet_codes
        is_hold = bool(HOLD_RE.search(nm)) or nm in KNOWN
        by_value = L >= 5e10 and L / own_mc >= 0.5
        # 금융지주처럼 자회사가 거의 비상장인 곳은 상장 지분가치로 밴드를 못 잡으니 뺀다(상장 지분가치가 시총의 15% 미만)
        if not (in_sheet or nm in BOOK_BASED or (is_hold and L >= 0.15 * own_mc) or by_value):
            continue
        lo, hi, other = SHEET.get(sheet_codes.get(code), (0.25, 0.5, 0.0))
        tags = (["지주사"] if (in_sheet or is_hold) else []) + (["엑셀"] if in_sheet else []) +                (["지분가치"] if (by_value and not (in_sheet or is_hold)) else []) + (["장부가"] if nm in BOOK_BASED else [])
        out.append({"code": code, "name": nm, "market": snap.at[code, "market"] if code in snap.index else "",
                    "mktcap": own_mc, "price": own_mc / own_sh, "L": L, "unl_book": unl_book, "lo": lo, "hi": hi,
                    "other": other, "other_src": "엑셀(07.14)" if in_sheet else "", "tags": tags,
                    "equity": round(eq_latest[code][1]) if code in eq_latest else None,
                    "eq_period": eq_latest[code][0] if code in eq_latest else None,
                    "period": rec.get("period"), "rcept_no": rec.get("rcept_no"),
                    "subs": sorted(subs, key=lambda s: -s["value"])})

    # 시총/지분가치 일별 추이(지금 보유 비율을 과거에도 들고 있었다고 가정) - 최근 3년, 주 1회 + 마지막 날
    hist_idx = mc.index[mc.index >= mc.index[-1] - pd.DateOffset(years=3)]
    weekly = [d for i, d in enumerate(hist_idx) if d.weekday() == 4 or i == len(hist_idx) - 1]
    sub_cols = {}
    for r in out:
        own = mc[r["code"]].reindex(weekly) if r["code"] in mc.columns else None
        Ls = pd.Series(0.0, index=weekly)
        ok = pd.Series(True, index=weekly)
        for s in r["subs"]:
            if s["how"] == "장부가":
                Ls = Ls + s["value"]           # 비상장 장부가는 기간 내내 같은 값으로 둔다
                continue
            c = s["code"] if s["code"] in mc.columns else s["code"][:5] + "0"
            if c not in mc.columns:
                continue
            ser = mc[c].reindex(weekly)
            scale = s["value"] / float(mc_now[c]) if pd.notna(mc_now.get(c)) and mc_now[c] else None
            if scale is None:
                continue
            Ls = Ls.add(ser.fillna(0) * scale)
            if s["value"] >= 0.2 * r["L"]:
                ok &= ser.notna()          # 큰 자회사가 그때 상장 전이면 그 날은 비움
        if own is None:
            r["hist"] = []
            continue
        rat = (own - r["other"]) / Ls
        rat[~ok | (Ls <= 0) | own.isna()] = None
        r["hist"] = [None if pd.isna(v) else round(float(v), 4) for v in rat]
    hist_dates = [d.strftime("%Y-%m-%d") for d in weekly]

    out.sort(key=lambda r: -r["mktcap"])
    rows_csv = []
    for r in out:
        lo_mc, hi_mc = r["L"] * r["lo"] + r["other"], r["L"] * r["hi"] + r["other"]
        rows_csv.append({"code": r["code"], "name": r["name"], "mktcap_억": round(r["mktcap"] / 1e8), "상장지분가치_억": round(r["L"] / 1e8),
                         "시총/지분가치": round((r["mktcap"] - r["other"]) / r["L"], 3) if r["L"] else None,
                         "하단가": round(r["price"] * lo_mc / r["mktcap"]), "상단가": round(r["price"] * hi_mc / r["mktcap"]),
                         "판정": "밴드 상단" if r["mktcap"] > (lo_mc + hi_mc) / 2 else "밴드 하단", "구분": "/".join(r["tags"]),
                         "할인율": round(1 - r["mktcap"] / (r["L"] + r["other"]), 3) if r["L"] + r["other"] > 0 else None,
                         "PBR": round(r["mktcap"] / r["equity"], 2) if r.get("equity") else None})
    pd.DataFrame(rows_csv).to_csv(SUMMARY, index=False, encoding="utf-8-sig")

    payload = {"rows": [{k: (round(v) if isinstance(v, float) and k in ("mktcap", "L", "unl_book", "other") else v)
                         for k, v in r.items()} for r in out],
               "hist_dates": hist_dates}
    for r in payload["rows"]:
        r["price"] = round(r["price"])
        for s in r["subs"]:
            s["value"] = round(s["value"])
            s["ratio"] = round(s["ratio"], 5)
    data_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    html = TEMPLATE.replace("__DATA__", data_json).replace("__DATE__", last_date.strftime("%Y-%m-%d")) \
        .replace("__UPDATED__", datetime.now().strftime("%Y-%m-%d %H:%M"))
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"지주사 {len(out)}개(엑셀 {sum('엑셀' in r['tags'] for r in out)}), 시총 기준일 {last_date:%Y-%m-%d}, KRX 이름 {snap_date} | 저장 {OUT} ({len(html) // 1024}KB)")
    if unmatched:
        unmatched.sort(key=lambda t: -t[2])
        print("  상장사로 못 맞춘 큰 경영참여 지분(비상장이면 정상):", "; ".join(f"{a}→{b}({c / 1e8:,.0f}억)" for a, b, c in unmatched[:25]))


TEMPLATE = r"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>지주사 스크리닝</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<style>
  body { font-family: -apple-system, "Malgun Gothic", sans-serif; background:#0f1115; color:#e6e6e6; margin:0; padding:24px; }
  a.back { color:#4dabf7; font-size:13px; text-decoration:none; }
  h1 { font-size:20px; margin:8px 0 4px 0; }
  .updated { color:#9aa0a6; font-size:13px; margin-bottom:14px; }
  .box { background:#12151b; border:1px solid #23262e; border-radius:12px; padding:14px 16px; margin-bottom:16px; }
  .note { font-size:12px; color:#9aa0a6; line-height:1.75; background:#1a1d24; border-radius:10px; padding:12px 16px; margin-bottom:14px; } .note b { color:#ffa94d; }
  .ctl { display:flex; gap:14px; flex-wrap:wrap; align-items:center; font-size:12px; color:#c9ccd1; margin-bottom:10px; }
  .ctl select, .ctl input { background:#0f1115; color:#e6e6e6; border:1px solid #2a2e37; border-radius:6px; padding:4px 6px; font-family:inherit; font-size:12px; }
  .ctl input[type=number] { width:58px; }
  .seg button { background:#0f1115; color:#c9ccd1; border:1px solid #2a2e37; padding:5px 12px; font-size:12px; cursor:pointer; font-family:inherit; }
  .seg button:first-child { border-radius:6px 0 0 6px; } .seg button:last-child { border-radius:0 6px 6px 0; }
  .seg button.on { background:#1c3a5e; color:#fff; border-color:#4dabf7; }
  table { border-collapse:collapse; width:100%; font-size:12px; }
  th, td { padding:5px 8px; border-bottom:1px solid #23262e; text-align:right; white-space:nowrap; }
  th { color:#9aa0a6; font-weight:normal; cursor:pointer; position:sticky; top:0; background:#12151b; } th.sorted { color:#4dabf7; }
  td.l, th.l { text-align:left; }
  tr.row { cursor:pointer; } tr.row:hover td { background:#171b23; } tr.row.sel td { background:#1c2533; }
  .tblwrap { overflow:auto; max-height:640px; }
  .up { color:#ff8787; } .dn { color:#74a7ff; } .sub { color:#7c828b; }
  .st { display:inline-block; padding:1px 7px; border-radius:4px; font-size:11px; }
  .st.u { background:#5c2b2b; color:#ffc9c9; } .st.d { background:#1f3556; color:#c5dcff; }
  .tag { font-size:10px; color:#9aa0a6; border:1px solid #2a2e37; border-radius:4px; padding:0 4px; margin-left:3px; }
  .bar { position:relative; width:150px; height:10px; background:#23262e; border-radius:5px; display:inline-block; vertical-align:middle; }
  .bar .band { position:absolute; top:0; height:10px; background:#2b4a6f; border-radius:5px; }
  .bar .dot { position:absolute; top:-2px; width:4px; height:14px; background:#ffa94d; border-radius:2px; }
  .detail { display:flex; gap:16px; flex-wrap:wrap; }
  .detail .chart { flex:1 1 560px; height:340px; position:relative; }
  .detail .subs { flex:1 1 420px; max-height:360px; overflow:auto; }
  .kpis { display:flex; gap:8px; flex-wrap:wrap; margin-bottom:10px; }
  .kpis div { background:#0f1115; border:1px solid #23262e; border-radius:8px; padding:6px 10px; font-size:12px; }
  .kpis .v { font-size:15px; font-weight:bold; margin-top:2px; }
</style>
</head>
<body>
<a class="back" href="index.html">&larr; 홈</a>
<h1>지주사 스크리닝</h1>
<div class="updated">시총 기준일 __DATE__ · 지분은 DART 최근 정기보고서 타법인출자 현황 · 갱신 __UPDATED__</div>

<div class="note">
  엑셀 '지주사 스크리닝'과 같은 계산입니다. <b>상장 지분가치</b> = 상장 자회사(출자회사) 보유 주식 수 × 지금 주가의 합.
  <b>밴드 하단 시총</b> = 상장 지분가치 × 하단 비율(기본 25%) + 지분외 가치, <b>밴드 상단 시총</b> = 상장 지분가치 × 상단 비율(기본 50%) + 지분외 가치.
  밴드 가격 = 현재가 × 밴드 시총 ÷ 현재 시총. 현재가가 하단·상단 가격의 가운데보다 위면 <b>밴드 상단</b>, 아니면 <b>밴드 하단</b>.<br>
  <b>시총/지분가치</b> = (시총 − 지분외 가치) ÷ 상장 지분가치. 25%면 하단, 50%면 상단 선에 있다는 뜻입니다. <b>밴드 위치</b>는 하단=0%, 상단=100%.<br>
  <b>할인율</b> = 1 − 시총 ÷ 순자산가치(NAV), NAV = 상장 지분가치 + 지분외 가치(체크하면 비상장 출자 장부가 포함). 플러스면 NAV보다 싸게(할인), 마이너스면 비싸게(할증) 거래.
  <b>PBR</b> = 시총 ÷ 최근 공시 자본총계(연결 우선, 비지배지분 포함 - PBR 밴드 페이지와 같은 값).<br>
  엑셀에 있던 21개 지주사는 엑셀의 밴드 비율·지분외 가치(07.14 입력값)를 그대로 씁니다(태그 '엑셀'). 나머지는 지분외 가치 0
  (아래 체크하면 비상장 출자분 장부가를 지분외 가치로 넣음). '지주사'는 엑셀 목록 + 이름에 홀딩스·지주가 들어간 회사 + 지주회사 체제 그룹 지배회사(한국앤컴퍼니·한미사이언스·코오롱 등)이고,
  자회사가 대부분 비상장인 곳(금융지주 등, 상장 지분가치가 시총의 15% 미만)은 밴드를 잡을 수 없어 뺐습니다. '지분가치 큰 일반 회사'는 지주사가 아니지만
  상장 지분가치가 자기 시총의 50% 이상인 회사(현대차·현대모비스 등)로, 본업 가치가 빠져 있으니 참고로만 보세요. 지분은 보고서 기준일 이후 바뀐 것은 반영 안 되니 큰 지분 변동이 있었던 곳은 확인하세요.
</div>

<div class="box">
  <div class="ctl">
    <span class="seg" id="segTag"><button data-v="지주사" class="on">지주사</button><button data-v="엑셀">엑셀 목록</button><button data-v="지분가치">지분가치 큰 일반 회사(참고)</button><button data-v="all">전체</button></span>
    <span class="seg" id="segSt"><button data-v="all" class="on">전부</button><button data-v="d">밴드 하단만</button><button data-v="u">밴드 상단만</button></span>
    <label>하단 비율 <input type="number" id="lo" value="25" step="5" min="0" max="200">%</label>
    <label>상단 비율 <input type="number" id="hi" value="50" step="5" min="0" max="300">%</label>
    <label><input type="checkbox" id="useSheet" checked> 엑셀 지주사는 엑셀 비율</label>
    <label><input type="checkbox" id="useBook"> 비상장 출자분 장부가를 지분외 가치로(엑셀 값 없는 곳)</label>
    <label>시총 하한 <input type="number" id="minMc" value="0" step="500" min="0">억</label>
    <input type="text" id="q" placeholder="종목 검색" style="width:110px">
  </div>
  <div class="tblwrap"><table id="tbl"><thead></thead><tbody></tbody></table></div>
</div>

<div class="box" id="detailBox" style="display:none">
  <div style="font-size:15px;font-weight:bold;margin-bottom:8px" id="dTitle"></div>
  <div class="kpis" id="dKpis"></div>
  <div class="detail">
    <div class="chart"><canvas id="dChart"></canvas></div>
    <div class="subs"><table id="dSubs"><thead><tr><th class="l">상장 출자회사</th><th>지분율</th><th>평가액(억)</th><th>비중</th><th>시총(억)</th><th>PBR</th><th class="l">목적</th></tr></thead><tbody></tbody></table>
      <div class="sub" style="font-size:11px;margin-top:6px" id="dSrc"></div></div>
  </div>
</div>

<script>
const D = __DATA__;
const ROWS = D.rows, HD = D.hist_dates;
let tagF = '지주사', stF = 'all', sortK = 'mktcap', sortDir = -1, selCode = null, chart = null;
const fmt = (v, d=0) => v == null || !isFinite(v) ? '-' : v.toLocaleString('ko-KR', {minimumFractionDigits:d, maximumFractionDigits:d});
const eok = v => fmt(v / 1e8);

function params(r) {
  const sheet = r.tags.includes('엑셀') && document.getElementById('useSheet').checked;
  const lo = sheet ? r.lo : +document.getElementById('lo').value / 100;
  const hi = sheet ? r.hi : +document.getElementById('hi').value / 100;
  let other = r.other;
  if (!r.other_src && document.getElementById('useBook').checked) other = r.unl_book;
  const loMc = r.L * lo + other, hiMc = r.L * hi + other;
  const loP = r.price * loMc / r.mktcap, hiP = r.price * hiMc / r.mktcap;
  const ratio = r.L > 0 ? (r.mktcap - other) / r.L : null;
  const pos = hiMc > loMc ? (r.mktcap - loMc) / (hiMc - loMc) : null;
  const st = r.price > (loP + hiP) / 2 ? 'u' : 'd';
  // 최근 3년 중 시총/지분가치 백분위(낮을수록 싸게 거래)
  const h = r.hist.filter(v => v != null && isFinite(v));
  let pctl = null;
  if (h.length > 20 && ratio != null) pctl = h.filter(v => v <= ratio).length / h.length * 100;
  const nav = r.L + other;
  const disc = nav > 0 ? (1 - r.mktcap / nav) * 100 : null;
  const pbr = r.equity ? r.mktcap / r.equity : null;
  return {lo, hi, other, loMc, hiMc, loP, hiP, ratio, pos, st, pctl, nav, disc, pbr, upLo: (loP / r.price - 1) * 100, upHi: (hiP / r.price - 1) * 100};
}

const COLS = [
  ['name','종목','l'], ['mktcap','시총(억)'], ['L','상장 지분가치(억)'], ['other','지분외 가치(억)'], ['disc','할인율'], ['pbr','PBR'], ['ratio','시총/지분가치'],
  ['pctl','3년 백분위'], ['pos','밴드 위치'], ['price','현재가'], ['loP','하단가'], ['hiP','상단가'], ['upHi','상단가까지'], ['upLo','하단가까지'], ['st','판정'], ['n','상장 출자']
];

function render() {
  const q = document.getElementById('q').value.trim();
  const minMc = +document.getElementById('minMc').value * 1e8;
  let rows = ROWS.map(r => Object.assign({r}, params(r), {name: r.name, mktcap: r.mktcap, L: r.L, price: r.price, n: r.subs.length}));
  rows = rows.filter(x => (tagF === 'all' || x.r.tags.includes(tagF)) && (stF === 'all' || x.st === stF) && x.mktcap >= minMc && (!q || x.name.includes(q) || x.r.code.includes(q)));
  rows.sort((a, b) => {
    let va = a[sortK], vb = b[sortK];
    if (sortK === 'name' || sortK === 'st') return sortDir * String(va).localeCompare(String(vb));
    va = va == null || !isFinite(va) ? -Infinity * sortDir : va; vb = vb == null || !isFinite(vb) ? -Infinity * sortDir : vb;
    return sortDir * (va - vb);
  });
  document.querySelector('#tbl thead').innerHTML = '<tr>' + COLS.map(([k, t, c]) => `<th class="${c || ''} ${k === sortK ? 'sorted' : ''}" data-k="${k}">${t}${k === sortK ? (sortDir > 0 ? ' ▲' : ' ▼') : ''}</th>`).join('') + '</tr>';
  document.querySelectorAll('#tbl th').forEach(th => th.onclick = () => { const k = th.dataset.k; if (k === sortK) sortDir = -sortDir; else { sortK = k; sortDir = (k === 'name' || k === 'ratio' || k === 'pctl' || k === 'pos' || k === 'pbr') ? 1 : -1; } render(); });
  document.querySelector('#tbl tbody').innerHTML = rows.map(x => {
    const r = x.r;
    const lo = x.lo * 100, hi = x.hi * 100, cur = x.ratio == null ? null : x.ratio * 100;
    const scale = Math.max(hi * 1.6, (cur || 0) * 1.1, 1);
    const bar = cur == null ? '' : `<span class="bar"><span class="band" style="left:${lo / scale * 100}%;width:${(hi - lo) / scale * 100}%"></span><span class="dot" style="left:calc(${Math.min(cur / scale, 1) * 100}% - 2px)"></span></span>`;
    return `<tr class="row ${r.code === selCode ? 'sel' : ''}" data-c="${r.code}"><td class="l">${r.name} <span class="sub">${r.code}</span>${r.tags.map(t => `<span class="tag">${t}</span>`).join('')}</td>
      <td>${eok(r.mktcap)}</td><td>${eok(r.L)}</td><td>${x.other ? eok(x.other) : '<span class="sub">0</span>'}</td>
      <td class="${x.disc == null ? '' : (x.disc >= 0 ? 'dn' : 'up')}">${x.disc == null ? '-' : fmt(x.disc, 1) + '%'}</td><td>${x.pbr == null ? '-' : fmt(x.pbr, 2)}</td>
      <td>${cur == null ? '-' : (cur < 0 ? '<span class="sub" title="지분외 가치가 시총보다 큼">0 미만</span>' : fmt(cur, 1) + '%')} ${bar}</td><td>${x.pctl == null ? '-' : fmt(x.pctl, 0) + '%'}</td>
      <td>${x.pos == null ? '-' : fmt(x.pos * 100, 0) + '%'}</td><td>${fmt(r.price)}</td><td>${fmt(x.loP)}</td><td>${fmt(x.hiP)}</td>
      <td class="${x.upHi >= 0 ? 'up' : 'dn'}">${fmt(x.upHi, 1)}%</td><td class="${x.upLo >= 0 ? 'up' : 'dn'}">${fmt(x.upLo, 1)}%</td>
      <td><span class="st ${x.st}">${x.st === 'u' ? '밴드 상단' : '밴드 하단'}</span></td><td>${r.subs.length}</td></tr>`;
  }).join('');
  document.querySelectorAll('#tbl tr.row').forEach(tr => tr.onclick = () => { selCode = tr.dataset.c; render(); showDetail(selCode); });
}

function showDetail(code) {
  const r = ROWS.find(x => x.code === code); if (!r) return;
  const p = params(r);
  document.getElementById('detailBox').style.display = '';
  document.getElementById('dTitle').textContent = `${r.name} (${r.code}) · ${r.tags.join('/')}`;
  document.getElementById('dKpis').innerHTML = [
    ['시총', eok(r.mktcap) + '억'], ['상장 지분가치', eok(r.L) + '억'], ['지분외 가치', eok(p.other) + '억' + (r.other_src ? ' (' + r.other_src + ')' : '')],
    ['비상장 출자 장부가', eok(r.unl_book) + '억'], ['순자산가치(NAV)', eok(p.nav) + '억'], ['할인율', p.disc == null ? '-' : fmt(p.disc, 1) + '%'],
    ['PBR', p.pbr == null ? '-' : fmt(p.pbr, 2) + (r.eq_period ? ' (' + r.eq_period.slice(0, 4) + '.' + r.eq_period.slice(4) + ' 자본)' : '')],
    ['시총/지분가치', p.ratio == null ? '-' : fmt(p.ratio * 100, 1) + '%'],
    ['밴드', fmt(p.lo * 100, 0) + '% ~ ' + fmt(p.hi * 100, 0) + '%'], ['하단가 / 상단가', fmt(p.loP) + ' / ' + fmt(p.hiP)],
    ['현재가', fmt(r.price)], ['판정', p.st === 'u' ? '밴드 상단' : '밴드 하단']
  ].map(([k, v]) => `<div>${k}<div class="v">${v}</div></div>`).join('');
  document.querySelector('#dSubs tbody').innerHTML = r.subs.map(s => `<tr><td class="l">${s.name} <span class="sub">${s.code || '비상장'}</span></td>
    <td>${s.pct == null ? fmt(s.ratio * 100, 2) : fmt(s.pct, 2)}%${s.how === '지분율' ? '<span class="tag">지분율로</span>' : s.how === '장부가' ? '<span class="tag">장부가</span>' : ''}</td><td>${eok(s.value)}</td><td>${fmt(s.value / r.L * 100, 1)}%</td><td>${s.mktcap ? eok(s.mktcap) : '-'}</td><td>${s.pbr == null ? '-' : fmt(s.pbr, 2)}</td><td class="l sub">${s.purpose}</td></tr>`).join('') +
    (() => { const w = r.subs.filter(s => s.pbr != null); const wv = w.reduce((a, s) => a + s.value, 0);
      return wv > 0 ? `<tr><td class="l sub">지분가치 가중 평균 PBR</td><td></td><td></td><td></td><td></td><td>${fmt(w.reduce((a, s) => a + s.pbr * s.value, 0) / wv, 2)}</td><td></td></tr>` : ''; })();
  document.getElementById('dSrc').innerHTML = `DART 타법인출자 현황 기준일 ${r.period || '-'} · <a style="color:#4dabf7" target="_blank" href="https://dart.fss.or.kr/dsaf001/main.do?rcpNo=${r.rcept_no}">보고서</a>`;
  // 차트: 시총/지분가치 추이(지분외 가치 차감, 지금 보유 비율 고정 가정)와 하단·상단 선
  const otherNow = p.other;
  const ser = r.hist.map(v => v == null ? null : v * 100);
  if (chart) chart.destroy();
  chart = new Chart(document.getElementById('dChart'), {
    type: 'line',
    data: { labels: HD, datasets: [
      { label: '시총/지분가치(%)', data: ser, borderColor: '#ffa94d', borderWidth: 2, pointRadius: 0, spanGaps: true },
      { label: `하단 ${fmt(p.lo * 100, 0)}%`, data: HD.map(() => p.lo * 100), borderColor: '#74a7ff', borderDash: [5, 4], borderWidth: 1.4, pointRadius: 0 },
      { label: `상단 ${fmt(p.hi * 100, 0)}%`, data: HD.map(() => p.hi * 100), borderColor: '#ff8787', borderDash: [5, 4], borderWidth: 1.4, pointRadius: 0 },
    ]},
    options: { responsive: true, maintainAspectRatio: false, animation: false, interaction: { mode: 'index', intersect: false },
      plugins: { legend: { labels: { color: '#e6e6e6' } }, tooltip: { callbacks: { label: c => c.dataset.label + ': ' + fmt(c.parsed.y, 1) } } },
      scales: { x: { ticks: { color: '#9aa0a6', maxTicksLimit: 10 }, grid: { color: '#23262e' } },
                y: { ticks: { color: '#9aa0a6', callback: v => v + '%' }, grid: { color: '#23262e' } } } }
  });
}

function seg(id, set) { document.querySelectorAll(`#${id} button`).forEach(b => b.onclick = () => { document.querySelectorAll(`#${id} button`).forEach(x => x.classList.remove('on')); b.classList.add('on'); set(b.dataset.v); render(); }); }
seg('segTag', v => tagF = v); seg('segSt', v => stF = v);
['lo', 'hi', 'useSheet', 'useBook', 'minMc', 'q'].forEach(id => document.getElementById(id).addEventListener('input', () => { render(); if (selCode) showDetail(selCode); }));
render();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
