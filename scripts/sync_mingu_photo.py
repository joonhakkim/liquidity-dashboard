"""
민구MP 계좌 사진 동기화(2026-12-11 새 방식). 2026-12-17부터 --mp=troy_mp 로 트로이 MP도 가능(기본은 민구).

예전 방식은 사진 종목의 매매기록을 첫 매수일까지 지우고 한 줄로 다시 써서, 동기화할 때마다 지난 지수가 바뀌었다.
새 방식:
- 수량: 기준일(D, 사진 전날 종가) 종가로 차이만큼만 사고판다(매매일지에 D 날짜로 추가) -> 과거 지수 그대로.
  사진 수량 비율 그대로, 주식 비중 합 = 사진 주식 비중(= 100 - 사진 현금%)이 되도록 배율을 잡는다.
- 평단: 사진 평단을 D 종가 뒤 평단 기준점으로 저장(data/manual/mingu_mp_avg_reset.csv) -> 현황표 평단·수익률 = 사진.
- 보유 종목이 사진과 다르면(사진에 없는 보유 종목) 멈춘다 - 사용자 확인 후 --sell-missing으로 전량매도.

사용: python scripts/sync_mingu_photo.py <사진.csv> <D:YYYY-MM-DD> [--sell-missing] [--dry] [--mp=troy_mp]
사진.csv 열: code,name,qty,price,avg,weight  (price=사진 현재가, weight=사진 전체비중%)
"""
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import process_mp_orders as pm  # noqa: E402

P = pm.PORTFOLIO_BY_ID[next((a[5:] for a in sys.argv[1:] if a.startswith("--mp=")), "mingu_mp")]


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    sell_missing, dry = "--sell-missing" in sys.argv, "--dry" in sys.argv
    photo = pd.read_csv(args[0], dtype={"code": str})
    photo["code"] = photo["code"].str.replace("A", "", regex=False).str.zfill(6)
    D = args[1]
    st = pm.get_holdings(P, D)
    if st["date"] != D:
        raise SystemExit(f"{D} 종가가 가격 파일에 없음(최신 {st['date']})")
    held = {h["code"]: h for h in st["holdings"]}
    missing = set(held) - set(photo.code)
    if missing and not sell_missing:
        raise SystemExit("사진에 없는 보유 종목: " + ", ".join(held[c]["name"] for c in missing) + " - 확인 후 --sell-missing")
    prices = st["prices"]
    px = {c: (held[c]["cur_price"] if c in held else pm.get_price_or_fetch(c, prices, D)) for c in photo.code}
    cash_photo = 100 - photo.weight.sum()
    nav = st["aum"]
    lam = nav * (1 - cash_photo / 100) / sum(r.qty * px[r.code] for r in photo.itertuples())
    sector_map = pm.load_sector_map()
    lines = []
    for r in photo.itertuples():
        cur = held[r.code]["shares"] if r.code in held else 0.0
        diff = lam * r.qty - cur
        if abs(diff) * px[r.code] >= 1:
            act = "BUY" if diff > 0 else "SELL"
            lines.append((D, r.code, r.name, act, px[r.code], abs(diff) * px[r.code], sector_map.get(r.code, "기타")))
    for c in missing:
        h = held[c]
        lines.append((D, c, h["name"], "SELL", h["cur_price"], h["shares"] * h["cur_price"], sector_map.get(c, "기타")))
    print(f"기준일 {D} 종가, NAV {nav:,.0f}, 배율 {lam:.3f}, 사진 현금 {cash_photo:.2f}%")
    for ln in lines:
        print(f"  {ln[2]} {ln[3]} {ln[5]:,.0f}원 @ {ln[4]:,.0f}")
    if dry:
        return
    for ln in lines:
        pm.append_trade(P["trades_path"], *ln)
    rp = P["avg_reset_path"]
    old = pd.read_csv(rp, dtype={"code": str}) if os.path.exists(rp) else pd.DataFrame(columns=["date", "code", "avg"])
    old = old[~((old.date == D) & old.code.isin(photo.code))]
    new = pd.DataFrame({"date": D, "code": photo.code, "avg": photo.avg})
    pd.concat([old, new]).to_csv(rp, index=False, encoding="utf-8")
    s = pm.get_holdings(P, D)
    stock_photo = sum(lam * r.qty * r.price for r in photo.itertuples())
    cash = s["aum"] - sum(h["shares"] * h["cur_price"] for h in s["holdings"])
    w = dict(zip(photo.code, photo.weight)); q = dict(zip(photo.code, photo.qty)); a = dict(zip(photo.code, photo.avg))
    print(f"NAV {nav:,.0f} -> {s['aum']:,.0f}")
    for h in s["holdings"]:
        print(f"  {h['name']}: 수량 {h['shares'] / lam:.2f}(사진 {q[h['code']]}) 평단 {h['avg_price']:,.0f}(사진 {a[h['code']]:,.0f}) "
              f"비중 {h['weight_pct']:.2f}%(사진 {w[h['code']]:.2f}%)")
    print(f"현금: 종가 {cash / s['aum'] * 100:.2f}% / 사진가 {cash / (cash + stock_photo) * 100:.2f}% / 사진 {cash_photo:.2f}%")


if __name__ == "__main__":
    main()
