"""
장중 즉시 체결 주문(2026-12-29 사용자 "준학MP 리셋하고 이제부터 오전 오후에 매매 주문을 넣으면 당시 가격으로").

mp_orders.csv(종가 체결, 20:05 처리)와 달리, 이 스크립트를 돌리는 그 시각의 현재가로 바로 체결해
매매일지에 오늘 날짜로 적는다. 비중(%)은 그 시각 현재가로 계산한 순자산(AUM) 기준.
지수는 mp_portfolios의 "intraday_fill": True 포트폴리오(지금은 마이 MP)만 체결가~종가 차이까지 반영한다
(build_troy_mp_page._compute_twr_index_intraday). 저녁 20:05 파이프라인이 오늘 가격을 확정 종가로 바꿔
다시 계산 - 체결가는 그대로.

사용:
  python scripts/mp_order_now.py --mp=my_mp "new_entry_pct,삼성전자,005930,10" "exit,인바디,041830" [--dry]
  주문 = action,이름,코드,비중%[,@가격]   (action: new_entry_pct, increase_pct, reduce_pct, exit, target_pct)
  @가격을 주면 현재가 대신 그 가격으로 체결(실제 체결가를 알 때).
처리 순서: 적은 순서대로, target_pct만 마지막(다른 주문 반영 후 AUM으로 정확히 맞춤).
기록: 매매일지(오늘 날짜·체결가) + mp_orders.csv(processed=체결 시각, note="장중 HH:MM 체결") -> 20:05에 다시 처리 안 됨.
끝나면 그 MP 가격 파일 갱신 + 그 MP 페이지만 다시 빌드(커밋·푸시는 따로).
"""
import os
import sys
from datetime import datetime

import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from fetch_troy_mp_prices import fetch_price_history, fetch_for_portfolio  # noqa: E402
from mp_portfolios import ALL_PORTFOLIOS, PRIVATE_PORTFOLIOS, TOTAL_CAPITAL  # noqa: E402
import process_mp_orders as pmo  # noqa: E402

BY_ID = {p["id"]: p for p in ALL_PORTFOLIOS + PRIVATE_PORTFOLIOS}


def live_price(code, today):
    df = fetch_price_history(code, count=3)
    if df is None or df.empty:
        return None, None
    df = df.sort_values("date")
    last = df.iloc[-1]
    return float(last["close"]), last["date"].strftime("%Y-%m-%d")


def state_now(trades):
    shares, names, cash = {}, {}, float(TOTAL_CAPITAL)
    for _, r in trades.iterrows():
        c = str(r["code"]).zfill(6)
        q = float(r["amount"]) / float(r["price"])
        if r["action"] == "BUY":
            shares[c] = shares.get(c, 0.0) + q
            cash -= float(r["amount"])
        else:
            shares[c] = shares.get(c, 0.0) - q
            cash += float(r["amount"])
        names[c] = r["name"]
    shares = {c: s for c, s in shares.items() if abs(s) > 1e-6}
    return shares, names, cash


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    dry = "--dry" in sys.argv
    pid = next((a[5:] for a in sys.argv[1:] if a.startswith("--mp=")), None)
    if pid not in BY_ID:
        sys.exit(f"--mp= 를 정확히: {list(BY_ID)}")
    P = BY_ID[pid]
    if pid == "kosdaq_long_short_index":
        sys.exit("롱숏 MP(선물 숏)는 이 스크립트로 처리하지 않음 - mp_orders.csv 종가 주문으로")
    if not P.get("intraday_fill"):
        print(f"주의: {pid}는 intraday_fill 표시가 없어 지수가 체결가~종가 차이를 반영하지 않습니다(종가 체결 가정).")
    now = datetime.now()
    today = now.strftime("%Y-%m-%d")
    stamp = now.strftime("%H:%M")
    if not (9 <= now.hour < 15 or (now.hour == 15 and now.minute <= 30)):
        print(f"주의: 지금 {stamp}은 정규장(09:00~15:30) 밖 - '현재가'는 마지막 체결가(장 전이면 전일 종가)입니다.")

    orders = []
    for a in args:
        f = [x.strip() for x in a.split(",")]
        act, name, code = f[0], f[1], (f[2].zfill(6) if len(f) > 2 and f[2] else pmo.resolve_code(f[1]))
        pct = float(f[3]) if len(f) > 3 and f[3] and not f[3].startswith("@") else None
        px = next((float(x[1:].replace(",", "")) for x in f[3:] if x.startswith("@")), None)
        if not code:
            sys.exit(f"{name} 종목코드 확인 실패")
        if act not in ("new_entry_pct", "increase_pct", "reduce_pct", "exit", "target_pct"):
            sys.exit(f"알 수 없는 action {act}")
        if act != "exit" and pct is None:
            sys.exit(f"{name} {act} 비중% 없음")
        orders.append(dict(action=act, name=name, code=code, pct=pct, px=px))
    if not orders:
        sys.exit(__doc__)

    trades = pmo.load_trades(P["trades_path"])   # 리셋 직후처럼 머리줄만 있으면 빈 표
    shares, names, cash = state_now(trades)
    codes = sorted(set(shares) | {o["code"] for o in orders})
    px, stale = {}, []
    for c in codes:
        p, d = live_price(c, today)
        if p is None:
            sys.exit(f"{c} 현재가 조회 실패")
        px[c] = p
        if d != today:
            stale.append(f"{names.get(c, c)}({d})")
    for o in orders:
        if o["px"] is not None:
            px[o["code"]] = o["px"]
    if stale:
        print("주의: 오늘 시세가 아직 없어 마지막 종가를 씀 -", ", ".join(stale))

    sector_map = pmo.load_sector_map()
    aum = lambda: cash + sum(s * px[c] for c, s in shares.items())
    lines, new_trades = [], []

    def trade(code, name, act, amt):
        nonlocal cash
        q = amt / px[code]
        shares[code] = shares.get(code, 0.0) + (q if act == "BUY" else -q)
        if abs(shares[code]) < 1e-6:
            del shares[code]
        cash += -amt if act == "BUY" else amt
        new_trades.append((code, name, act, px[code], amt))

    a0 = aum()
    print(f"[{P['name']}] {stamp} 현재가 기준 순자산 {a0:,.0f}원 (현금 {cash / a0 * 100:.1f}%)")
    for o in [o for o in orders if o["action"] != "target_pct"] + [o for o in orders if o["action"] == "target_pct"]:
        c, nm, A = o["code"], names.get(o["code"], o["name"]), aum()
        cur = shares.get(c, 0.0) * px[c]
        if o["action"] == "exit":
            if cur <= 0:
                lines.append(f"  {nm} 편출인데 보유 없음 - 건너뜀"); continue
            trade(c, nm, "SELL", cur); lines.append(f"  {nm} 전량 편출 {cur:,.0f}원 @ {px[c]:,.0f}")
        elif o["action"] in ("new_entry_pct", "increase_pct"):
            amt = A * o["pct"] / 100
            trade(c, nm, "BUY", amt); lines.append(f"  {nm} {o['pct']:g}% 매수 {amt:,.0f}원 @ {px[c]:,.0f}")
        elif o["action"] == "reduce_pct":
            amt = min(A * o["pct"] / 100, cur)
            if amt <= 0:
                lines.append(f"  {nm} 축소인데 보유 없음 - 건너뜀"); continue
            trade(c, nm, "SELL", amt); lines.append(f"  {nm} {o['pct']:g}%p 매도 {amt:,.0f}원 @ {px[c]:,.0f}")
        else:
            d = A * o["pct"] / 100 - cur
            if abs(d) < px[c] * 0.5:
                lines.append(f"  {nm} 목표 {o['pct']:g}% - 이미 맞음"); continue
            trade(c, nm, "BUY" if d > 0 else "SELL", abs(d))
            lines.append(f"  {nm} 목표 {o['pct']:g}% ({cur / A * 100:.2f}% -> {o['pct']:g}%) {'매수' if d > 0 else '매도'} {abs(d):,.0f}원 @ {px[c]:,.0f}")
    A = aum()
    lines.append(f"  -> 순자산 {A:,.0f}원, 현금 {cash / A * 100:.1f}%")
    for c, s in sorted(shares.items(), key=lambda kv: -kv[1] * px[kv[0]]):
        lines.append(f"     {names.get(c) or next((t[1] for t in new_trades if t[0] == c), c)} {s * px[c] / A * 100:.2f}%")
    print("\n".join(lines))
    if dry:
        print("(--dry: 저장 안 함)"); return

    for code, name, act, p, amt in new_trades:
        pmo.append_trade(P["trades_path"], today, code, name, act, p, amt, sector_map.get(code, "기타"))
    ob = open(pmo.ORDERS_PATH, "rb").read()
    nl = b"\r\n" if b"\r\n" in ob else b"\n"
    add = b""
    for o in orders:
        pct = "" if o["pct"] is None else f"{o['pct']:g}"
        add += f"{today},{pid},{o['action']},{o['name']},{o['code']},{pct},장중 {stamp} 체결,{now.isoformat()}".encode("utf-8") + nl
    if not ob.endswith(nl):
        add = nl + add
    open(pmo.ORDERS_PATH, "ab").write(add)
    fetch_for_portfolio(P["trades_path"], P["prices_path"], P["name"], pid)
    import build_troy_mp_page as b
    if P in PRIVATE_PORTFOLIOS:
        b.main(P, [])
    elif P.get("id") == "kosdaq_long_short_index":
        b.main_long_short(P, [o for o in ALL_PORTFOLIOS if o is not P])
    else:
        b.main(P, [o for o in ALL_PORTFOLIOS if o is not P])


if __name__ == "__main__":
    main()
