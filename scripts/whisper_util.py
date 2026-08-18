# -*- coding: utf-8 -*-
"""faster-whisper 로딩·전사를 한 곳에 모아 둔다 — s2·s5가 같이 쓴다.

모델을 파일마다 새로 불러오면 슬라이드 30장짜리 덱에서 30번 로딩하게 된다.
그래서 모델 객체는 호출부가 한 번만 만들어 넘긴다(load_model).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List


def load_model(model_size: str = "medium", device: str = "cpu", compute_type: str = "int8"):
    from faster_whisper import WhisperModel

    print(f"모델 불러오는 중 — {model_size} ({device}/{compute_type})")
    return WhisperModel(model_size, device=device, compute_type=compute_type)


def transcribe_file(model, audio: Path, *, verbose: bool = True) -> Dict[str, Any]:
    """음성 파일 하나 → {duration, segments, words}. words 는 이 파일 시작을 0초로 본다."""
    segments, info = model.transcribe(str(audio), language="ko", word_timestamps=True)

    seg_rows: List[Dict[str, Any]] = []
    word_rows: List[Dict[str, Any]] = []
    for seg in segments:
        seg_rows.append({"start": round(seg.start, 2), "end": round(seg.end, 2),
                         "text": seg.text.strip()})
        for w in (seg.words or []):
            word_rows.append({"word": w.word.strip(), "start": round(w.start, 2),
                              "end": round(w.end, 2)})
        if verbose:
            print(f"  {seg.start:7.1f}s  {seg.text.strip()[:60]}")

    return {"duration": round(float(info.duration), 2),
            "segments": seg_rows, "words": word_rows}
