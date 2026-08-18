# -*- coding: utf-8 -*-
"""S4b — [모드 B: 슬라이드별로 오디오가 이미 나뉘어 있을 때] 그냥 재인코딩해 모은다.

    output/NN/00/audio/<아무 이름>.mp3|wav|m4a|…  (파일명 순서 = 슬라이드 순서)
        → output/NN/04/001.m4a … NNN.m4a   (포맷과 상관없이 전부 .m4a로 통일)

자르기가 필요 없다 — 파일 하나가 곧 슬라이드 하나다. 포맷만 .m4a(aac)로
맞춰서 s5 이후가 모드 A와 똑같이 동작하게 한다.

★ 파일 이름 순서가 슬라이드 순서와 같아야 한다(정렬 기준: 파일명). 01.mp3처럼
  앞자리 숫자를 붙여 두면 가장 안전하다.
★ 원본 내레이션이 한 파일이라면(모드 A) 이 스크립트 대신 s2_transcribe_full →
  s3_match_slides → s4a_cut_audio를 쓴다.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.common import AUDIO_EXTS, current_workspace, die, paths, slide_texts


def reencode(ff: str, src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(
        [ff, "-hide_banner", "-loglevel", "error", "-y",
         "-i", str(src), "-vn", "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
         str(dst)],
        capture_output=True, text=True)
    if r.returncode != 0 or not dst.is_file():
        die(f"{dst.name} 변환 실패: {(r.stderr or '')[:200]}")


def main() -> None:
    P = paths(current_workspace())
    print(f"워크스페이스 — {P.ws.name}")

    if not P.context_audio.is_dir():
        die(f"{P.context_audio} 폴더가 없습니다 — 슬라이드별 오디오 파일을 그 안에 넣으세요")

    files = sorted(p for p in P.context_audio.iterdir()
                   if p.suffix.lower() in AUDIO_EXTS)
    if not files:
        die(f"{P.context_audio} 안에 오디오 파일이 없습니다")

    n_slides = len(slide_texts(P))
    if len(files) != n_slides:
        print(f"경고: 오디오 {len(files)}개인데 슬라이드는 {n_slides}장입니다 — "
              f"파일 순서가 슬라이드 순서와 맞는지 확인하세요")

    ff = shutil.which("ffmpeg")
    if not ff:
        die("ffmpeg를 찾지 못했습니다")

    print(f"{len(files)}개 재인코딩 중…")
    for i, f in enumerate(files, 1):
        dst = P.audio / f"{i:03d}.m4a"
        reencode(ff, f, dst)
        print(f"  {f.name} → {dst.name}")
    print(f"완료 — {P.audio}")


if __name__ == "__main__":
    main()
