# -*- coding: utf-8 -*-
"""S4a — [모드 A: 내레이션이 한 파일] slide_bounds.json 대로 원본 오디오를 슬라이드별로 자른다.

    output/NN/00/<내레이션>.mp3|wav|m4a|… + output/NN/03/slide_bounds.json
        → output/NN/04/001.m4a … NNN.m4a   (포맷과 상관없이 전부 .m4a로 통일)

★ `-ss`를 `-i` **뒤**에 둔다(정확한 초 단위 자르기). 입력 앞에 두면 빨리 넘어가는
  대신 가장 가까운 키프레임으로 반올림돼 슬라이드 경계가 흔들린다.
★ 슬라이드별로 오디오가 이미 나뉘어 있다면(모드 B) 이 스크립트 대신
  s4b_split_audio.py를 쓴다.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.common import AUDIO_EXTS, current_workspace, die, load_json, paths


def cut(ff: str, src: Path, start: float, end: float, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(
        [ff, "-hide_banner", "-loglevel", "error", "-y",
         "-i", str(src), "-ss", f"{start:.3f}", "-to", f"{end:.3f}",
         "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
         str(dst)],
        capture_output=True, text=True)
    if r.returncode != 0 or not dst.is_file():
        die(f"{dst.name} 자르기 실패: {(r.stderr or '')[:200]}")


def main() -> None:
    P = paths(current_workspace())
    print(f"워크스페이스 — {P.ws.name}")

    bounds_path = P.bounds / "slide_bounds.json"
    if not bounds_path.is_file():
        die(f"{bounds_path} 가 없습니다 — s3을 먼저 돌리세요")

    # s2가 원본을 이미 00/ 안에 보관해 뒀다 — 그중 오디오 파일을 찾는다
    cands = [p for p in P.context.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXTS] \
        if P.context.is_dir() else []
    if not cands:
        die(f"{P.context} 에 원본 오디오가 없습니다 — s2_transcribe_full을 먼저 돌리세요")
    if len(cands) > 1:
        print(f"경고: {P.context} 에 오디오가 {len(cands)}개 — {cands[0].name}을 씁니다")
    src = cands[0]

    ff = shutil.which("ffmpeg")
    if not ff:
        die("ffmpeg를 찾지 못했습니다")

    bounds = load_json(bounds_path)
    print(f"{len(bounds)}장 자르는 중… (원본: {src.name})")
    for r in bounds:
        no = int(r["no"])
        dst = P.audio / f"{no:03d}.m4a"
        cut(ff, src, float(r["start_sec"]), float(r["end_sec"]), dst)
        print(f"  {no:03d}.m4a — {r['end_sec'] - r['start_sec']:.1f}초")
    print(f"완료 — {P.audio}")


if __name__ == "__main__":
    main()
