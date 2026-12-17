"""
저녁 밴드 갱신(2026-12-09 사용자 "밴드 갱신을 저녁에 하는게 좋긴하겠네 그럼").

사용자는 장 마감 뒤(보통 17~18시) DataGuide로 `data/manual/기업 밴드 찾기 2 - 갱신용.xlsx`를 저장한다.
예전엔 다음 날 07:30 파이프라인에서야 반영돼서 저녁·아침 홈페이지와 브리핑이 하루 늦어 보였다.
→ 작업 스케줄러(KRX-Band-Evening)가 평일 17:00~23:00 사이 20분마다 이 스크립트를 부르고,
  갱신용 파일이 "오늘 저장됐고 마지막 저녁 갱신 이후 바뀌었으면" 밴드 관련 페이지만 다시 빌드해서 올린다.

- KRX Open API 당일 데이터는 대개 다음 날 아침에야 나오므로 KRX 수집 단계는 넣지 않는다
  (추세선·볼린저·상대강도 등은 band_store 일별 시총으로 오늘을 이어 붙여 그린다). 아침 파이프라인은 그대로 다시 돈다.
- 20:00~20:20은 MP 파이프라인(20:05)과 git이 부딪히지 않게 건너뛴다(다음 20분 뒤 실행에서 처리).
- 같은 파일로 두 번 돌지 않게 data/screening/cache/band_evening_stamp.txt에 처리한 파일 수정 시각을 적는다.
"""
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = BASE_DIR / "scripts"
LOGS_DIR = BASE_DIR / "logs"
PYTHON = sys.executable
BAND_FILE = BASE_DIR / "data" / "manual" / "기업 밴드 찾기 2 - 갱신용.xlsx"
STAMP = BASE_DIR / "data" / "screening" / "cache" / "band_evening_stamp.txt"
LOCK = BASE_DIR / "data" / "screening" / "cache" / "band_evening.lock"

STEPS = [
    "build_op_band_v2.py",            # band_store에 갱신용을 덧붙이고 일별 시총 캐시 저장 - 맨 먼저
    "build_estimate_revision.py",
    "build_sector_ma_breadth.py",
    "build_sector_trading_value.py",
    "build_pbr_band.py",
    "build_holdco.py",
    "build_flow_analysis.py",
    "build_flow_stocks.py",
    "build_flow_lab.py",
    "build_yoy_accel_tracker.py",
    "build_sector_yoy_accel_tracker.py",
    "build_market_phase.py",
    "build_relative_strength.py",
    "build_beat_days.py",
    "build_bollinger_stocks.py",
    "build_sector_bb_trend.py",
    "build_bb_pick.py",               # 추정치(build_estimate_revision)·섹터 볼린저 json 둘 다 쓴 뒤
    "build_gap_page.py",              # 섹터 볼린저 json의 날짜 표를 씀
    "build_quant_rank.py",
    "build_home.py",
]


def main():
    now = datetime.now()
    if not BAND_FILE.exists():
        print("갱신용 파일 없음")
        return 0
    mtime = BAND_FILE.stat().st_mtime
    if datetime.fromtimestamp(mtime).date() != now.date():
        print(f"갱신용 파일이 오늘 저장된 게 아님({datetime.fromtimestamp(mtime):%Y-%m-%d %H:%M}) - 건너뜀")
        return 0
    if STAMP.exists() and STAMP.read_text(encoding="utf-8").strip() == f"{mtime:.0f}":
        print("이미 이 파일로 저녁 갱신함 - 건너뜀")
        return 0
    if now.hour == 20 and now.minute < 20:
        print("20:00~20:20은 MP 파이프라인 시간 - 다음 실행에서 처리")
        return 0
    if now.timestamp() - mtime < 120:
        print("파일 저장 직후(2분 이내) - 저장이 끝나도록 다음 실행에서 처리")
        return 0
    if LOCK.exists() and now.timestamp() - LOCK.stat().st_mtime < 3600:
        print("다른 저녁 갱신이 실행 중 - 건너뜀")
        return 0
    LOCK.write_text(str(os.getpid()), encoding="utf-8")

    LOGS_DIR.mkdir(exist_ok=True)
    log_path = LOGS_DIR / f"{now:%Y-%m-%d}-band-evening.log"
    ok = True
    try:
        with open(log_path, "a", encoding="utf-8") as log_f:
            def write(line):
                log_f.write(line + "\n")
                log_f.flush()

            write(f"\n===== 저녁 밴드 갱신 시작 {now.isoformat()} (갱신용 저장 {datetime.fromtimestamp(mtime):%H:%M}) =====")
            env = dict(os.environ, PYTHONIOENCODING="utf-8")
            for s in STEPS:
                t0 = datetime.now()
                r = subprocess.run([PYTHON, str(SCRIPTS_DIR / s)], cwd=BASE_DIR, capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", env=env)
                tail = "\n".join([ln for ln in r.stdout.splitlines() if "Warning" not in ln][-4:])
                write(f"--- {s} rc={r.returncode} {(datetime.now() - t0).seconds}s\n{tail}")
                if r.returncode != 0:
                    ok = False
                    write("[STDERR]\n" + "\n".join(r.stderr.splitlines()[-15:]))

            write("--- git 배포")
            g = lambda *a: subprocess.run(["git", *a], cwd=BASE_DIR, capture_output=True, text=True,
                                          encoding="utf-8", errors="replace")
            g("add", "-A", "docs", "data")
            g("reset", "-q", "--", str(STAMP), str(LOCK))
            if g("diff", "--cached", "--quiet").returncode != 0:
                g("commit", "-m", f"저녁 밴드 갱신 {now:%Y-%m-%d}")
                if g("pull", "--rebase", "-q").returncode != 0:
                    g("rebase", "--abort")
                    g("pull", "--no-rebase", "-q")
                p = g("push", "-q")
                write("git push 완료" if p.returncode == 0 else f"경고: git push 실패\n{p.stderr}")
            else:
                write("변경 없음")
            write(f"===== 저녁 밴드 갱신 끝 {datetime.now().isoformat()} (성공={ok}) =====")
        STAMP.write_text(f"{mtime:.0f}", encoding="utf-8")
    finally:
        LOCK.unlink(missing_ok=True)
    return 0 if ok else 1


if __name__ == "__main__":
    from keep_awake import keep_awake
    keep_awake()   # 도는 동안 PC가 절전으로 들어가지 않게
    sys.exit(main())
