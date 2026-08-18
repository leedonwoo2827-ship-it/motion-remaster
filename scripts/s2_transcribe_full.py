# -*- coding: utf-8 -*-
"""S2 — [모드 A: 내레이션이 한 파일로 이어져 있을 때] 그 파일 전체를 1회 전사한다.

    output/NN/00/<내레이션>.mp3|wav|m4a|…
        → output/NN/02/words.json  {duration, segments, words}

포맷은 안 가린다 — ffmpeg가 디코딩하는 것이면(mp3·wav·m4a·flac·…) 다 된다.
이 결과는 s3(슬라이드 경계 찾기)에만 쓰인다. 실제로 상자 시각을 채울 때 쓰는
단어 타임스탬프는 s4a로 자른 뒤 s5가 슬라이드별로 다시 잰다(그게 더 깔끔하다
— 전체를 한 번 슬라이스하는 것보다 잘라낸 클립을 다시 재는 쪽이 오차가 안 쌓인다).

인자 없이 돌리면 워크스페이스의 00/ 안에서 오디오를 알아서 찾는다(웹 UI로
드랍했을 땐 이미 거기 있다). 다른 데 있는 파일을 쓰려면 경로를 넘긴다 — 그러면
00/ 안으로 복사해 보관해 둔다.

★ 슬라이드별로 오디오가 이미 나뉘어 있다면(모드 B) 이 스크립트는 필요 없다 —
  s4b_split_audio.py로 건너뛴다.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.common import AUDIO_EXTS, current_workspace, die, paths, save_json
from scripts.whisper_util import load_model, transcribe_file


def _find_audio(P) -> Path:
    cands = [p for p in P.context.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXTS] \
        if P.context.is_dir() else []
    if not cands:
        die(f"{P.context} 에 오디오가 없습니다 — 경로를 인자로 넘기거나 먼저 넣어 두세요")
    if len(cands) > 1:
        print(f"경고: {P.context} 에 오디오가 {len(cands)}개 — {cands[0].name}을 씁니다")
    return cands[0]


def main() -> None:
    ap = argparse.ArgumentParser(description="[모드 A] 내레이션 전체 전사 — 슬라이드 경계 찾기용")
    ap.add_argument("audio", nargs="?", default=None,
                    help="내레이션 파일 경로 (안 주면 워크스페이스 00/ 안에서 찾는다)")
    ap.add_argument("--model", default="medium", help="whisper 모델 크기 (기본 medium)")
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--compute-type", default="int8")
    a = ap.parse_args()

    P = paths(current_workspace())
    print(f"워크스페이스 — {P.ws.name}")
    P.context.mkdir(parents=True, exist_ok=True)

    if a.audio:
        audio = Path(a.audio).expanduser().resolve()
        if not audio.is_file():
            die(f"오디오 파일이 없습니다: {audio}")
        if audio.suffix.lower() not in AUDIO_EXTS:
            print(f"경고: 확장자 {audio.suffix}는 낯설지만 일단 시도합니다 (ffmpeg가 알면 됩니다)")
        kept = P.context / audio.name
        if audio.resolve() != kept.resolve():
            kept.write_bytes(audio.read_bytes())
            audio = kept
    else:
        audio = _find_audio(P)

    model = load_model(a.model, a.device, a.compute_type)
    print(f"전사 중… ({audio.name})")
    data = transcribe_file(model, audio)

    out = P.full / "words.json"
    save_json(out, data)
    print(f"완료 — {data['duration']:.1f}초 · 문장 {len(data['segments'])}개 · "
          f"단어 {len(data['words'])}개 · {out}")


if __name__ == "__main__":
    main()
