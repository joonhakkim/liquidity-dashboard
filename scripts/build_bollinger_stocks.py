"""
종목별 볼린저 밴드 페이지(docs/bollinger_stocks.html) - 2026-12-04 사용자 요청("모든 종목의 볼린저 밴드를 보는 홈페이지").

- 가격: data/bollinger_prices.csv(코스피+코스닥 전종목 일별 종가). 확정 종가가 아직 없는 날은 상대강도 페이지와 같이
  '기업 밴드 찾기 2 - 갱신용' 시총 변화율로 이어 붙인다(read_recent_prices -> extend_with_mktcap).
- 수정주가가 아니라서 하루 ±31% 넘게 움직인 날(가격제한폭 30% 밖 = 분할·병합·감자 등)은 그 이전 종가 전부에
  비율을 곱해 이어 붙인다(차트와 밴드가 분할일에 끊기지 않게). 실제 상한가/하한가(30%)는 건드리지 않음.
- 2026-12-04부터 주봉(20주·2σ, 주 마지막 종가, 이번 주 진행 중) - 표는 Python이 미리 계산: %B, 상태(상단 돌파/근접/중간/하단 근접/이탈), 돌파·이탈 연속일,
  밴드폭(%)과 1년 백분위(낮을수록 수축 = 스퀴즈), 스퀴즈 후 상단 돌파, 20일선 기울기, 중심선 대비 이격.
- 종목을 누르면 docs/bollinger_stock_data/{코드}.json(종가 2년)을 불러와 브라우저에서 기간(N)·σ를 바꿔가며
  가격+밴드 / %B / 밴드폭 차트를 그린다. 날짜 배열은 페이지에 한 번만 둔다.
- 장중 잠정(2026-12-04 사용자 "당일 잠정가격으로 10시 13시"): live_beat_days.py가 10시 이후 실행 때 main(live)로
  네이버 등락률을 오늘 한 줄로 붙여 html+json만 커밋한다. 확정은 다음 날 아침 파이프라인 또는 밴드 갱신이 덮어씀.
- MP 연결(2026-12-04 사용자 "MP랑 연결해서 하단에 있는지 없는지, MP지수가 볼린저 상단인지 하단인지"): MP 3종(트로이·쉴드·
  민구, 롱숏은 제외 요청) 보유 종목(process_mp_orders.get_holdings)과 MP 지수(각 MP 페이지에 박힌 mpIndex)를 같이 넣는다. 가격이 MP 지수보다
  앞선 날(장중·시총 이어붙임)은 보유 비중 x 등락률로 잠정 지수를 붙인다. MP 영역은 MP 페이지와 같은 비밀번호로 연다(클라이언트 확인).
- 상태 7단계(2026-12-04): 상단 돌파 / 상단 근접 80~100 / 중간 위 60~80 / 중앙 근접 40~60 / 중간 아래 20~40 / 하단 근접 0~20 / 하단 이탈.
- 유니버스: 코스피+코스닥 보통주(스팩/우선주/리츠 제외), 기준일에 가격이 있고 20거래일 이상인 종목.
파이프라인: run_pipeline.py에서 build_bollinger_breakout.py 다음(재시도 단계 포함), 밴드 갱신 체인에서 build_beat_days 다음.
"""
import json
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from build_relative_strength import (MKTCAP_CACHE_PATH, PRICES_PATH, assign_sectors,  # noqa: E402
                                     exclusion_mask, read_recent_prices)
from mp_portfolios import ALL_PORTFOLIOS, DEFAULT_PW_HASH  # noqa: E402

BASE_DIR = os.path.join(os.path.dirname(__file__), "..")
OUT_PATH = os.path.join(BASE_DIR, "docs", "bollinger_stocks.html")
DETAIL_DIR = os.path.join(BASE_DIR, "docs", "bollinger_stock_data")
OP_BAND_SUMMARY_PATH = os.path.join(BASE_DIR, "data", "screening", "op_band_summary.csv")
KEEP_DAYS = 760          # 달력일 - 약 2년(500거래일)
N, K = 20, 2.0           # 표 기본값(차트는 브라우저에서 바꿀 수 있음)
TREND_TH = 0.25          # 밴드 방향 문턱(4주 중심선 변화 / 20주 평균 σ)
PCT_WIN = 250            # 밴드폭 백분위 기간(1년)
SQUEEZE = 10             # 밴드폭 1년 백분위 이하 = 스퀴즈
PCT_WIN_W = 52           # 주봉 밴드폭 백분위 기간(52주)
SPLIT_MOVE = 0.31
OHLC_PATH = os.path.join(BASE_DIR, "data", "screening", "cache", "ohlc_daily.pkl")
OHLC_DAYS = 260          # 봉(시가·고가·저가)은 최근 약 1년만 상세 json에 넣는다(종가는 2년)
MP_SHORT = {"troy_mp": "트로이", "shield_mp": "쉴드", "mingu_mp": "민구", "research_mp": "리서치"}   # 롱숏MP는 빼달라고 함(2026-12-04)


def state_of(p, above, below):
    """%B(0~1) -> 7단계: 3 상단 돌파 / 2 상단 근접(80~100) / 1 중간 위(60~80) / 0 중앙 근접(40~60) /
    -1 중간 아래(20~40) / -2 하단 근접(0~20) / -3 하단 이탈."""
    if above:
        return 3
    if below:
        return -3
    return 2 if p >= 0.8 else 1 if p >= 0.6 else 0 if p >= 0.4 else -1 if p >= 0.2 else -2


def read_mp_index(path):
    """MP 페이지(build_troy_mp_page.py 결과)에 박힌 dates·mpIndex 배열을 읽는다."""
    import re
    h = open(path, encoding="utf-8").read()
    d = re.search(r"const dates = (\[[^\]]*\])", h)
    m = re.search(r"const mpIndex = (\[[^\]]*\])", h)
    if not d or not m:
        return None
    return pd.Series(json.loads(m.group(1)), index=json.loads(d.group(1)))


def build_mp(wide_raw, live=None):
    """MP별 보유 종목(코드·비중)과 MP 지수(+ 볼린저 상태). 가격이 MP 지수보다 앞선 날(장중 잠정·시총 이어붙임)은
    보유 비중 x 종목 등락률로 잠정 지수를 이어 붙인다."""
    import process_mp_orders as pmo
    out = []
    for P in ALL_PORTFOLIOS:
        pid = P["id"]
        if pid not in MP_SHORT:
            continue
        try:
            ser = read_mp_index(P["out_path"])
            h = pmo.get_holdings(P)
        except Exception as e:  # noqa: BLE001
            print(f"경고: {pid} 읽기 실패({type(e).__name__}: {e})")
            continue
        if ser is None or not h:
            continue
        hold = [{"c": x["code"], "n": x["name"], "w": round(float(x["weight_pct"]), 2)} for x in h["holdings"]
                if x.get("shares") and x["shares"] > 0]
        prov, skip = [], None
        last = ser.index[-1].replace("-", "")
        for d in [d for d in wide_raw.index if d > last]:
            i = wide_raw.index.get_loc(d)
            r = (wide_raw.iloc[i] / wide_raw.iloc[i - 1] - 1).to_dict()
            if live and d == live["date"]:
                r.update(live["ret"])      # 장중 스냅샷엔 ETF(롱숏 인버스 등)도 있다
            tot = miss = 0.0
            for x in hold:
                v = r.get(x["c"], np.nan)
                if v is None or not np.isfinite(v):
                    miss += x["w"]
                else:
                    tot += x["w"] / 100 * v
            if miss > 5:                   # 가격 없는 비중이 크면(시총 이어붙인 날의 ETF 등) 잠정 지수를 만들지 않는다
                skip = f"{d[4:6]}/{d[6:]} 잠정 생략(가격 없는 보유 {miss:.0f}%)"
                break
            ser[f"{d[:4]}-{d[4:6]}-{d[6:]}"] = ser.iloc[-1] * (1 + tot)
            prov.append(f"{d[4:6]}/{d[6:]}")
        v = ser.values.astype(float)
        st = pbv = bwv = None
        lv = {}
        nn = min(N, len(v))      # 이력이 20일 안 된 MP(쉴드 11/10 시작)는 있는 날만큼(10일 이상)으로 임시 계산
        if nn >= 10:
            lv["nn"] = nn
            w = v[-nn:]
            m, sd = w.mean(), w.std()
            u, l = m + K * sd, m - K * sd
            pbv = (v[-1] - l) / (u - l) if u > l else 0.5
            st, bwv = state_of(pbv, v[-1] > u, v[-1] < l), (u - l) / m * 100
            lv = {"uu": round((u / v[-1] - 1) * 100, 2), "md": round((m / v[-1] - 1) * 100, 2), "dl": round((l / v[-1] - 1) * 100, 2),
                  "rr": round((1 - pbv) / pbv, 2) if 0 < pbv < 1 else None}
        out.append({"id": pid, "nm": P["name"], "sh": MP_SHORT.get(pid, P["name"]), "dates": list(ser.index),
                    "c": [round(float(x), 2) for x in v], "prov": prov, "skip": skip, "hold": hold,
                    "st": st, "pb": None if pbv is None else round(pbv * 100, 1), "bw": None if bwv is None else round(bwv, 2),
                    "d1": round((v[-1] / v[-2] - 1) * 100, 2) if len(v) > 1 else None, **lv})
    return out


def adjust_splits(wide):
    """하루 ±31% 초과 변동일 이전 종가를 그 비율로 맞춘다(뒤에서부터 누적)."""
    r = wide / wide.shift(1)
    bad = (r - 1).abs() > SPLIT_MOVE
    f = r.where(bad, 1.0).fillna(1.0)
    # t일 이전(=t-1까지) 가격에 r_t를 곱한다 -> 뒤쪽 누적곱을 한 칸 당겨서
    fac = f.iloc[::-1].cumprod().iloc[::-1].shift(-1).fillna(1.0)
    return wide * fac, int(bad.values.sum()), fac


def load_ohlc(index, columns, fac):
    """fetch_ohlc_prices.py가 쌓은 KRX 봉(시가·고가·저가)을 종가 표와 같은 모양으로, 같은 분할 보정을 곱해서. 없으면 None."""
    if not os.path.exists(OHLC_PATH):
        print("경고: 봉 데이터 없음 - 종가 선 차트만")
        return None
    try:
        o = pd.read_pickle(OHLC_PATH)
    except Exception as e:  # noqa: BLE001
        print(f"경고: 봉 데이터를 못 읽음({type(e).__name__}) - 종가 선 차트만")
        return None
    o = o[o["date"] >= index[max(0, len(index) - OHLC_DAYS)]]
    out = {}
    for k in ("o", "h", "l"):
        w = o.pivot_table(index="date", columns="code", values=k, aggfunc="last").reindex(index=index, columns=columns)
        w = w.where(w > 0)
        out[k] = w * fac
    return out


def load_caps(codes):
    cap = {}
    try:
        c = pd.read_pickle(MKTCAP_CACHE_PATH)
        last = c.iloc[-1]
        cap = {str(k).lstrip("A"): v for k, v in last.items() if pd.notna(v)}
    except Exception as e:  # noqa: BLE001
        print(f"경고: 시총 캐시를 못 읽음({type(e).__name__})")
    if os.path.exists(OP_BAND_SUMMARY_PATH):
        op = pd.read_csv(OP_BAND_SUMMARY_PATH, dtype={"code": str}, usecols=["code", "latest_mktcap"])
        for k, v in zip(op["code"].str.lstrip("A"), op["latest_mktcap"]):
            if k not in cap and pd.notna(v):
                cap[k] = v
    return {c: int(round(cap[c] / 1e8)) for c in codes if c in cap and np.isfinite(cap[c])}


def rnd(v):
    if v is None or not np.isfinite(v):
        return None
    a = abs(v)
    if a >= 10000:
        return int(round(v))
    if a >= 100:
        return round(float(v), 1)
    return round(float(v), 2)


def load_panel(live=None):
    """종가 표(분할 보정) + 메타. live면 오늘 장중 잠정 한 줄을 붙인다. (섹터 볼린저 추세 페이지도 같이 쓴다.)"""
    df = read_recent_prices(PRICES_PATH, keep_days=KEEP_DAYS)
    live_on = False
    if live and live["date"] > df["date"].max():
        last = df["date"].max()
        base = df[df["date"] == last]
        r = base["code"].map(live["ret"]).astype(float)
        add = base.assign(date=live["date"], close=base["close"].astype(float) * (1 + r))
        add = add[add["close"].notna() & (add["close"] > 0)]
        df = pd.concat([df, add], ignore_index=True)
        live_on = True
    wide = df.pivot_table(index="date", columns="code", values="close", aggfunc="last").sort_index()
    cnt = wide.notna().sum(axis=1)
    while len(cnt) > 1 and cnt.iloc[-1] < 0.9 * cnt.iloc[-20:-1].median():   # 덜 찬 마지막 날은 버림
        wide, cnt = wide.iloc[:-1], cnt.iloc[:-1]
    meta = df.sort_values("date").groupby("code").agg(name=("name", "last"), market=("market", "last")).loc[wide.columns]
    meta = meta[~exclusion_mask(meta)]
    wide = wide[meta.index]
    wide = wide.loc[:, wide.iloc[-1].notna() & (wide.notna().sum() >= N)]
    meta = meta.loc[wide.columns]
    wide_raw = wide.copy()
    wide, n_split, fac = adjust_splits(wide)
    dates = [datetime.strptime(d, "%Y%m%d").strftime("%Y-%m-%d") for d in wide.index]
    return {"wide": wide, "wide_raw": wide_raw, "meta": meta, "fac": fac, "n_split": n_split, "dates": dates, "live_on": live_on}


def main(live=None):
    """live = {date YYYYMMDD, ret {코드: 등락률}, ts HH:MM} 이면 오늘 장중 잠정 한 줄을 붙인다(live_beat_days.py, 10시·13시)."""
    P = load_panel(live)
    wide, wide_raw, meta, fac, n_split, dates, live_on = (P["wide"], P["wide_raw"], P["meta"], P["fac"], P["n_split"],
                                                          P["dates"], P["live_on"])
    codes = list(wide.columns)

    # 주봉(2026-12-04 사용자 "볼린저밴드는 일이 아닌 주봉으로"): 주마다 마지막 종가(이번 주는 오늘까지 진행 중),
    # 20주 이동평균 ± 2σ. 밴드폭 백분위는 52주. 1일%·종가는 일 기준 그대로.
    wkey = pd.to_datetime(pd.Series(wide.index), format="%Y%m%d").dt.to_period("W").values
    wk = wide.groupby(wkey).last()
    wi = pd.factorize(wkey)[0].tolist()                       # 일별 날짜 -> 주 번호(차트에서 주봉 만들기용)
    wl = pd.Series(dates).groupby(wkey).last().tolist()       # 주 라벨 = 그 주 마지막 거래일
    mid = wk.rolling(N, min_periods=N).mean()
    sd = wk.rolling(N, min_periods=N).std(ddof=0)
    up, lo = mid + K * sd, mid - K * sd
    pb = (wk - lo) / (up - lo)
    bw = (up - lo) / mid * 100
    bwp = bw.rolling(PCT_WIN_W, min_periods=26).rank(pct=True) * 100
    above, below = wk > up, wk < lo
    # 밴드 방향(2026-12-15 검증): 점수 = (중심선 - 4주 전 중심선) / 최근 20주 평균 σ, ±0.25 밖이면 상승·하락, 안이면 완만.
    # 지금 σ로 나누면 밴드가 좁아진 저변동 종목(예: 삼양식품)이 작은 기울기로도 상승이 돼서 평균 σ로 나눈다.
    # 2011~2026 주봉 검증: 다음 4주 같은 방향 유지 상승 92%·하락 93%(지금 σ 방식 89·90%).
    sda = sd.rolling(N, min_periods=10).mean()
    tsc = (mid - mid.shift(4)) / sda
    tdir = pd.DataFrame(np.where(tsc >= TREND_TH, 1, np.where(tsc <= -TREND_TH, -1, 0)), index=tsc.index, columns=tsc.columns)
    tdir = tdir.where(tsc.notna())
    # 반등(2026-12-15, 같은 날 정의 변경 - 사용자 "하단에서 올라오는 걸 반등으로, 추세 자체는 완만일 수는 있어도"):
    # 밴드 완만 + 지난 4주(이번 주 제외) 안에 %B 20 이하(하단 근접·이탈)였다가 지금 %B 30~60이고 이번 주 %B가 올라감.
    # 검증(2011~2026 주봉): 이후 13주 시장 대비 +0.75%p(2011~17 +0.70, 2018~26 +0.78). 하락 밴드에서 같은 모양은 -0.4%p라 완만만.
    # (처음 정의 '하락->완만 + 중심선 위'는 13주 -0.56%p라 버림)
    pbw = (wk - lo) / (up - lo)
    trb = (tdir == 0) & (pbw.rolling(4, min_periods=4).min().shift(1) <= 0.20) & (pbw > 0.30) & (pbw <= 0.60) & (pbw > pbw.shift(1))

    def run_len(mask):
        # 끝에서부터 연속 True 개수
        m = mask.values[::-1]
        out = np.zeros(m.shape[1], dtype=int)
        alive = np.ones(m.shape[1], dtype=bool)
        for row in m:
            alive &= row
            if not alive.any():
                break
            out += alive
        return out

    ra, rb = run_len(above), run_len(below)
    tlast = tdir.iloc[-1]
    tw = run_len(tdir.eq(tlast, axis=1) & tdir.notna())     # 지금 방향이 이어진 주 수
    # 최근 상단 돌파 후 지난 주 수(10주 안에서만), 스퀴즈 후 돌파 = 최근 4주 안에 스퀴즈
    last10 = above.values[-10:][::-1]
    since_up = np.where(last10.any(axis=0), last10.argmax(axis=0), -1)
    sq_recent = (bwp.iloc[-4:] <= SQUEEZE).any().values
    sectors, _ = assign_sectors(meta)
    caps = load_caps(codes)

    rows = []
    L = len(wide) - 1
    for j, c in enumerate(codes):
        x = wide[c].values
        p = pb[c].iloc[-1]
        if not np.isfinite(p):
            continue
        state = state_of(p, above[c].iloc[-1], below[c].iloc[-1])
        m = mid[c].values
        slope = (m[-1] / m[-5] - 1) * 100 if len(m) > 5 and np.isfinite(m[-5]) else np.nan   # 20주선 4주 기울기
        xw = wk[c].values
        sec, src = sectors.get(c, ("미분류", ""))
        rows.append({
            "c": c, "n": meta.at[c, "name"], "m": "P" if meta.at[c, "market"] == "KOSPI" else "Q",
            "s": sec, "u": 1 if src == "U" else 0, "cap": caps.get(c),
            "px": rnd(x[-1]),
            "d1": None if not np.isfinite(x[-2]) else round((x[-1] / x[-2] - 1) * 100, 2),
            "d20": None if L < 20 or not np.isfinite(x[-21]) else round((x[-1] / x[-21] - 1) * 100, 1),
            "dw": None if len(xw) < 2 or not np.isfinite(xw[-2]) else round((xw[-1] / xw[-2] - 1) * 100, 1),
            "st": state, "pb": round(float(p) * 100, 1),
            "run": int(ra[j] if state == 3 else rb[j] if state == -3 else 0),
            "su": int(since_up[j]),
            "bw": rnd(bw[c].iloc[-1]),
            "bwp": None if not np.isfinite(bwp[c].iloc[-1]) else int(round(bwp[c].iloc[-1])),
            "sqb": 1 if state == 3 and sq_recent[j] else 0,
            "dm": round((x[-1] / m[-1] - 1) * 100, 1),
            # 지금 위치 기준 손익비(2026-12-04): 상단까지 여력 / 하단까지 하락폭 = (1 - %B) / %B, 밴드 밖이면 없음
            "uu": round((up[c].iloc[-1] / x[-1] - 1) * 100, 1), "md": round((m[-1] / x[-1] - 1) * 100, 1),
            "dl": round((lo[c].iloc[-1] / x[-1] - 1) * 100, 1), "rr": round((1 - float(p)) / float(p), 2) if 0 < p < 1 else None,
            "sl": None if not np.isfinite(slope) else round(slope, 2),
            "tr": None if not np.isfinite(tsc[c].iloc[-1]) else round(float(tsc[c].iloc[-1]), 2),
            "td": None if not np.isfinite(tsc[c].iloc[-1]) else int(tdir[c].iloc[-1]),
            "rb": 1 if bool(trb[c].iloc[-1]) else 0,
            "tw": None if not np.isfinite(tsc[c].iloc[-1]) else int(tw[j]),
        })

    # 상세 json은 확정 빌드에서만 쓴다 - 장중 잠정(10시·13시)은 html의 오늘 종가(px)를 브라우저가 json 끝에 붙인다
    # (2,500개 파일을 하루 세 번씩 다시 커밋하지 않으려고). json의 "d" = 그 파일의 마지막 날짜.
    if not live_on:
        ohlc = load_ohlc(wide.index, wide.columns, fac)
        os.makedirs(DETAIL_DIR, exist_ok=True)
        keep = set()
        for c in codes:
            fn = f"{c}.json"
            keep.add(fn)
            rec = {"d": dates[-1], "c": [rnd(v) for v in wide[c].values]}
            if ohlc is not None:
                for k in ("o", "h", "l"):
                    rec[k] = [rnd(v) for v in ohlc[k][c].values[-OHLC_DAYS:]]
            with open(os.path.join(DETAIL_DIR, fn), "w", encoding="utf-8") as fh:
                json.dump(rec, fh, separators=(",", ":"))
        for fn in os.listdir(DETAIL_DIR):
            if fn.endswith(".json") and fn not in keep:
                os.remove(os.path.join(DETAIL_DIR, fn))

    label = dates[-1] + (f" 장중 잠정 {live['ts']}" if live_on else "")
    out = {"asof": dates[-1], "ver": dates[-1] + (live["ts"].replace(":", "") if live_on else "c"),
           "live": live_on, "dates": dates, "wi": wi, "wl": wl, "rows": rows, "n": N, "k": K, "sq": SQUEEZE, "mp": build_mp(wide_raw, live if live_on else None), "pw": DEFAULT_PW_HASH}
    html = (TEMPLATE.replace("__UPDATED__", datetime.now().strftime("%Y-%m-%d %H:%M")).replace("__ASOF__", label)
            .replace("__DATA__", json.dumps(out, ensure_ascii=False, separators=(",", ":"))))
    with open(OUT_PATH, "w", encoding="utf-8") as fh:
        fh.write(html)
    nu = sum(r["st"] == 3 for r in rows)
    nl = sum(r["st"] == -3 for r in rows)
    for m in out["mp"]:
        print(f"  {m['nm']}: 지수 %B {m['pb']} 상태 {m['st']}{' (잠정 ' + ','.join(m['prov']) + ')' if m['prov'] else ''}, "
              f"보유 {len(m['hold'])}종목 중 하단 근접·이탈 "
              f"{sum(1 for x in m['hold'] if any(r['c'] == x['c'] and r['st'] <= -2 for r in rows))}")
    print(f"종목 {len(rows)}개, {dates[0]} ~ {dates[-1]}, 분할 보정 {n_split}건 | 상단 돌파 {nu}, 하단 이탈 {nl} | "
          f"저장 완료: {OUT_PATH} ({len(html) // 1024}KB), 상세 {DETAIL_DIR}")


TEMPLATE = r"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>종목 볼린저 밴드</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<style>
  body { font-family: -apple-system, "Malgun Gothic", sans-serif; background:#0f1115; color:#e6e6e6; margin:0; padding:24px; }
  a.back { color:#4dabf7; font-size:13px; text-decoration:none; }
  h1 { font-size:20px; margin:8px 0 4px 0; }
  .updated { color:#9aa0a6; font-size:13px; margin-bottom:14px; }
  .ctl { display:flex; gap:10px; flex-wrap:wrap; align-items:center; font-size:12px; color:#c9ccd1; margin-bottom:12px; }
  .ctl select, .ctl input { background:#0f1115; color:#e6e6e6; border:1px solid #2a2e37; border-radius:6px; padding:5px 7px; font-family:inherit; font-size:12px; }
  .ctl input[type=search] { width:170px; }
  .seg { display:flex; flex-wrap:wrap; gap:4px; }
  .seg button { background:#1a1d24; border:1px solid #2a2e37; color:#c9ccd1; padding:5px 11px; border-radius:999px; cursor:pointer; font-size:12px; font-family:inherit; }
  .seg button.active { background:#4dabf7; color:#0f1115; border-color:#4dabf7; font-weight:bold; }
  .cards { display:grid; grid-template-columns:repeat(auto-fit, minmax(170px, 1fr)); gap:12px; margin-bottom:14px; }
  .card { background:#1a1d24; border:1px solid #23262e; border-radius:12px; padding:12px 14px; font-size:12px; color:#9aa0a6; cursor:pointer; }
  .card:hover { border-color:#4dabf7; }
  .card .val { font-size:20px; font-weight:700; color:#e6e6e6; margin:4px 0; }
  .box { background:#12151b; border:1px solid #23262e; border-radius:12px; padding:14px 16px; margin-bottom:16px; }
  .desc { font-size:12px; color:#9aa0a6; margin-bottom:8px; line-height:1.6; }
  table { border-collapse:collapse; width:100%; font-size:12px; }
  th, td { padding:5px 7px; border-bottom:1px solid #23262e; text-align:right; white-space:nowrap; }
  th:nth-child(-n+3), td:nth-child(-n+3) { text-align:left; }
  th { color:#9aa0a6; font-weight:normal; cursor:pointer; position:sticky; top:0; background:#12151b; z-index:1; } th.sorted { color:#4dabf7; }
  tr.st { cursor:pointer; } tr.st:hover { background:#1a1f28; }
  .pos { color:#ff8787; } .neg { color:#74a7ff; } .sub { color:#7c828b; }
  .tag { display:inline-block; padding:1px 7px; border-radius:999px; font-size:11px; }
  .t3 { background:#c92a2a; color:#fff; } .t2 { background:#5c2b2b; color:#ffc9c9; } .t1 { background:#3a2c2f; color:#e6b8b8; }
  .t0 { background:#2b3a33; color:#b2f2bb; } .tm1 { background:#272f3d; color:#b4c6e7; } .tm2 { background:#1f3256; color:#c5d8ff; }
  .tm3 { background:#1c5bd6; color:#fff; } .tna { background:#2a2e37; color:#9aa0a6; } .sq { background:#7048e8; color:#fff; margin-left:3px; }
  .tu { background:#5c2b2b; color:#ffc9c9; } .tf { background:#2a2e37; color:#c9ced6; } .tdn { background:#1f3256; color:#c5d8ff; } .fl { background:#e8590c; color:#fff; } .trb { background:#3b2f4a; color:#e5dbff; }
  .mpb { display:inline-block; padding:0 5px; margin-right:3px; border-radius:4px; font-size:11px; background:#2a2e37; color:#ffd8a8; }
  .mpgrid { display:grid; grid-template-columns:repeat(auto-fit, minmax(250px, 1fr)); gap:12px; }
  .mpc { background:#1a1d24; border:1px solid #23262e; border-radius:12px; padding:12px 14px; font-size:12px; color:#9aa0a6; line-height:1.7; }
  .mpc h3 { font-size:14px; color:#e6e6e6; margin:0 0 4px 0; } .mpc .big { font-size:16px; color:#e6e6e6; font-weight:700; }
  .mpc a { color:#c9ccd1; cursor:pointer; text-decoration:underline dotted; } .mpc .lst { margin-top:4px; }
  .mpc button, #mpbox button { background:#2a2e37; color:#e6e6e6; border:0; border-radius:6px; padding:4px 10px; cursor:pointer; font-family:inherit; font-size:12px; margin:6px 4px 0 0; }
  .dist { display:flex; gap:3px; margin:6px 0 2px 0; } .dist span { flex:1; text-align:center; border-radius:4px; padding:2px 0; font-size:11px; }
  #mpbox h2 { font-size:15px; margin:0 0 6px 0; }
  .bar { position:relative; display:inline-block; width:70px; height:8px; background:#23262e; border-radius:4px; vertical-align:middle; margin-left:6px; }
  .bar i { position:absolute; top:-2px; width:3px; height:12px; border-radius:2px; background:#e6e6e6; }
  .bar b { position:absolute; top:0; bottom:0; left:20%; right:20%; background:#2f3540; }
  .tblwrap { overflow:auto; max-height:70vh; }
  .more { margin-top:8px; text-align:center; } .more button { background:#1a1d24; border:1px solid #2a2e37; color:#c9ccd1; padding:6px 16px; border-radius:8px; cursor:pointer; }
  .note { font-size:12px; color:#9aa0a6; line-height:1.75; background:#1a1d24; border-radius:10px; padding:12px 16px; } .note b { color:#ffa94d; }
  #overlay { display:none; position:fixed; inset:0; background:#000b; z-index:10; overflow:auto; }
  #overlay.open { display:block; }
  #panel { background:#12151b; border:1px solid #2a2e37; border-radius:12px; max-width:1100px; margin:24px auto; padding:16px 18px; }
  #panel h2 { font-size:17px; margin:0 0 4px 0; } #panel .info { font-size:12px; color:#9aa0a6; margin-bottom:10px; }
  .phead { display:flex; justify-content:space-between; align-items:flex-start; gap:10px; flex-wrap:wrap; }
  .pbtn button { background:#2a2e37; color:#e6e6e6; border:0; border-radius:6px; padding:6px 12px; cursor:pointer; margin-left:4px; font-family:inherit; }
  .cw { position:relative; height:340px; margin-bottom:10px; } .cw.s { height:140px; }
  .legend { font-size:11px; color:#9aa0a6; margin:-4px 0 10px 0; } .legend span { margin-right:12px; }
  @media (max-width: 640px) { body { padding:16px; } .cw { height:260px; } .cw.s { height:110px; } #panel { margin:0; border-radius:0; } .ctl input[type=search] { width:120px; } }
</style>
</head>
<body>
<a class="back" href="index.html">&larr; 홈</a>
<h1>종목 볼린저 밴드</h1>
<div class="updated">기준일 __ASOF__ · 갱신 __UPDATED__ · <b>주봉</b> 볼린저(20주·2σ), 차트는 기간·σ를 바꿀 수 있음 · MP 지수는 이력이 짧아 일봉 20일</div>

<div class="cards" id="cards"></div>

<div class="box" id="mpbox"></div>

<div class="box">
  <div class="ctl">
    <input type="search" id="q" placeholder="종목명·코드 검색">
    <select id="mkt"><option value="">전체 시장</option><option value="P">코스피</option><option value="Q">코스닥</option></select>
    <select id="cap"><option value="0">시총 전체</option><option value="500">500억 이상</option><option value="1000">1,000억 이상</option>
      <option value="2000" selected>2,000억 이상</option><option value="5000">5,000억 이상</option><option value="10000">1조 이상</option></select>
    <select id="sec"><option value="">전체 섹터</option></select>
    <select id="mpf" style="display:none"><option value="">MP 상관없이</option><option value="*">MP 보유 종목 전체</option></select>
  </div>
  <div class="ctl"><div class="seg" id="stf"></div></div>
  <div class="desc" id="cnt"></div>
  <div class="tblwrap"><table id="tbl"></table></div>
  <div class="more" id="more"></div>
</div>

<div class="note">
  <b>읽는 법</b> · 볼린저 밴드 = 20일 이동평균(중심선) ± 2 × 20일 표준편차. <b>%B</b> = 밴드 안 위치(0 = 하단, 50 = 중심선, 100 = 상단, 100 초과 = 상단 돌파).
  <b>밴드폭</b> = (상단 − 하단) / 중심선, <b>폭 백분위</b> = 지금 밴드폭이 최근 1년 중 몇 % 위치인지(낮을수록 수축 = 스퀴즈, 10 이하를 스퀴즈로 표시).
  <b>스퀴즈 후 돌파</b> = 최근 10일 안에 스퀴즈였다가 오늘 상단을 뚫은 종목. <b>연속</b> = 상단 돌파(하단 이탈)가 이어진 거래일 수.
  <b>상태</b> = %B 기준 7단계: 상단 돌파(100 초과) · 상단 근접(80~100) · 중간 위(60~80) · 중앙 근접(40~60) · 중간 아래(20~40) · 하단 근접(0~20) · 하단 이탈(0 미만).
  <b>손익비</b>(지금 위치 기준) = 상단까지 남은 상승 여력 ÷ 하단까지 하락폭 = (100 − %B) ÷ %B. 1 미만이면 하단까지 빠질 폭이 상단까지 오를 폭보다 큼(주황), 2 이상은 초록.
  상단 위·하단 아래(밴드 밖)는 계산하지 않음. <b>상단까지·중심선까지·하단까지</b> = 지금 가격에서 그 선까지 몇 %인지(오늘 밴드 기준, 밴드는 매일 움직임).<br>
  봉은 KRX 시가·고가·저가(최근 약 1년), 장중 잠정·그 이전은 전일 종가를 시가로 본 빈 몸통입니다.<br>
  <b>밴드 방향</b>(2026-12-15) = (지금 20주 중심선 − 4주 전 중심선) ÷ 최근 20주 평균 σ. +0.25 이상 <b>상승</b>, −0.25 이하 <b>하락</b>, 그 사이 <b>완만</b>.
  2011~2026 전종목 주봉 검증에서 이 기준으로 상승·하락이면 다음 4주에도 중심선이 같은 방향으로 간 비율이 92~93%, 완만은 거의 반반이었습니다.
  지금 σ가 아니라 평균 σ로 나누는 건 밴드가 좁아진 저변동 종목이 작은 기울기로도 상승으로 잡히지 않게 하려는 것입니다. <b>방향 지속</b> = 지금 방향이 이어진 주 수(2주 이하면 '전환').
  방향만으로는 이후 수익률 차이가 거의 없었고(13주 시장 대비 ±1%p 안), <b>하락 + 중심선 위</b>(<span class="tag fl">반등 주의</span>, 하락 밴드인데 종가가 중심선 위)만 이후 13주 시장 대비 −0.7~−3%p로 두 기간(2011~17, 2018~26) 모두 약했습니다.
  <b>반등</b> = 밴드는 완만인데 지난 4주 안에 하단 근처(%B 20 이하)까지 내려갔다가 지금 %B 30~60으로 올라오는 중(이번 주 %B 상승).
  2011~2026 주봉 검증에서 이후 13주 시장 대비 +0.75%p(2011~17 +0.70, 2018~26 +0.78)로 두 기간 모두 플러스였습니다. 같은 모양이라도 밴드가 하락이면 −0.4%p(2011~17 −0.8)라 완만일 때만 반등으로 봅니다.
  <b>상승 + 중앙 근접</b>(눌림, %B 40~60)은 +0.3%p 정도로 약하고 앞 기간엔 없어서 매수 신호로 확인되지는 않았습니다.<br>
  <b>최근 돌파</b> = 10주 안에서 마지막으로 상단을 넘은 주가 몇 주 전인지(0 = 이번 주).<br>
  <b>주봉 기준</b>(2026-12-04부터): 주마다 마지막 종가로 20주 이동평균 ± 2σ. 이번 주는 진행 중이라 오늘(장중엔 잠정) 가격이 이번 주 종가입니다. 연속·최근 돌파는 주 단위, 폭 백분위는 52주, 스퀴즈 후 돌파는 최근 4주 안 스퀴즈.<br>
  장중(10시·13시)에는 네이버 시세 등락률로 오늘 값을 잠정 반영하고, 확정 종가(다음 날 아침 KRX 또는 밴드 갱신)가 들어오면 자동으로 바뀝니다.<br>
  종가는 수정주가가 아니라서 하루 ±31% 넘게 움직인 날(분할·병합 등)은 그 이전 가격을 비율로 맞춰 이었습니다. 확정 종가가 아직 없는 날은 '기업 밴드 찾기 2 - 갱신용' 시총 변화로 이어 붙인 값입니다.
  종목을 누르면 차트가 열리고, ← → 키(또는 이전/다음 버튼)로 지금 표 순서대로 넘겨 볼 수 있습니다.
</div>

<div id="overlay"><div id="panel">
  <div class="phead">
    <div><h2 id="pt"></h2><div class="info" id="pi"></div></div>
    <div class="pbtn"><button id="prev">← 이전</button><button id="next">다음 →</button><button id="cls">닫기</button></div>
  </div>
  <div class="ctl">
    <div class="seg" id="per"></div>
    <span>기간</span><select id="pn"><option>10</option><option selected>20</option><option>40</option><option>60</option></select>
    <span>σ</span><select id="pk"><option>1.5</option><option selected>2</option><option>2.5</option><option>3</option></select>
    <div class="seg" id="mode"><button data-m="candle" class="active">봉</button><button data-m="line">선</button></div>
  </div>
  <div class="legend"><span style="color:#ffa94d">┅ 중심선</span><span style="color:#748ffc">━ 볼린저 상단·하단</span><span style="color:#ff6b6b">● 상단 돌파</span><span style="color:#74a7ff">● 하단 이탈</span></div>
  <div class="cw"><canvas id="c1"></canvas></div>
  <div class="cw s"><canvas id="c2"></canvas></div>
  <div class="cw s"><canvas id="c3"></canvas></div>
</div></div>

<script>
const D = __DATA__;
const $ = id => document.getElementById(id);
const ST = {3:['상단 돌파','t3'],2:['상단 근접','t2'],1:['중간 위','t1'],0:['중앙 근접','t0'],'-1':['중간 아래','tm1'],'-2':['하단 근접','tm2'],'-3':['하단 이탈','tm3']};
const SORDER = [3,2,1,0,-1,-2,-3];
const TD = {1:['상승','tu'],0:['완만','tf'],'-1':['하락','tdn']};
const tdTag = r => r.td==null ? '<span class="sub">-</span>' : r.rb ? '<span class="tag trb" title="밴드 완만, 지난 4주 안에 하단 근처(%B 20 이하)였다가 지금 30~60으로 올라오는 중">반등</span>' : `<span class="tag ${TD[r.td][1]}">${TD[r.td][0]}</span>`;
// 하락 밴드인데 종가가 중심선 위 = 반등 실패가 잦았던 자리(검증: 이후 13주 시장 대비 -0.7~-3%p, 두 기간 모두)
const isFail = r => r.td===-1 && r.pb>=50;
const FILTERS = [['all','전체'],['up','상단 돌파'],['sqb','스퀴즈 후 돌파'],['near','상단 근접'],['rec','최근 5일 돌파'],['mid','중앙 근접'],['sq','스퀴즈'],['lnear','하단 근접'],['low','하단 이탈'],['lboth','하단 근접+이탈'],
                 ['tup','밴드 상승'],['trb','밴드 반등'],['tflat','밴드 완만'],['tdn','밴드 하락'],['tnew','방향 전환(2주 안)'],['pull','상승 + 중앙 근접'],['fail','하락 + 중심선 위']];
let UNLOCK = false; try { UNLOCK = sessionStorage.getItem('mp_unlocked_shared') === '1'; } catch (e) {}
const HOLD = {}, BYC = {};
D.rows.forEach(r => BYC[r.c] = r);
D.mp.forEach(m => m.hold.forEach(h => (HOLD[h.c] = HOLD[h.c] || []).push({id:m.id, sh:m.sh, w:h.w})));
D.rows.forEach(r => { r.mpw = HOLD[r.c] ? HOLD[r.c].reduce((a,x)=>a+x.w,0) : null; });
let flt = 'all', sortK = 'pb', sortDir = -1, shown = 300, LIST = [];
const fmt = (v, d=1) => v==null ? '-' : v.toLocaleString(undefined,{minimumFractionDigits:d, maximumFractionDigits:d});
const rrTxt = r => r.rr!=null ? `<b style="color:${r.rr>=2?'#69db7c':r.rr>=1?'#e6e6e6':'#ffa94d'}">${fmt(r.rr,2)}</b>` : `<span class="sub">${r.pb>=100?'상단 위':'하단 아래'}</span>`;
const pc = (v, d=1) => v==null ? '<span class="sub">-</span>' : `<span class="${v>0?'pos':v<0?'neg':''}">${v>0?'+':''}${fmt(v,d)}</span>`;

// 섹터 목록
[...new Set(D.rows.map(r => r.s))].sort((a,b)=>a.localeCompare(b,'ko')).forEach(s => { const o = document.createElement('option'); o.value = o.textContent = s; $('sec').appendChild(o); });
FILTERS.forEach(([k,l]) => { const b = document.createElement('button'); b.textContent = l; b.dataset.k = k; if (k===flt) b.className='active';
  b.onclick = () => { flt = k; document.querySelectorAll('#stf button').forEach(x=>x.classList.toggle('active', x.dataset.k===k)); shown = 300; render(); }; $('stf').appendChild(b); });

function base() {
  const q = $('q').value.trim(), mkt = $('mkt').value, minCap = +$('cap').value, sec = $('sec').value;
  const mpf = UNLOCK ? $('mpf').value : '';
  return D.rows.filter(r => (!mkt || r.m===mkt) && (mpf || minCap<=0 || (r.cap!=null && r.cap>=minCap)) && (!sec || r.s===sec)
    && (!q || r.n.includes(q) || r.c.includes(q))
    && (!mpf || (HOLD[r.c] && (mpf==='*' || HOLD[r.c].some(x => x.id===mpf)))));
}
function pass(r) {
  switch (flt) {
    case 'up': return r.st===3; case 'sqb': return r.sqb===1; case 'near': return r.st===2; case 'rec': return r.su>=0 && r.su<5;
    case 'mid': return r.st===0; case 'sq': return r.bwp!=null && r.bwp<=D.sq; case 'lnear': return r.st===-2; case 'low': return r.st===-3;
    case 'lboth': return r.st<=-2;
    case 'tup': return r.td===1; case 'trb': return r.rb===1; case 'tflat': return r.td===0 && !r.rb; case 'tdn': return r.td===-1;
    case 'tnew': return r.td!=null && r.td!==0 && r.tw<=2; case 'pull': return r.td===1 && r.pb>=40 && r.pb<=60;
    case 'fail': return isFail(r); default: return true;
  }
}
function cards(B) {
  const n = B.length || 1, c = f => B.filter(f).length;
  const items = [['up','상단 돌파', c(r=>r.st===3)], ['near','상단 근접 (%B 80~100)', c(r=>r.st===2)], ['mid','중앙 근접 (%B 40~60)', c(r=>r.st===0)],
                 ['lnear','하단 근접 (%B 0~20)', c(r=>r.st===-2)], ['low','하단 이탈', c(r=>r.st===-3)], ['sqb','스퀴즈 후 돌파', c(r=>r.sqb===1)],
                 ['sq','스퀴즈(폭 하위 '+D.sq+'%)', c(r=>r.bwp!=null&&r.bwp<=D.sq)]];
  const above = c(r=>r.pb>=50);
  const tu = c(r=>r.td===1), trb = c(r=>r.rb===1), tf = c(r=>r.td===0 && !r.rb), tdn = c(r=>r.td===-1);
  $('cards').innerHTML = items.map(([k,l,v]) => `<div class="card" data-k="${k}">${l}<div class="val">${v.toLocaleString()}</div>${(v/n*100).toFixed(1)}% · 필터 안 ${B.length.toLocaleString()}종목 중</div>`).join('')
    + `<div class="card" data-k="tup">밴드 방향 상승 · 반등 · 완만 · 하락<div class="val"><span style="color:#ff8787">${(tu/n*100).toFixed(0)}</span> · <span style="color:#d0bfff">${(trb/n*100).toFixed(0)}</span> · ${(tf/n*100).toFixed(0)} · <span style="color:#74a7ff">${(tdn/n*100).toFixed(0)}</span>%</div>${tu.toLocaleString()} · ${trb.toLocaleString()} · ${tf.toLocaleString()} · ${tdn.toLocaleString()}종목</div>`
    + `<div class="card" data-k="all">중심선(20주선) 위<div class="val">${(above/n*100).toFixed(1)}%</div>${above.toLocaleString()} / ${B.length.toLocaleString()}종목</div>`;
  document.querySelectorAll('#cards .card').forEach(el => el.onclick = () => { document.querySelector(`#stf button[data-k="${el.dataset.k}"]`).click(); });
}
const COLS0 = [['n','종목','l'],['s','섹터','l'],['m','시장','l'],['mpw','MP 보유(비중%)'],['cap','시총(억)'],['px','종가'],['d1','1일%'],['dw','1주%'],['d20','20일%'],['st','상태'],['td','밴드 방향'],['tr','방향 점수'],['tw','방향 지속(주)'],['pb','%B'],['run','연속(주)'],['su','최근 돌파'],
              ['uu','상단까지%'],['md','중심선까지%'],['dl','하단까지%'],['rr','손익비'],['bw','밴드폭%'],['bwp','폭 백분위(52주)'],['sl','20주선 기울기(4주)%']];
let COLS = COLS0.filter(c => c[0] !== 'mpw');
function render() {
  COLS = UNLOCK ? COLS0 : COLS0.filter(c => c[0] !== 'mpw');
  const B = base(); cards(B);
  LIST = B.filter(pass);
  const k = sortK;
  LIST.sort((a,b) => { let x = a[k], y = b[k]; if (k==='su') { x = x<0?null:-x; y = y<0?null:-y; }
    if (x==null && y==null) return 0; if (x==null) return 1; if (y==null) return -1;
    return (typeof x === 'string' ? x.localeCompare(y,'ko') : x - y) * sortDir; });
  $('cnt').textContent = `${LIST.length.toLocaleString()}종목 (기준일 ${D.asof}) · 열 이름을 누르면 정렬`;
  const head = '<tr>' + COLS.map(([k,l]) => `<th data-k="${k}" class="${k===sortK?'sorted':''}">${l}${k===sortK?(sortDir<0?' ▼':' ▲'):''}</th>`).join('') + '</tr>';
  const body = LIST.slice(0, shown).map((r,i) => {
    const t = ST[r.st];
    const pbx = Math.max(0, Math.min(100, (r.pb + 20) / 140 * 100));   // -20~120을 막대에
    const mpc = UNLOCK ? `<td>${HOLD[r.c] ? HOLD[r.c].map(x => `<span class="mpb">${x.sh} ${x.w.toFixed(1)}</span>`).join('') : '<span class="sub">-</span>'}</td>` : '';
    return `<tr class="st" data-i="${i}"><td>${r.n} <span class="sub">${r.c}</span></td><td>${r.s}${r.u?'':' <span class="sub">·N</span>'}</td><td>${r.m==='P'?'코스피':'코스닥'}</td>
      ${mpc}<td>${r.cap==null?'-':r.cap.toLocaleString()}</td><td>${r.px==null?'-':r.px.toLocaleString()}</td><td>${pc(r.d1,2)}</td><td>${pc(r.dw)}</td><td>${pc(r.d20)}</td>
      <td><span class="tag ${t[1]}">${t[0]}</span>${r.sqb?'<span class="tag sq">스퀴즈 후</span>':''}</td>
      <td>${tdTag(r)}${isFail(r)?' <span class="tag fl" title="하락 밴드인데 종가가 중심선 위 - 반등 실패가 잦았던 자리">반등 주의</span>':''}</td><td>${pc(r.tr,2)}</td>
      <td>${r.tw==null?'<span class="sub">-</span>':r.tw}${r.td && r.tw!=null && r.tw<=2?' <span class="tag sq">전환</span>':''}</td>
      <td>${fmt(r.pb)}<span class="bar"><b style="left:${20/140*100}%;right:${20/140*100}%"></b><i style="left:calc(${pbx}% - 1px)"></i></span></td>
      <td>${r.run||'<span class="sub">-</span>'}</td><td>${r.su<0?'<span class="sub">-</span>':r.su===0?'이번 주':r.su+'주 전'}</td>
      <td>${pc(r.uu)}</td><td>${pc(r.md)}</td><td>${pc(r.dl)}</td><td>${rrTxt(r)}</td>
      <td>${fmt(r.bw)}</td><td>${r.bwp==null?'-':r.bwp}${r.bwp!=null&&r.bwp<=D.sq?' <span class="tag sq">수축</span>':''}</td><td>${pc(r.sl,2)}</td></tr>`;
  }).join('');
  $('tbl').innerHTML = head + body;
  $('more').innerHTML = LIST.length > shown ? `<button>${(LIST.length - shown).toLocaleString()}종목 더 보기</button>` : '';
  if (LIST.length > shown) $('more').firstChild.onclick = () => { shown += 500; render(); };
  document.querySelectorAll('#tbl th').forEach(th => th.onclick = () => { const k = th.dataset.k; if (k===sortK) sortDir = -sortDir; else { sortK = k; sortDir = ['n','s','m'].includes(k) ? 1 : -1; } render(); });
  document.querySelectorAll('#tbl tr.st').forEach(tr => tr.onclick = () => openAt(+tr.dataset.i));
}
['q','mkt','cap','sec','mpf'].forEach(id => $(id).addEventListener('input', () => { shown = 300; render(); }));

// ---- MP 연결 ----
async function sha256Hex(str) { const b = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(str)); return [...new Uint8Array(b)].map(x => x.toString(16).padStart(2,'0')).join(''); }
const tagOf = st => st==null ? '<span class="tag tna">20일 미만</span>' : `<span class="tag ${ST[st][1]}">${ST[st][0]}</span>`;
function mpBox() {
  if (!UNLOCK) {
    $('mpbox').innerHTML = `<h2>MP 연결</h2><div class="desc">MP 보유 종목이 밴드 어디에 있는지, MP 지수가 볼린저 상단·하단 어디인지 보여줍니다. MP 페이지와 같은 비밀번호로 열립니다.</div>
      <div class="ctl"><input type="password" id="pw" placeholder="MP 비밀번호"><button id="pwb">열기</button><span id="pwm" class="sub"></span></div>`;
    const go = async () => { if (await sha256Hex($('pw').value) === D.pw) { try { sessionStorage.setItem('mp_unlocked_shared','1'); } catch (e) {} UNLOCK = true; mpInit(); }
      else $('pwm').textContent = '비밀번호가 틀렸습니다'; };
    $('pwb').onclick = go; $('pw').onkeydown = e => { if (e.key === 'Enter') go(); };
    return;
  }
  const card = (m, k) => {
    const hs = m.hold.map(h => ({...h, r: BYC[h.c]})).sort((a,b) => b.w - a.w);
    const have = hs.filter(h => h.r), miss = hs.filter(h => !h.r);
    const cnt = st => have.filter(h => h.r.st === st).length;
    const lnk = h => `<a data-c="${h.c}" data-mp="${m.id}">${h.n}</a> <span class="sub">${h.w.toFixed(1)}% · %B ${fmt(h.r.pb,0)}</span>`;
    const low = have.filter(h => h.r.st <= -2).sort((a,b) => a.r.pb - b.r.pb), up = have.filter(h => h.r.st === 3).sort((a,b) => b.r.pb - a.r.pb);
    const wsum = f => have.filter(f).reduce((a,h) => a + h.w, 0);
    return `<div class="mpc"><h3>${m.nm}</h3>
      MP 지수 ${tagOf(m.st)}${m.nn && m.nn < D.n ? ` <span class="sub">(${m.nn}일 밴드, 이력 부족)</span>` : ''} <span class="big">%B ${m.pb==null?'-':fmt(m.pb)}</span> ${m.d1==null?'':pc(m.d1,2)+'%'}
      ${m.prov.length ? `<span class="sub"> · ${m.prov.join(',')} 잠정(보유 비중×등락률)</span>` : ''}${m.skip ? `<span class="sub"> · ${m.skip}</span>` : ''}<br>
      ${m.uu==null?'':`손익비 ${rrTxt(m)} <span class="sub">· 상단까지 ${pc(m.uu,1)}% · 중심선까지 ${pc(m.md,1)}% · 하단까지 ${pc(m.dl,1)}%</span><br>`}
      <span class="sub">밴드폭 ${m.bw==null?'-':fmt(m.bw,1)+'%'} · 지수 ${m.c[m.c.length-1].toLocaleString(undefined,{maximumFractionDigits:1})} (${m.dates[m.dates.length-1]})</span>
      <div class="dist">${SORDER.map(st => `<span class="tag ${ST[st][1]}" title="${ST[st][0]}">${cnt(st)}</span>`).join('')}</div>
      <div class="sub">↑ 왼쪽부터 상단 돌파 · 상단 근접 · 중간 위 · 중앙 근접 · 중간 아래 · 하단 근접 · 하단 이탈 (보유 ${hs.length}종목)</div>
      <div class="lst"><b style="color:#74a7ff">하단 근접·이탈 ${low.length}종목 (비중 ${wsum(h=>h.r.st<=-2).toFixed(1)}%)</b>: ${low.length ? low.map(lnk).join(', ') : '<span class="sub">없음</span>'}</div>
      <div class="lst"><b style="color:#ff8787">상단 돌파 ${up.length}종목 (비중 ${wsum(h=>h.r.st===3).toFixed(1)}%)</b>: ${up.length ? up.map(lnk).join(', ') : '<span class="sub">없음</span>'}</div>
      ${miss.length ? `<div class="lst sub">볼린저 데이터 없음: ${miss.map(h => h.n + ' ' + h.w.toFixed(1) + '%').join(', ')}</div>` : ''}
      <button data-ix="${k}">MP 지수 차트</button><button data-tb="${m.id}">보유 종목 표로 보기</button></div>`;
  };
  $('mpbox').innerHTML = `<h2>MP 연결</h2><div class="desc">보유 종목은 주봉(20주·2σ), MP 지수는 이력이 짧아 일봉(20일·2σ) 볼린저 위치. 지수는 각 MP 페이지의 MP지수, 보유는 최근 종가 기준 비중입니다.
    종목 이름을 누르면 차트, '보유 종목 표로 보기'는 아래 표를 그 MP 종목으로 거릅니다.</div><div class="mpgrid">${D.mp.map(card).join('')}</div>`;
  document.querySelectorAll('#mpbox a[data-c]').forEach(a => a.onclick = () => { $('mpf').value = a.dataset.mp; shown = 300; render(); openCode(a.dataset.c); });
  document.querySelectorAll('#mpbox button[data-ix]').forEach(b => b.onclick = () => openMP(+b.dataset.ix));
  document.querySelectorAll('#mpbox button[data-tb]').forEach(b => b.onclick = () => { $('mpf').value = b.dataset.tb; document.querySelector('#stf button[data-k="all"]').click();
    $('tbl').scrollIntoView({behavior:'smooth'}); });
}
function mpInit() {
  if (UNLOCK) {
    $('mpf').style.display = '';
    if ($('mpf').options.length <= 2) D.mp.forEach(m => { const o = document.createElement('option'); o.value = m.id; o.textContent = m.nm + ' 보유'; $('mpf').appendChild(o); });
  }
  mpBox(); render();
}

// ---- 상세 차트 ----
const PERIODS = [['6달',26],['1년',52],['2년',9999]];   // 주 단위(MP 지수 일봉은 x5)
let per = 52, CUR = null, idx = -1, charts = [];
PERIODS.forEach(([l,n]) => { const b = document.createElement('button'); b.textContent = l; b.dataset.n = n; if (n===per) b.className = 'active';
  b.onclick = () => { per = n; document.querySelectorAll('#per button').forEach(x=>x.classList.toggle('active', +x.dataset.n===n)); draw(); }; $('per').appendChild(b); });
$('pn').onchange = $('pk').onchange = () => draw();
let mode = 'candle';
document.querySelectorAll('#mode button').forEach(b => b.onclick = () => { mode = b.dataset.m; document.querySelectorAll('#mode button').forEach(x => x.classList.toggle('active', x === b)); draw(); });

// 봉 그리기(Chart.js 기본엔 봉이 없어서 플러그인으로 직접) - 한국식: 상승 빨강, 하락 파랑, 시고저 없는 날(잠정)은 빈 몸통
Chart.register({id: 'candles', beforeDatasetsDraw(ch) {
  const K = ch.$candles; if (!K) return;
  const xs = ch.scales.x, ys = ch.scales.y, ctx = ch.ctx, n = K.c.length, w = Math.max(1, Math.min(9, xs.width / n * 0.65));
  ctx.save(); ctx.beginPath(); ctx.rect(ch.chartArea.left, ch.chartArea.top, ch.chartArea.width, ch.chartArea.height); ctx.clip();
  for (let i = 0; i < n; i++) {
    const c = K.c[i]; if (c == null) continue;
    const o = K.o[i], h = K.h[i], l = K.l[i], x = xs.getPixelForValue(i), col = c >= o ? '#ff6b6b' : '#4dabf7';
    ctx.strokeStyle = col; ctx.fillStyle = col; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(x, ys.getPixelForValue(h)); ctx.lineTo(x, ys.getPixelForValue(l)); ctx.stroke();
    const y1 = ys.getPixelForValue(Math.max(o, c)), y2 = ys.getPixelForValue(Math.min(o, c)), hh = Math.max(1, y2 - y1);
    if (K.ap[i]) ctx.strokeRect(x - w / 2, y1, w, hh); else ctx.fillRect(x - w / 2, y1, w, hh);
  }
  ctx.restore();
}});

const cache = {};
function load(r) {
  const code = r.c;
  if (cache[code]) return Promise.resolve(cache[code]);
  return fetch(`bollinger_stock_data/${code}.json?t=${D.ver}`).then(x => x.json()).then(j => {
    // json은 확정 빌드 기준(j.d = 마지막 날) - 페이지 날짜에 맞춰 끝을 정렬하고, 장중 잠정이면 오늘 종가(px)를 붙인다
    const L = D.dates.length, e0 = j.d ? D.dates.indexOf(j.d) : L - 1, E = e0 < 0 ? L - 1 : e0;
    const put = src => { const a = Array(L).fill(null); if (src) src.forEach((v, i) => { const t = E - src.length + 1 + i; if (t >= 0) a[t] = v; }); return a; };
    const d = {c: put(j.c), o: put(j.o), h: put(j.h), l: put(j.l), ohlc: !!j.h};
    if (E < L - 1 && D.live && r.px != null) d.c[L - 1] = r.px;
    return (cache[code] = d);
  });
}
function openAt(i) {
  if (i < 0 || i >= LIST.length) return;
  idx = i; const r = LIST[i];
  load(r).then(d => { CUR = {r, d, lab: D.dates}; draw(); $('overlay').classList.add('open'); history.replaceState(null, '', '#' + r.c); });
}
function openMP(k) {
  if (k < 0 || k >= D.mp.length) return;
  const m = D.mp[k]; CUR = {mp: m, k, d: {c: m.c}, lab: m.dates}; draw(); $('overlay').classList.add('open');
}
const step = dlt => CUR && CUR.mp ? openMP(CUR.k + dlt) : openAt(idx + dlt);
function openCode(code) {
  let i = LIST.findIndex(r => r.c === code);
  if (i < 0) { const r = D.rows.find(x => x.c === code); if (!r) return; LIST = [r].concat(LIST); i = 0; }
  openAt(i);
}
function closeP() { $('overlay').classList.remove('open'); history.replaceState(null, '', location.pathname + location.search); }
$('cls').onclick = closeP; $('prev').onclick = () => step(-1); $('next').onclick = () => step(1);
$('overlay').onclick = e => { if (e.target.id === 'overlay') closeP(); };
document.addEventListener('keydown', e => {
  if (!$('overlay').classList.contains('open')) return;
  if (e.key === 'Escape') closeP(); else if (e.key === 'ArrowLeft') step(-1); else if (e.key === 'ArrowRight') step(1);
});

function bands(c, n, k) {
  const L = c.length, mid = Array(L).fill(null), up = Array(L).fill(null), lo = Array(L).fill(null);
  for (let i = n - 1; i < L; i++) {
    let s = 0, s2 = 0, ok = true;
    for (let j = i - n + 1; j <= i; j++) { const v = c[j]; if (v == null) { ok = false; break; } s += v; s2 += v * v; }
    if (!ok) continue;
    const m = s / n, sd = Math.sqrt(Math.max(0, s2 / n - m * m));
    mid[i] = m; up[i] = m + k * sd; lo[i] = m - k * sd;
  }
  return {mid, up, lo};
}
// 일별 배열 -> 주봉(D.wi = 날짜별 주 번호). 시가는 그 주 첫날 시가(없으면 전일 종가로 근사 = 빈 몸통), 고가·저가는 그 주 최고·최저
function weekly(d) {
  const W = D.wl.length, c = Array(W).fill(null), o = Array(W).fill(null), h = Array(W).fill(null), l = Array(W).fill(null), ap = Array(W).fill(false);
  for (let i = 0; i < d.c.length; i++) { const cc = d.c[i]; if (cc == null) continue; const w = D.wi[i];
    const has = d.o[i] != null && d.h[i] != null && d.l[i] != null;
    if (c[w] == null) { o[w] = has ? d.o[i] : (i > 0 && d.c[i - 1] != null ? d.c[i - 1] : cc); ap[w] = !has; h[w] = -Infinity; l[w] = Infinity; }
    h[w] = Math.max(h[w], has ? d.h[i] : cc, cc, o[w]); l[w] = Math.min(l[w], has ? d.l[i] : cc, cc, o[w]); c[w] = cc; }
  return {c, o, h, l, ap, wk: true};
}
function draw() {
  if (!CUR) return;
  const {r, mp} = CUR, n = +$('pn').value, k = +$('pk').value;
  const d = mp ? CUR.d : weekly(CUR.d), U = mp ? '일' : '주', perN = mp ? per * 5 : per;
  const c = d.c, b = bands(c, n, k), L = c.length;
  // 봉 배열: 시고저가 없는 날(잠정·옛날)은 전일 종가를 시가로 근사(빈 몸통). MP 지수는 종가만.
  const O = Array(L).fill(null), Hh = Array(L).fill(null), Ll = Array(L).fill(null), AP = Array(L).fill(false);
  let end = -1;
  for (let i = 0; i < L; i++) { const cc = c[i]; if (cc == null) continue; end = i;
    if (mp) { O[i] = Hh[i] = Ll[i] = cc; AP[i] = true; continue; }
    if (d.wk) { O[i] = d.o[i]; Hh[i] = d.h[i]; Ll[i] = d.l[i]; AP[i] = d.ap[i]; continue; }
    let o = d.o ? d.o[i] : null, h = d.h ? d.h[i] : null, l = d.l ? d.l[i] : null;
    if (o == null || h == null || l == null) { o = (i > 0 && c[i - 1] != null) ? c[i - 1] : cc; h = Math.max(o, cc); l = Math.min(o, cc); AP[i] = true; }
    O[i] = o; Hh[i] = Math.max(h, o, cc); Ll[i] = Math.min(l, o, cc); }
  const candle = mode === 'candle' && !mp;
  let s = Math.max(0, L - perN); while (s < L && c[s] == null) s++;
  const lab = (mp ? CUR.lab : D.wl).slice(s), cs = c.slice(s), mid = b.mid.slice(s), up = b.up.slice(s), lo = b.lo.slice(s);
  const pbv = cs.map((v,i) => (v==null||up[i]==null||up[i]===lo[i]) ? null : (v - lo[i]) / (up[i] - lo[i]) * 100);
  const bwv = cs.map((v,i) => mid[i]==null ? null : (up[i] - lo[i]) / mid[i] * 100);
  const ptR = cs.map((v,i) => v!=null && up[i]!=null && v > up[i] ? 3 : v!=null && lo[i]!=null && v < lo[i] ? 3 : 0);
  const ptC = cs.map((v,i) => v!=null && up[i]!=null && v > up[i] ? '#ff6b6b' : '#74a7ff');
  const last = cs.length - 1, pbl = pbv[last], bwl = bwv[last];
  const bandTxt = `${n}${U}·${k}σ 기준 %B ${pbl==null?'-':pbl.toFixed(1)} · 밴드폭 ${bwl==null?'-':bwl.toFixed(1)}% · 상단 ${up[last]==null?'-':Math.round(up[last]).toLocaleString()} / 중심 ${mid[last]==null?'-':Math.round(mid[last]).toLocaleString()} / 하단 ${lo[last]==null?'-':Math.round(lo[last]).toLocaleString()}`;
  if (mp) {
    $('pt').innerHTML = `${mp.nm} 지수 ${tagOf(mp.st)}`;
    $('pi').innerHTML = `지수 ${cs[last]==null?'-':cs[last].toLocaleString(undefined,{maximumFractionDigits:1})} (${mp.d1==null?'-':(mp.d1>0?'+':'')+mp.d1+'%'})${mp.prov.length ? ' · ' + mp.prov.join(',') + ' 잠정' : ''} · ` + bandTxt
      + ` · 보유 ${mp.hold.length}종목 · ${CUR.k+1} / ${D.mp.length} MP${cs.length < n ? ` · <b style="color:#ffa94d">지수 이력 ${cs.length}일이라 ${n}일 밴드가 아직 안 그려집니다</b>` : ''}`;
  } else {
  const t = ST[r.st];
  $('pt').innerHTML = `${r.n} <span class="sub" style="font-size:13px">${r.c} · ${r.m==='P'?'코스피':'코스닥'} · ${r.s}</span> <span class="tag ${t[1]}">${t[0]}</span> 밴드 ${tdTag(r)}<span class="sub" style="font-size:12px"> ${r.tr==null?'':(r.tr>0?'+':'')+r.tr.toFixed(2)} · ${r.tw==null?'':r.tw+'주째'}</span>${isFail(r)?' <span class="tag fl">반등 주의</span>':''}`;
  const rrl = ` · 상단까지 ${pc(r.uu)}% · 중심선까지 ${pc(r.md)}% · 하단까지 ${pc(r.dl)}% · 손익비 ${rrTxt(r)}`;
  const hold = UNLOCK && HOLD[r.c] ? ' · MP ' + HOLD[r.c].map(x => `<span class="mpb">${x.sh} ${x.w.toFixed(1)}%</span>`).join('') : '';
  $('pi').innerHTML = `종가 ${r.px==null?'-':r.px.toLocaleString()} (${r.d1==null?'-':(r.d1>0?'+':'')+r.d1+'%'}) · 시총 ${r.cap==null?'-':r.cap.toLocaleString()+'억'} · `
    + bandTxt + rrl + ` · ${idx+1} / ${LIST.length}` + hold;
  }
  charts.forEach(ch => ch.destroy()); charts = [];
  const grid = {color:'#23262e'}, tick = {color:'#9aa0a6', font:{size:11}};
  const xs = {ticks:{...tick, maxTicksLimit:8, maxRotation:0}, grid};
  const common = {responsive:true, maintainAspectRatio:false, animation:false, interaction:{mode:'index', intersect:false},
    plugins:{legend:{display:false}, tooltip:{callbacks:{label: x => `${x.dataset.label}: ${x.parsed.y==null?'-':x.parsed.y.toLocaleString(undefined,{maximumFractionDigits:2})}`}}}};
  const os_ = O.slice(s), hs = Hh.slice(s), ls = Ll.slice(s), aps = AP.slice(s);
  const c1 = new Chart($('c1'), {type:'line', data:{labels:lab, datasets:[
    {label:'상단', data:up, borderColor:'#748ffc', borderWidth:1, pointRadius:0, fill:'+1', backgroundColor:'rgba(116,143,252,0.07)'},
    {label:'하단', data:lo, borderColor:'#748ffc', borderWidth:1, pointRadius:0, fill:false},
    {label:'중심선', data:mid, borderColor:'#ffa94d', borderWidth:1, borderDash:[4,3], pointRadius:0, fill:false},
    {label: mp ? '지수' : '종가', data:cs, borderColor: candle ? 'transparent' : '#e6e6e6', borderWidth:1.6, pointRadius:ptR, pointBackgroundColor:ptC, pointBorderWidth:0, fill:false},
    {label:'_h', data:hs, borderColor:'transparent', pointRadius:0, fill:false}, {label:'_l', data:ls, borderColor:'transparent', pointRadius:0, fill:false},
    ]},
    options:{...common, plugins:{...common.plugins, tooltip:{filter: x => x.dataset.label[0] !== '_', callbacks:{...common.plugins.tooltip.callbacks,
      afterBody: it => { const i = it[0] ? it[0].dataIndex : -1; if (!candle || i < 0 || cs[i] == null) return '';
        return aps[i] ? '(시고저 없음 - 전일 종가로 근사)' : `시 ${os_[i].toLocaleString()} · 고 ${hs[i].toLocaleString()} · 저 ${ls[i].toLocaleString()} · 종 ${cs[i].toLocaleString()}`; }}}},
      scales:{x:xs, y:{ticks:tick, grid}}}});
  c1.$candles = candle ? {c: cs, o: os_, h: hs, l: ls, ap: aps} : null; c1.update('none');
  charts.push(c1);
  charts.push(new Chart($('c2'), {type:'line', data:{labels:lab, datasets:[
    {label:'%B', data:pbv, borderColor:'#e599f7', borderWidth:1.3, pointRadius:0},
    {label:'100', data:lab.map(()=>100), borderColor:'#ff6b6b66', borderWidth:1, pointRadius:0, borderDash:[3,3]},
    {label:'0', data:lab.map(()=>0), borderColor:'#74a7ff66', borderWidth:1, pointRadius:0, borderDash:[3,3]}]},
    options:{...common, plugins:{...common.plugins, title:{display:true, text:'%B (0 = 하단, 100 = 상단)', color:'#9aa0a6', font:{size:11}, align:'start'}}, scales:{x:{...xs, ticks:{...xs.ticks, display:false}}, y:{ticks:tick, grid}}}}));
  charts.push(new Chart($('c3'), {type:'line', data:{labels:lab, datasets:[
    {label:'밴드폭%', data:bwv, borderColor:'#69db7c', borderWidth:1.3, pointRadius:0, fill:true, backgroundColor:'rgba(105,219,124,0.08)'}]},
    options:{...common, plugins:{...common.plugins, title:{display:true, text:'밴드폭 % (낮을수록 수축)', color:'#9aa0a6', font:{size:11}, align:'start'}}, scales:{x:xs, y:{ticks:tick, grid, beginAtZero:true}}}}));
}

mpInit();
if (location.hash.length === 7) openCode(location.hash.slice(1));
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
