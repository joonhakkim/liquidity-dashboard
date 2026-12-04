"""
시장 대비 강한 종목 장중 잠정 반영(작업 스케줄러 'Beat-Days-Live', 평일 09:10·10:00·13:00 - 2026-12-02 사용자 요청).
네이버 모바일 API 전 종목 등락률로 오늘 한 줄을 붙여 docs/beat_days.html만 다시 만들고 그 파일 하나만 커밋·푸시한다.
확정은 사용자가 '기업 밴드 찾기 2 - 갱신용'을 올린 뒤 밴드 갱신(build_beat_days 정상 실행)이 덮어쓴다.
2026-12-04: 10시 이후 실행(10:00·13:00)에는 종목 볼린저 밴드(docs/bollinger_stocks.html)와 자동 추세선(docs/trendlines.html)도 같이 잠정 반영.
휴장일·시세 날짜가 오늘이 아니면 아무것도 올리지 않는다.
"""
import os
import subprocess
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))
from keep_awake import keep_awake  # noqa: E402

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
REL = ["docs/beat_days.html"]
BB_REL = ["docs/bollinger_stocks.html", "docs/bollinger_stock_data"]
LOG = os.path.join(BASE, "logs", f"{datetime.now():%Y-%m-%d}-beat-live.log")


def log(msg):
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"[{datetime.now():%H:%M:%S}] {msg}\n")


def git(*args):
    return subprocess.run(["git", *args], cwd=BASE, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def main():
    keep_awake()
    now = datetime.now()
    if now.weekday() >= 5:
        log("주말 - 건너뜀"); return
    try:
        import build_beat_days
        import live_intraday
        snap, idx, ts = live_intraday.fetch_snapshot()
        if (ts or "")[:10] != now.strftime("%Y-%m-%d"):
            log(f"시세 날짜 {(ts or '')[:10]} != 오늘 - 휴장으로 보고 올리지 않음"); return
        live = {"date": now.strftime("%Y%m%d"), "ret": snap["ret"].dropna().to_dict(), "kospi": idx["KOSPI"][0],
                "kospi_ret": idx["KOSPI"][1] / 100, "ts": now.strftime("%H:%M")}
        git("pull", "--rebase", "--autostash", "-q")
        build_beat_days.main(live)
    except BaseException as e:  # noqa: BLE001
        log(f"계산 실패: {e}"); return
    rel = list(REL)
    if now.hour >= 10:
        try:
            import build_bollinger_stocks
            build_bollinger_stocks.main(live)
            rel += BB_REL
            import build_trendlines
            build_trendlines.main(live)
            rel += ["docs/trendlines.html"]
        except BaseException as e:  # noqa: BLE001
            log(f"볼린저 계산 실패: {e}")
    if git("diff", "--quiet", "--", *rel).returncode == 0 and not git("ls-files", "--others", "--exclude-standard", "--", *rel).stdout.strip():
        log("변경 없음(이미 그 날짜 값이 있음)"); return
    for attempt in range(4):
        git("add", "--", *rel)
        r2 = git("commit", "-m", f"시장대비 강한 종목·볼린저 장중 잠정 {now:%Y-%m-%d %H:%M}", "--", *rel)
        if r2.returncode != 0 and "nothing to commit" not in (r2.stdout + r2.stderr):
            log(f"git commit 실패({(r2.stdout + r2.stderr).strip()[:200]})"); time.sleep(3); continue
        if git("push", "-q").returncode == 0:
            log("푸시 완료"); return
        if git("pull", "--rebase", "--autostash", "-q").returncode != 0:
            git("rebase", "--abort"); log("pull --rebase 실패 - 되돌림")
        time.sleep(3)
    log("푸시 최종 실패")


if __name__ == "__main__":
    main()
