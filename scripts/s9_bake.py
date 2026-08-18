# -*- coding: utf-8 -*-
"""S9 — [공통] deck.mp4 + deck-zones.json → 라벨·빛 애니메이션이 입혀진 최종 mp4.

    output/NN/06/deck.mp4 + output/NN/06/deck-zones.json
        → tools/motion/remaster.py 실행
        → output/NN/06/deck-시안95초.mp4  (--preview)
        → output/NN/06/deck-motion.mp4    (기본, 전체)

오디오 트랙은 remaster.py가 원본을 그대로 스트림 복사한다 — s4a/s4b가 만든 그
내레이션이 최종 소리다.

값(VALS)은 260812에서 손으로 고른 그대로다 — 빛의 세기·주기·글자 뜨는 속도.
바꾸고 싶으면 이 파일의 VALS만 고치면 된다(엔진 코드는 안 건드린다).
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.common import ROOT, current_workspace, die, paths, zones_json

VALS = [
    "--text-sheen", "1.4", "--text-sheen-dur", "2.0",
    "--text-sheen-amp", "0.45", "--text-sheen-wide", "0.11",
    "--text-dur", "1.25", "--text-gap", "0.40",
    "--out-dur", "0.45", "--drift", "0", "--pan", "0",
]


def main() -> None:
    ap = argparse.ArgumentParser(description="zones.json대로 모션 mp4를 굽는다")
    ap.add_argument("--preview", action="store_true", help="앞 95초만 (시안)")
    a = ap.parse_args()

    P = paths(current_workspace())
    print(f"워크스페이스 — {P.ws.name}")
    if not P.deck_mp4.is_file():
        die(f"{P.deck_mp4} 가 없습니다 — s6을 먼저 돌리세요")
    zj = zones_json(P.deck_mp4)
    if not zj.is_file():
        die(f"{zj} 가 없습니다 — s7·s8을 먼저 돌리세요")

    remaster = ROOT / "tools" / "motion" / "remaster.py"
    out = P.deck_mp4.with_name("deck-시안95초.mp4") if a.preview else P.deck_mp4.with_name("deck-motion.mp4")

    args = [sys.executable, str(remaster), str(P.deck_mp4), "--zones", str(zj),
           "-o", str(out), *VALS]
    if a.preview:
        args += ["--limit", "95"]

    print(("시안(95초) " if a.preview else "전체 ") + "굽는 중…")
    r = subprocess.run(args, cwd=str(remaster.parent))
    if r.returncode != 0:
        die(f"굽기 실패 (종료 {r.returncode})")
    print(f"완료 — {out}")


if __name__ == "__main__":
    main()
