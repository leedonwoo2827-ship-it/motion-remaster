# -*- coding: utf-8 -*-
"""S8 — [공통] 상자마다 "실제로 그 말을 하는" 시각을 찾아 zones.json에 써 넣는다.

    output/NN/06/deck-zones.json (사람이 그린 상자, 시각은 비어 있음)
    + output/NN/05/NNN.json (그 슬라이드 오디오 자체의 실측 단어 타임스탬프)
        → 상자를 ffmpeg로 오려 Claude vision에 보여 주고, 그 슬라이드의
          실제 단어 목록에서 어디부터 어디까지 말하는 상자인지 고르게 한다
        → deck-zones.json 을 덮어쓴다 (자리·크기·종류는 그대로, 시각만 채운다)

260812의 s13b_order.py와 같은 구조이되, cue 소스가 글자수 추정 SRT가 아니라
s5의 실제 단어 타임스탬프라는 점이 다르다. at·until을 **둘 다 명시적으로** 채운다
— 다음 상자가 뜰 때까지 기다리지 않고, 그 라벨을 실제로 말하는 동안만 빛나야 하므로.

★ 05/NNN.json은 이미 그 슬라이드 클립 자체의 0초 기준이라(s5 참고),
  모드 A·B를 가리지 않고 여기선 구간 오프셋 계산이 필요 없다.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from llm.claude_provider import ClaudeProvider
from scripts.common import (current_workspace, die, load_json, mmss, paths, save_json,
                            stills_dir, zones_json)
from scripts.ticker import Ticker

PAD = 6
SHEET_W = 900

SYSTEM = """너는 강의 영상의 자막과 화면을 맞추는 사람이다.

슬라이드에서 오려 낸 **글자 상자**를 하나씩 준다. 그림 앞에 「상자 N」이라고
번호가 적혀 있다. 그리고 이 슬라이드의 **실제 음성인식 단어 목록**을
번호·시각과 함께 준다(추정이 아니라 실측이다).

할 일은 둘이다.
1. 상자마다 **무슨 글자인지 그대로 읽어라**(text).
2. 그 글자가 **몇 번 단어부터 몇 번 단어까지 말할 때** 나오는지 골라라
   (from_word, to_word — 단어 목록의 번호, 1부터. 어디에도 안 걸리면 둘 다 0).

고르는 기준:
- 상자 글자와 뜻이 같은 말이 나오는 구간을 고른다. 토씨 하나까지 같을 필요는 없다
  (예: 상자가 「엔진 상태 68점」이면 "엔진", "상태", "68", "점"이 나오는 구간).
- 슬라이드 제목처럼 장 전체를 아우르는 말은 **가장 먼저 나오는 구간**으로 본다.
- 여러 상자가 겹치는 구간을 가리켜도 된다.

JSON만 출력한다."""

SCHEMA = {
    "type": "object",
    "properties": {
        "boxes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "n": {"type": "integer"},
                    "text": {"type": "string"},
                    "from_word": {"type": "integer"},
                    "to_word": {"type": "integer"},
                },
                "required": ["n", "text", "from_word", "to_word"],
            },
        }
    },
    "required": ["boxes"],
}


def _crop_boxes(still: Path, boxes: List[Dict[str, Any]], out_dir: Path,
                ff: str) -> List[Dict[str, Any]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    parts = []
    for i, b in enumerate(boxes, 1):
        x = max(0, int(b["x"]) - PAD)
        y = max(0, int(b["y"]) - PAD)
        w = int(b["w"]) + PAD * 2
        h = int(b["h"]) + PAD * 2
        p = out_dir / f"{i:02d}.png"
        vf = f"crop={w}:{h}:{x}:{y}"
        if w > SHEET_W:
            vf += f",scale={SHEET_W}:-1"
        r = subprocess.run([ff, "-v", "error", "-y", "-i", str(still),
                            "-vf", vf, "-frames:v", "1", str(p)],
                           capture_output=True, text=True, timeout=60)
        if r.returncode != 0 or not p.is_file():
            die(f"{i}번 상자를 오리지 못했습니다: {(r.stderr or '')[:120]}")
        parts.append({"text": f"상자 {i}", "image": p})
    return parts


def run_one(no: int, scene: Dict[str, Any], boxes: List[Dict[str, Any]],
           words: List[Dict[str, Any]], p: ClaudeProvider, still: Path,
           tmp_root: Path, ff: str) -> List[Dict[str, Any]]:
    boxes = sorted(boxes, key=lambda b: (b["y"], b["x"]))
    parts = _crop_boxes(still, boxes, tmp_root / f"_order-{no:03d}", ff)

    word_lines = "\n".join(f"{i}. ({w['start']:.1f}s) {w['word']}"
                           for i, w in enumerate(words, 1))
    intro = (f"슬라이드 {no}번 · 상자 {len(boxes)}개 · 단어 {len(words)}개\n\n"
             f"── 이 슬라이드의 실제 단어(초는 이 슬라이드 시작 기준) ──\n{word_lines}")

    with Ticker(f"{no}장 · Claude 응답 기다리는 중"):
        raw = p.vision(SYSTEM, parts, schema=SCHEMA, intro=intro)
    read = {int(r["n"]): r for r in (raw.get("boxes") or []) if r.get("n")}

    scene_len = float(scene.get("len") or 0)
    body = max(1.0, scene_len - 0.60)
    n = len(words)

    for i, b in enumerate(boxes, 1):
        r = read.get(i) or {}
        fw, tw = int(r.get("from_word") or 0), int(r.get("to_word") or 0)
        b["_text"] = (r.get("text") or "").strip()
        if 1 <= fw <= n and 1 <= tw <= n:
            b["at"] = round(min(words[fw - 1]["start"], body - 0.5), 1)
            b["until"] = round(min(max(words[tw - 1]["end"], b["at"] + 0.5), body), 1)
        else:
            b["at"] = None
            b["until"] = None

    # 시각이 없는 상자는 앞뒤를 보며 순서대로 채운다(사람이 위→아래로 그린 순서를 지킨다)
    boxes.sort(key=lambda b: (b["at"] is None, b["at"] or 0, b["y"], b["x"]))
    for i, b in enumerate(boxes):
        if b["at"] is None:
            prev_end = boxes[i - 1]["until"] if i else 0.0
            b["at"] = round(min(body - 0.5, prev_end + 0.4), 1)
            b["until"] = round(min(body, b["at"] + 3.0), 1)

    return boxes


def main() -> None:
    P = paths(current_workspace())
    print(f"워크스페이스 — {P.ws.name}")
    if not P.deck_mp4.is_file():
        die(f"{P.deck_mp4} 가 없습니다 — s6을 먼저 돌리세요")
    zj_path = zones_json(P.deck_mp4)
    if not zj_path.is_file():
        die(f"{zj_path} 가 없습니다 — s7에서 마스크 지정기로 상자를 그리고 zones.json을 받으세요")

    zj = load_json(zj_path)

    ff = shutil.which("ffmpeg")
    if not ff:
        die("ffmpeg를 찾지 못했습니다")
    stills = stills_dir(P.deck_mp4)
    tmp_root = zj_path.parent / "_order_crops"

    p = ClaudeProvider(model="", effort="medium", allowed_tools=[], max_turns=1, budget_usd=2.0)

    scenes = [s for s in (zj.get("scenes") or []) if (s.get("boxes") or [])]
    print(f"{len(scenes)}장 시각 채우는 중…")
    total_cost = 0.0
    for sc in scenes:
        no = int(sc["i"]) + 1
        words_path = P.words / f"{no:03d}.json"
        if not words_path.is_file():
            print(f"  {no}장 — {words_path.name} 없음(s5를 먼저 돌리세요), 건너뜀")
            continue
        still = stills / f"s{no - 1:02d}.png"
        if not still.is_file():
            print(f"  {no}장 — 스틸이 없음({still.name}), 건너뜀")
            continue

        words = load_json(words_path)["words"]
        if not words:
            print(f"  {no}장 — 이 슬라이드에 단어가 없음, 건너뜀")
            continue

        fresh = run_one(no, sc, sc["boxes"], words, p, still, tmp_root, ff)
        total_cost += p.last_cost_usd

        out_boxes = []
        for fb in fresh:
            t = mmss(fb["at"]) + "~" + mmss(fb["until"])
            out_boxes.append({"x": fb["x"], "y": fb["y"], "w": fb["w"], "h": fb["h"],
                              "kind": fb.get("kind") or "text", "t": t})
        sc["boxes"] = out_boxes
        head = " · ".join(f"{fb['at']}s {fb.get('_text', '')[:12]}" for fb in fresh[:3])
        print(f"  {no}장 · 상자 {len(out_boxes)}개 — {head}")

    save_json(zj_path, zj)
    print(f"완료 · ${total_cost:.2f} — {zj_path}")
    print("s9_bake.py --preview 로 시안부터 확인하세요.")


if __name__ == "__main__":
    main()
