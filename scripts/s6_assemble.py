# -*- coding: utf-8 -*-
"""S6 — [공통] 슬라이드 PNG + 슬라이드별 오디오 → 슬라이드별 mp4 → 이어 붙여 deck.mp4로.

    output/NN/01/NNN.png + output/NN/04/NNN.m4a
        → output/NN/06/_seg/NNN.mp4  (한 장씩)
        → output/NN/06/deck.mp4      (전부 이어 붙인 것 — 마스크 지정기의 입력)

슬라이드 목록은 01/text.json(s1이 낸 것)을 기준으로 삼는다 — 모드 A는
slide_bounds.json이 있고 모드 B는 없으므로, 그 둘에 기대지 않는 공통 기준이다.

이 mp4에 실린 오디오가 최종 오디오다 — remaster.py는 이 오디오 트랙을 그대로
스트림 복사하고 절대 다시 인코딩하지 않는다.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from render.ff import concat, image_audio_clip
from scripts.common import current_workspace, die, paths, slide_texts


def main() -> None:
    P = paths(current_workspace())
    print(f"워크스페이스 — {P.ws.name}")
    slides = slide_texts(P)

    segs = []
    print(f"{len(slides)}장 조각 만드는 중…")
    for s in slides:
        no = int(s["no"])
        png = P.slides / f"{no:03d}.png"
        audio = P.audio / f"{no:03d}.m4a"
        if not png.is_file():
            die(f"{png} 가 없습니다 — s1을 먼저 돌리세요")
        if not audio.is_file():
            die(f"{audio} 가 없습니다 — s4a 또는 s4b를 먼저 돌리세요")
        dst = P.seg / f"{no:03d}.mp4"
        ok, err = image_audio_clip(png, dst, audio=audio)
        if not ok:
            die(f"{no:03d} 조각 만들기 실패: {err}")
        segs.append(dst)
        print(f"  {no:03d}.mp4")

    print("이어 붙이는 중…")
    ok, err = concat(segs, P.deck_mp4)
    if not ok:
        die(f"이어 붙이기 실패: {err}")
    print(f"완료 — {P.deck_mp4}")


if __name__ == "__main__":
    main()
