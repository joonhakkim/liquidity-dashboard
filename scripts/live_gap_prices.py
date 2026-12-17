"""
희망가 괴리율 페이지(docs/gap.html)용 현재가 - 2026-12-17 사용자 요청(현재가 2시간 단위 갱신).
장중 작업(run_intraday_live, 15분마다)이 이미 받은 전 종목 시세(live_intraday.fetch_snapshot)에서 대상 종목만 골라
docs/live/gap_prices.json에 저장한다(시세를 따로 더 받지 않음). 09·11·13·15시와 장 마감(15:30) 뒤 첫 실행에서만 바꾼다.
대상 종목: data/manual/gap_targets.csv(rank,sector,name,code,target,g27,g28). 수동 즉시 갱신: python scripts/live_gap_prices.py
"""
import json
import os
import sys
from datetime import datetime

import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
BASE_DIR = os.path.join(os.path.dirname(__file__), "..")
TARGETS = os.path.join(BASE_DIR, "data", "manual", "gap_targets.csv")
OUT = os.path.join(BASE_DIR, "docs", "live", "gap_prices.json")
SLOTS = ["09:00", "11:00", "13:00", "15:00", "15:30"]


def slot_of(hm):
    return max((s for s in SLOTS if s <= hm), default="")


def update(snap, ts, force=False):
    """snap: code 인덱스, price·ret 열. ts: 시세 시각(ISO). 바꿨으면 True."""
    now = datetime.now()
    if not force:
        if (ts or "")[:10] != now.strftime("%Y-%m-%d"):
            return False   # 휴장
        slot = slot_of(now.strftime("%H:%M"))
        if not slot:
            return False
        try:
            old = json.load(open(OUT, encoding="utf-8"))["built"]
            if old[:10] == now.strftime("%Y-%m-%d") and slot_of(old[11:16]) == slot:
                return False   # 이번 2시간 칸은 이미 갱신함
        except (OSError, ValueError, KeyError):
            pass
    codes = pd.read_csv(TARGETS, dtype={"code": str})["code"].str.zfill(6)
    px = {}
    for c in codes:
        if c in snap.index and snap.at[c, "price"] == snap.at[c, "price"]:
            r = snap.at[c, "ret"]
            px[c] = [float(snap.at[c, "price"]), None if r != r else round(float(r) * 100, 2)]
    if len(px) < len(codes) * 0.8:
        raise RuntimeError(f"현재가를 {len(px)}/{len(codes)}종목만 받음 - 저장 안 함")
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"ts": ts, "built": now.strftime("%Y-%m-%d %H:%M"), "px": px}, f, ensure_ascii=False, separators=(",", ":"))
    return True


if __name__ == "__main__":
    import live_intraday
    s, _, t = live_intraday.fetch_snapshot()
    update(s, t, force=True)
    j = json.load(open(OUT, encoding="utf-8"))
    miss = [c for c in pd.read_csv(TARGETS, dtype={"code": str})["code"] if c not in j["px"]]
    print(f"저장 완료: {len(j['px'])}종목, 시세 {j['ts']}, 못 받은 종목 {miss}")
