"""
MP(모델 포트폴리오) 트래커들에 편입된 전 종목의 일별 종가를 네이버 차트 API(fchart.stock.naver.com)에서
가져와 포트폴리오별로 data/*_prices.csv 로 저장한다. 로그인/키 불필요.

mp_portfolios.PORTFOLIOS를 순회하며 포트폴리오마다 따로 처리한다(2026-08-20, "모멘텀 MP" 추가하며
"트로이 MP" 전용이던 걸 일반화). 편입 종목 목록은 각 포트폴리오의 매매일지(trades_path)에 등장한
종목코드 전부 - 팀이 이 매매일지 파일에 행을 추가/수정하는 것 자체가 "포트폴리오 변경"이다(수급정리
엑셀과 동일한 수동 파일 편집 패턴). 종목이 하나도 없으면(아직 미편입) 그 포트폴리오만 건너뛴다.
"""
import os

import pandas as pd
import requests

from mp_portfolios import ALL_PORTFOLIOS, PRIVATE_PORTFOLIOS

DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")


# 코스닥150 선물(롱숏 MP 숏용, 2026-12-09 "인버스ETF 말고 코스닥150 선물 숏으로, 오늘 종가부터 계약수로").
# 네이버엔 코스닥150 선물 시세가 없고 KRX Open API 파생 서비스는 키 권한이 없어서(401), 실제 선물 종가를 기준일에
# 한 번 받아 두고(kq150_futures_anchor.csv) 그 뒤로는 KODEX 코스닥150선물인버스(251340)의 일별 등락률을 뒤집어
# [2026-12-15 사용자 "ETF로 하지 말고 선물로" -> 실제 종가를 한경 페이지에서 매일 기록(kq150_futures_close.csv)해 그 값을 쓰고,
#  인버스 등락률은 기록이 빠진 날만 메움. 아래 설명은 처음 방식]
# 이어 붙인다(인버스 = 코스닥150 선물 -1배를 매일 맞추므로, -등락률 = 선물 하루 수익률, 롤오버까지 이어진 연속가격).
# 1계약 = 지수 1포인트당 1만원 -> 매매일지 수량(shares) = 계약수 x 10,000.
FUT_CODE = "KQ150F"
FUT_NAME = "코스닥150 선물"
FUT_MULTIPLIER = 10_000
FUT_PROXY_CODE = "251340"
FUT_ANCHOR_PATH = os.path.join(DATA_DIR, "manual", "kq150_futures_anchor.csv")


FUT_CLOSE_PATH = os.path.join(DATA_DIR, "manual", "kq150_futures_close.csv")
FUT_PAGE_URL = "https://markets.hankyung.com/indices/kosdaq-future"


def scrape_futures_close():
    """한경 코스닥150 선물 공개 페이지(근월물)에서 '장마감' 종가를 읽는다(2026-12-15 사용자 "ETF로 하지 말고 선물로").
    반환 (date 'YYYY-MM-DD', close, prev_close, contract) 또는 None(장중·읽기 실패).
    한경 일별 API(/api/v2/future/...)는 자동 접근을 막아 두어서 쓰지 않고, 페이지에 찍힌 값만 쓴다."""
    import re
    try:
        r = requests.get(FUT_PAGE_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
        r.raise_for_status()
        h = r.text
        m = re.search(r'class="stock-data (up|down|same|)[^"]*"[^>]*><p class="price"[^>]*>\s*([\d,\.]+)\s*</p>\s*'
                      r'<p class="quot"[^>]*><span class="stock-point"[^>]*>\s*([\d,\.]+)\s*</span>', h)
        t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>", " ", h, flags=re.S)))
        st = re.search(r"(\d{2})월물 결제일 [\d\.]+ (\d{4})\.(\d{2})\.(\d{2}) (장마감|장중|장전)", t)
        if not m or not st or st.group(5) != "장마감":
            return None
        close = float(m.group(2).replace(",", ""))
        chg = float(m.group(3).replace(",", "")) * (-1 if m.group(1) == "down" else 1)
        return f"{st.group(2)}-{st.group(3)}-{st.group(4)}", close, round(close - chg, 2), f"{st.group(1)}월물"
    except Exception as e:  # noqa: BLE001
        print(f"  경고: 한경 코스닥150 선물 페이지 읽기 실패 - {e}")
        return None


def load_futures_closes(update=True):
    """실제 선물 종가 기록(kq150_futures_close.csv: date, close, prev, contract). update=True면 한경 페이지 장마감 값을 덧붙인다."""
    cols = ["date", "close", "prev", "contract"]
    df = pd.read_csv(FUT_CLOSE_PATH, dtype={"contract": str}) if os.path.exists(FUT_CLOSE_PATH) else pd.DataFrame(columns=cols)
    if update:
        got = scrape_futures_close()
        if got and got[0] not in set(df["date"].astype(str)):
            df = pd.concat([df, pd.DataFrame([dict(zip(cols, got))])], ignore_index=True).sort_values("date")
            df.to_csv(FUT_CLOSE_PATH, index=False, encoding="utf-8")
            print(f"  코스닥150 선물 실제 종가 기록: {got[0]} {got[1]:.2f}(전일 {got[2]:.2f}, {got[3]})")
    df["date"] = pd.to_datetime(df["date"])
    return df


def fetch_futures_history():
    """코스닥150 선물 일별 종가(연속). 실제 종가(한경 페이지 기록)가 있는 날은 그 값,
    없는 날만 KODEX 코스닥150선물인버스(251340) 등락률을 뒤집어 메움.
    - 실제 종가의 '전일 종가'가 우리 전날 값과 0.3% 넘게 다르면 월물이 바뀐 것(롤오버)으로 보고
      그날은 실제 등락률(종가/전일)로 이어 붙인다(월물 간 가격 차이가 손익으로 잡히지 않게).
    - 전일 값 없이 종가만 있는 날은 그 종가로 바로 맞춘다(앞서 대리값으로 쌓인 오차를 그날 정리)."""
    if not os.path.exists(FUT_ANCHOR_PATH):
        return pd.DataFrame(columns=["date", "close"])
    a = pd.read_csv(FUT_ANCHOR_PATH, parse_dates=["date"]).sort_values("date")
    if a.empty:
        return pd.DataFrame(columns=["date", "close"])
    d0, p0 = a["date"].iloc[0], float(a["price"].iloc[0])
    act = load_futures_closes().set_index("date")
    inv = fetch_price_history(FUT_PROXY_CODE).sort_values("date").set_index("date")["close"]
    days = sorted(set(inv.index[inv.index >= d0]) | set(act.index[act.index >= d0]))
    if not days or days[0] != d0:
        return pd.DataFrame(columns=["date", "close"])
    px = [p0]
    for prev_d, d in zip(days[:-1], days[1:]):
        last = px[-1]
        if d in act.index:
            c, pv = float(act.at[d, "close"]), act.at[d, "prev"]
            if pd.isna(pv) or abs(float(pv) / last - 1) <= 0.003:
                px.append(c)
            else:
                px.append(last * c / float(pv))
        elif d in inv.index and prev_d in inv.index:
            px.append(last * (1 - (inv[d] / inv[prev_d] - 1)))
        else:
            px.append(last)
    return pd.DataFrame({"date": days, "close": [round(x, 2) for x in px]})


def fetch_price_history(code, count=3650):
    if code == FUT_CODE:
        return fetch_futures_history()
    r = requests.get(
        "https://fchart.stock.naver.com/sise.nhn",
        params={"symbol": code, "timeframe": "day", "count": count, "requestType": 0},
        timeout=20,
    )
    r.raise_for_status()
    rows = []
    for line in r.text.split('<item data="')[1:]:
        raw = line.split('"')[0]
        parts = raw.split("|")
        if len(parts) < 5:
            continue
        try:
            rows.append((pd.to_datetime(parts[0], format="%Y%m%d"), float(parts[4])))
        except ValueError:
            continue
    return pd.DataFrame(rows, columns=["date", "close"])


ORDERS_PATH = os.path.join(DATA_DIR, "manual", "mp_orders.csv")


def pending_order_codes(portfolio_id):
    """아직 처리 안 된 지시서(mp_orders.csv)에 나오는 종목코드 - 신규편입(new_entry_pct/target_pct)과
    교체(swap, note의 "새이름|새코드") 대상까지. 매매일지에 아직 없는 새 종목도 지시 처리 전에 가격 이력을
    미리 받아두기 위함(2026-10-12 - 새 종목이 가격 파일에 없으면 처리 당일 평가금액·AUM이 빠지는 문제 방지)."""
    if not os.path.exists(ORDERS_PATH):
        return []
    o = pd.read_csv(ORDERS_PATH, dtype=str)
    if "processed" not in o.columns:
        o["processed"] = ""
    o = o[(o["portfolio"] == portfolio_id) & (o["processed"].isna() | (o["processed"] == ""))]
    codes = [c.zfill(6) for c in o["code"].dropna() if c.strip()]
    for note in o.loc[o["action"] == "swap", "note"].dropna():
        if "|" in note:
            codes.append(note.split("|", 1)[1].strip().zfill(6))
    return codes


def fetch_for_portfolio(trades_path, out_path, label, portfolio_id=None):
    if not os.path.exists(trades_path):
        print(f"[{label}] 매매일지 파일이 없습니다: {trades_path}")
        return
    trades = pd.read_csv(trades_path, dtype={"code": str})
    trades = trades.dropna(subset=["code"])
    trades["code"] = trades["code"].str.zfill(6)
    extra = pending_order_codes(portfolio_id) if portfolio_id else []
    codes = sorted(set(trades["code"].unique()) | set(extra))
    new_codes = sorted(set(extra) - set(trades["code"].unique()))
    if new_codes:
        print(f"[{label}] 지시서의 신규 종목 가격도 미리 수집: {', '.join(new_codes)}")
    if not codes:
        print(f"[{label}] 아직 편입된 종목이 없습니다. 건너뜁니다.")
        return

    frames = []
    for code in codes:
        print(f"  [{label}] 수집 중: {code} ...")
        df = fetch_price_history(code)
        if df.empty:
            print(f"    경고: {code} 가격 데이터 없음")
            continue
        df["code"] = code
        frames.append(df)

    if not frames:
        print(f"[{label}] 수집된 가격 데이터가 없습니다.")
        return

    combined = pd.concat(frames, ignore_index=True).sort_values(["code", "date"]).reset_index(drop=True)
    os.makedirs(DATA_DIR, exist_ok=True)
    combined.to_csv(out_path, index=False, encoding="utf-8-sig")
    print(f"[{label}] 저장 완료: {out_path} (종목 수: {len(codes)}, 행 수: {len(combined)})")


def main():
    for p in ALL_PORTFOLIOS + PRIVATE_PORTFOLIOS:
        fetch_for_portfolio(p["trades_path"], p["prices_path"], p["name"], p.get("id"))


if __name__ == "__main__":
    main()
