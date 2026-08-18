# -*- coding: utf-8 -*-
"""S5 — [공통] 슬라이드별 오디오를 각각 전사한다. 모드 A·B가 여기서 합류한다.

    output/NN/04/NNN.m4a  (모드 A는 s4a가, 모드 B는 s4b가 만든 것)
        → output/NN/05/NNN.json  {duration, segments, words}

★ 이 단어 타임스탬프는 **그 슬라이드 클립 자체의 0초부터** 잰다. 전체 오디오를
  한 번에 잘라 재사용하는 것보다, 잘라낸 클립을 다시 재는 쪽이 오차가 안 쌓이고,
  s8(상자 시각 채우기)이 구간 오프셋을 계산할 필요가 없어져 더 단순해진다.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.common import current_workspace, die, paths, save_json, slide_texts
from scripts.whisper_util import load_model, transcribe_file


def main() -> None:
    ap = argparse.ArgumentParser(description="[공통] 슬라이드별 오디오 전사")
    ap.add_argument("--model", default="medium", help="whisper 모델 크기 (기본 medium)")
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--compute-type", default="int8")
    a = ap.parse_args()

    P = paths(current_workspace())
    print(f"워크스페이스 — {P.ws.name}")

    n_slides = len(slide_texts(P))
    files = sorted(P.audio.glob("*.m4a"))
    if not files:
        die(f"{P.audio} 에 오디오가 없습니다 — s4a 또는 s4b를 먼저 돌리세요")
    if len(files) != n_slides:
        print(f"경고: 오디오 {len(files)}개인데 슬라이드는 {n_slides}장입니다")

    model = load_model(a.model, a.device, a.compute_type)
    print(f"{len(files)}개 전사 중…")
    for f in files:
        data = transcribe_file(model, f, verbose=False)
        out = P.words / f"{f.stem}.json"
        save_json(out, data)
        print(f"  {f.stem}.json — {data['duration']:.1f}초 · 단어 {len(data['words'])}개")
    print(f"완료 — {P.words}")


if __name__ == "__main__":
    main()
