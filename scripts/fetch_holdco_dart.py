"""
지주사 스크리닝(build_holdco.py)용 타법인출자 현황 수집 (2026-12-08 사용자 요청 - "데이터파일(이평선, ETF, 지주) 07.14.xlsm
지주사 스크리닝 똑같은 로직으로 대부분 지주사들 보고 싶은데 홈페이지에 빌드 하나 추가").

엑셀은 지주사마다 자회사 지분율을 손으로 적었는데, 그걸 DART 정기보고서 "타법인출자 현황"(otrCprInvstmntSttus)으로 대신한다.
- 상장 보통주 전체(약 2,600개)를 돌며 가장 최근 보고서(3분기 → 반기 → 사업 순, 숫자가 들어 있는 것)의 출자 목록을 저장한다.
  3분기 보고서는 대개 이 표를 비워 두므로("-") 보통 반기나 사업보고서 것이 쓰인다.
- 저장: data/screening/cache/holdco_dart.pkl = {"rows": {종목코드: {"period": "2026-06-30", "rcept_no", "items": [..]}},
                                               "done": {(종목코드, 연도, 보고서코드)}}
  items 한 줄 = {name, purpose, shares, pct, book}. 상장사 매칭(이름 → 종목코드)은 build_holdco.py에서 한다.
- 이미 받은 (종목, 연도, 보고서)는 건너뛴다. 새 보고서 시기가 되면 그 보고서만 새로 받는다(수 분).
"""
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pandas as pd
import requests

from fetch_equity_dart import KEY, corp_map

BASE = os.path.join(os.path.dirname(__file__), "..")
STORE = os.path.join(BASE, "data", "screening", "cache", "holdco_dart.pkl")
RC_MONTH = {"11014": 9, "11012": 6, "11011": 12}     # 3분기, 반기, 사업


def num(s):
    s = str(s or "").replace(",", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def candidate_periods(today=None):
    """최근 것부터 (연도, 보고서코드). 보고서 제출 시기(분기 45일, 사업 90일)를 지난 것만."""
    today = today or date.today()
    out = []
    for y in (today.year, today.year - 1):
        for rc in ("11014", "11012", "11011"):
            m = RC_MONTH[rc]
            due = date(y + (1 if m == 12 else 0), 3 if m == 12 else m + 2, 15 if m != 12 else 31)
            if due <= today:
                out.append((y, rc))
    out.sort(key=lambda t: (t[0], RC_MONTH[t[1]]), reverse=True)
    return out[:4]


def fetch_one(corp_code, year, rc):
    for k in range(4):
        try:
            r = requests.get("https://opendart.fss.or.kr/api/otrCprInvstmntSttus.json",
                             params={"crtfc_key": KEY, "corp_code": corp_code, "bsns_year": str(year), "reprt_code": rc},
                             timeout=30).json()
            st = r.get("status")
            if st == "000":
                return r.get("list", [])
            if st == "013":
                return []
            if st == "020":
                raise SystemExit("DART 일일 호출 한도 초과 - 내일 이어받기")
            time.sleep(1 + 2 * k)
        except SystemExit:
            raise
        except Exception:
            time.sleep(1 + 2 * k)
    return None


def parse(rows):
    items = []
    for a in rows:
        nm = (a.get("inv_prm") or "").strip()
        if not nm or nm in ("-", "합계", "계", "소계"):
            continue
        sh, pct, book = num(a.get("trmend_blce_qy")), num(a.get("trmend_blce_qota_rt")), num(a.get("trmend_blce_acntbk_amount"))
        if sh is None and pct is None and book is None:
            continue
        items.append({"name": nm, "purpose": a.get("invstmnt_purps") or "", "shares": sh, "pct": pct, "book": book})
    return items


def universe():
    """band_store 일별 시총 캐시에 있는 종목(상장 보통주) - 다른 페이지들과 같은 범위."""
    m = pd.read_pickle(os.path.join(BASE, "data", "screening", "cache", "op_band_mktcap_daily.pkl"))
    last = m.iloc[-1]
    return sorted(c[1:] for c in m.columns if pd.notna(last[c]))


def main():
    if not KEY:
        raise SystemExit("DART_API_KEY가 .env에 없습니다.")
    st = pd.read_pickle(STORE) if os.path.exists(STORE) else {"rows": {}, "done": set()}
    rows, done = st["rows"], st["done"]
    cm = corp_map()
    codes = [c for c in universe() if c in cm]
    periods = candidate_periods()
    print(f"대상 {len(codes)}종목, 확인할 보고서 {periods}")

    def work(code):
        """최신 보고서부터 숫자 있는 것을 찾는다. 이미 그보다 새 보고서가 저장돼 있으면 건너뜀."""
        have = rows.get(code, {}).get("key")
        for y, rc in periods:
            key = (y, rc)
            if have is not None and (have[0], RC_MONTH[have[1]]) >= (y, RC_MONTH[rc]):
                return code, None, []
            if (code, y, rc) in done:
                continue
            res = fetch_one(cm[code], y, rc)
            if res is None:
                return code, None, []
            items = parse(res)
            stamp = [(code, y, rc)]
            if items:
                return code, {"key": key, "period": res[0].get("stlm_dt"), "rcept_no": res[0].get("rcept_no"), "items": items}, stamp
            done.add((code, y, rc))     # 비어 있는 보고서는 다시 안 봄
        return code, None, []

    n = 0
    t0 = time.time()
    with ThreadPoolExecutor(4) as ex:
        for code, rec, stamp in ex.map(work, codes):
            n += 1
            if rec is not None:
                rows[code] = rec
                done.update(stamp)
            if n % 200 == 0:
                pd.to_pickle({"rows": rows, "done": done}, STORE)
                print(f"  {n}/{len(codes)} ({time.time() - t0:.0f}s) 출자 목록 있는 종목 {len(rows)}", flush=True)
    pd.to_pickle({"rows": rows, "done": done}, STORE)
    print(f"완료: 출자 목록 있는 종목 {len(rows)} / {len(codes)} ({time.time() - t0:.0f}s) | 저장 {STORE}")


if __name__ == "__main__":
    main()
