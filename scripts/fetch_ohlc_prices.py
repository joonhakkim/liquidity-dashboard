"""
코스피+코스닥 전종목 일별 봉(시가·고가·저가·종가·거래량)을 KRX Open API(stk_bydd_trd/ksq_bydd_trd - 종가 수집과
같은 API, 같은 응답의 TDD_OPNPRC/HGPRC/LWPRC를 같이 저장)에서 받아 data/screening/cache/ohlc_daily.pkl에 누적한다.
2026-12-04 사용자 "봉차트로 API 못 받아오나" -> 종목 볼린저 밴드 페이지를 봉 차트로 바꾸고 Finviz식 추세선(고가·저가 기준)을
긋기 위해 추가. 최근 KEEP_DAYS(달력일)만 유지한다(차트·추세선용이라 2년이면 충분).
이미 받은 날짜는 건너뛰므로 하루 여러 번 돌아도 안전(멱등). 파이프라인: fetch_bollinger_prices.py 다음.
"""
import os
import sys
import time
from datetime import datetime, timedelta

import pandas as pd
import requests

sys.path.insert(0, os.path.dirname(__file__))
from fetch_bollinger_prices import KRX_OPEN_API_KEY, KSQ_URL, STK_URL, business_days  # noqa: E402

BASE_DIR = os.path.join(os.path.dirname(__file__), "..")
OUT_PATH = os.path.join(BASE_DIR, "data", "screening", "cache", "ohlc_daily.pkl")
KEEP_DAYS = 800


def fetch_market(url, bas_dd):
    try:
        r = requests.get(url, params={"basDd": bas_dd}, headers={"AUTH_KEY": KRX_OPEN_API_KEY}, timeout=20)
        data = r.json().get("OutBlock_1", []) if r.status_code == 200 else []
    except (requests.RequestException, ValueError):
        return None
    num = lambda x: pd.to_numeric(str(x).replace(",", ""), errors="coerce")  # noqa: E731
    rows = []
    for it in data:
        c = num(it.get("TDD_CLSPRC"))
        if it.get("ISU_CD") and pd.notna(c) and c > 0:
            rows.append((bas_dd, it["ISU_CD"], num(it.get("TDD_OPNPRC")), num(it.get("TDD_HGPRC")), num(it.get("TDD_LWPRC")), c,
                         num(it.get("ACC_TRDVOL"))))
    return rows


def main():
    old = pd.read_pickle(OUT_PATH) if os.path.exists(OUT_PATH) else pd.DataFrame(columns=["date", "code", "o", "h", "l", "c", "v"])
    done = set(old["date"])
    today = datetime.today().date()
    start = today - timedelta(days=KEEP_DAYS)
    todo = [d.strftime("%Y%m%d") for d in business_days(start, today) if d.strftime("%Y%m%d") not in done]
    print(f"수집 대상 {len(todo)}일 (기존 {len(done)}일)")
    rows, t0 = [], time.time()
    for i, d in enumerate(todo, 1):
        a = fetch_market(STK_URL, d)
        time.sleep(0.1)
        b = fetch_market(KSQ_URL, d)
        time.sleep(0.1)
        rows += (a or []) + (b or [])
        if i % 50 == 0:
            print(f"  {i}/{len(todo)} ({d}) {time.time() - t0:.0f}s", flush=True)
    if not rows:
        print("새로 받은 데이터 없음")
        return
    new = pd.DataFrame(rows, columns=["date", "code", "o", "h", "l", "c", "v"])
    df = pd.concat([old, new], ignore_index=True).drop_duplicates(["date", "code"], keep="last")
    df = df[df["date"] >= start.strftime("%Y%m%d")].sort_values(["date", "code"]).reset_index(drop=True)
    for k in ("o", "h", "l", "c", "v"):
        df[k] = df[k].astype("float32")
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    df.to_pickle(OUT_PATH)
    print(f"저장 {OUT_PATH}: {df['date'].nunique()}일 {df['date'].min()}~{df['date'].max()}, {len(df):,}행 ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
