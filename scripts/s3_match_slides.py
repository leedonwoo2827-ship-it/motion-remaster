# -*- coding: utf-8 -*-
"""S3 — [모드 A 전용] 전체 전사와 슬라이드별 글자를 견줘, 원본 오디오 안에서
슬라이드별 구간을 찾는다.

    output/NN/01/text.json + output/NN/02/words.json
        → output/NN/03/slide_bounds.json   [{no, start_sec, end_sec}]

경계가 이상하면 이 파일을 사람이 직접 초 단위로 고쳐도 된다 — 손편집이 이긴다는
260812 원칙 그대로, 이 JSON을 손으로 고치면 s4a 이후 그 값을 그대로 쓴다.

★ 슬라이드별로 오디오가 이미 나뉘어 있다면(모드 B) 이 스크립트는 필요 없다.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from llm.claude_provider import ClaudeProvider
from scripts.common import current_workspace, die, load_json, paths, save_json
from scripts.ticker import Ticker

SYSTEM = """너는 강의 내레이션 오디오와 슬라이드를 시간 순서로 맞추는 사람이다.

슬라이드는 순서대로 넘어가며, 내레이션은 그 순서와 같은 흐름으로 이어진다(순서가
뒤바뀌지 않는다). 각 슬라이드의 화면 글자와, 시각이 찍힌 문장 목록을 준다.

할 일: 슬라이드마다 그 내용을 말하는 구간이 m4a 안에서 언제 시작해서 언제
끝나는지 초 단위로 골라라.

규칙:
- 슬라이드는 반드시 순서대로 — 뒤 슬라이드의 시작은 앞 슬라이드의 끝보다 늦어야 한다.
- 슬라이드 사이에 뜸(무음·전환 멘트)이 있어도 된다 — 억지로 딱 붙이지 마라.
- 마지막 슬라이드의 끝은 전체 길이를 넘지 않는다.
- 첫 슬라이드의 시작은 0에 가깝다(인사말이 아주 짧게 있을 수 있다).

JSON만 출력한다."""

SCHEMA = {
    "type": "object",
    "properties": {
        "slides": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "no": {"type": "integer"},
                    "start_sec": {"type": "number"},
                    "end_sec": {"type": "number"},
                },
                "required": ["no", "start_sec", "end_sec"],
            },
        }
    },
    "required": ["slides"],
}


def build_prompt(slides: List[Dict[str, Any]], transcript: Dict[str, Any]) -> str:
    slide_lines = [f"{s['no']}. {s['text'] or '(글자 없음)'}" for s in slides]
    seg_lines = [f"{i}. ({s['start']:.1f}초) {s['text']}"
                 for i, s in enumerate(transcript["segments"], 1)]
    return (f"슬라이드 {len(slides)}장 · 내레이션 전체 길이 {transcript['duration']:.1f}초\n\n"
            f"── 슬라이드별 화면 글자 ──\n" + "\n".join(slide_lines) +
            f"\n\n── 내레이션 문장(시작 시각 포함) ──\n" + "\n".join(seg_lines))


def main() -> None:
    P = paths(current_workspace())
    print(f"워크스페이스 — {P.ws.name}")
    slides_path = P.slides / "text.json"
    words_path = P.full / "words.json"
    if not slides_path.is_file():
        die(f"{slides_path} 가 없습니다 — s1을 먼저 돌리세요")
    if not words_path.is_file():
        die(f"{words_path} 가 없습니다 — s2_transcribe_full을 먼저 돌리세요")

    slides = load_json(slides_path)
    transcript = load_json(words_path)

    print(f"슬라이드 {len(slides)}장 · 문장 {len(transcript['segments'])}개 — 경계 찾는 중…")
    p = ClaudeProvider(model="", effort="medium", allowed_tools=[], max_turns=1, budget_usd=2.0)
    prompt = build_prompt(slides, transcript)
    with Ticker("Claude 응답 기다리는 중"):
        out = p.structured(SYSTEM, [{"role": "user", "content": prompt}], schema=SCHEMA)

    rows = sorted(out.get("slides") or [], key=lambda r: int(r["no"]))
    # 순서·겹침 정리 — 사람이 나중에 손으로 고칠 수 있게 값은 그대로 두되, 역전만 막는다
    dur = float(transcript["duration"])
    prev_end = 0.0
    for r in rows:
        r["start_sec"] = round(max(float(r["start_sec"]), prev_end), 2)
        r["end_sec"] = round(min(max(float(r["end_sec"]), r["start_sec"] + 0.5), dur), 2)
        prev_end = r["end_sec"]

    out_path = P.bounds / "slide_bounds.json"
    save_json(out_path, rows)
    print(f"완료 · ${p.last_cost_usd:.2f} — {out_path}")
    for r in rows:
        print(f"  {r['no']:>3}. {r['start_sec']:>7.1f}s ~ {r['end_sec']:>7.1f}s")
    print("경계가 이상하면 이 파일을 직접 고친 뒤 s4a부터 다시 돌리세요.")


if __name__ == "__main__":
    main()
