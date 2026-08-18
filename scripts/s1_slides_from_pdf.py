# -*- coding: utf-8 -*-
"""S1 — 노트북LM PDF → 슬라이드 PNG(1920×1080) + 슬라이드별 글자.

    output/NN/00/<슬라이드>.pdf
        → output/NN/01/001.png … NNN.png   (16:9 캔버스, 남는 자리는 배경색 패딩)
        → output/NN/01/text.json           [{no, text, source}]

★ 노트북LM 슬라이드 자료는 **텍스트 레이어가 없다**(샘플 PDF로 5페이지 다 확인—
  순수 래스터 이미지). 그래서 `get_text()`는 혹시 다른 PDF가 섞여 들어올 때 대비한
  빠른 선체크일 뿐이고, 기본 경로는 처음부터 Claude vision으로 화면 글자를 읽는다.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, List

import fitz  # PyMuPDF
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from llm.claude_provider import ClaudeProvider
from scripts.common import W, H, current_workspace, die, new_workspace, paths, save_json
from scripts.ticker import Ticker

TEXT_LAYER_MIN = 20  # 이보다 짧으면 "텍스트 레이어 있음"으로 안 친다

SYSTEM = """너는 슬라이드 이미지에 적힌 글자를 그대로 옮겨 적는 사람이다.
제목과 라벨(소제목·설명) 글자를 전부, 화면에 보이는 순서(위→아래, 왼쪽→오른쪽)로
옮겨 적어라. 지어내지 마라 — 안 보이면 안 적는다. 워터마크(Gemini Notebook 등)는 뺀다."""

SCHEMA = {
    "type": "object",
    "properties": {
        "slides": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "no": {"type": "integer"},
                    "text": {"type": "string"},
                },
                "required": ["no", "text"],
            },
        }
    },
    "required": ["slides"],
}


def _pad_to_canvas(img: Image.Image) -> Image.Image:
    """16:9 캔버스 안에 맞춰 넣고, 남는 자리는 배경색(코너 픽셀)으로 채운다.

    ★ 억지로 늘리지 않는다 — 원형 아이콘 등이 찌그러진다(샘플 PDF 확인: 1376×768,
      16:9와 근접하지만 정확히 같지 않음).
    """
    scale = min(W / img.width, H / img.height)
    nw, nh = round(img.width * scale), round(img.height * scale)
    resized = img.resize((nw, nh), Image.LANCZOS)
    bg = img.getpixel((0, 0))
    canvas = Image.new("RGB", (W, H), bg)
    canvas.paste(resized, ((W - nw) // 2, (H - nh) // 2))
    return canvas


def rasterize(pdf: Path, slides_dir: Path) -> List[Dict[str, Any]]:
    slides_dir.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(str(pdf))
    rows: List[Dict[str, Any]] = []
    for i, page in enumerate(doc, 1):
        zoom = W / page.rect.width
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        canvas = _pad_to_canvas(img)
        out = slides_dir / f"{i:03d}.png"
        canvas.save(out)
        layer = page.get_text().strip()
        rows.append({"no": i, "png": str(out),
                     "text": layer if len(layer) >= TEXT_LAYER_MIN else "",
                     "source": "layer" if len(layer) >= TEXT_LAYER_MIN else "vision"})
        print(f"  {i:03d}.png" + ("" if rows[-1]["text"] else " (텍스트 레이어 없음 — vision 대기)"))
    return rows


def fill_vision(rows: List[Dict[str, Any]]) -> None:
    need = [r for r in rows if r["source"] == "vision"]
    if not need:
        return
    print(f"vision으로 {len(need)}장 글자 읽는 중…")
    parts = []
    for r in need:
        parts.append({"text": f"슬라이드 {r['no']}", "image": Path(r["png"])})
    p = ClaudeProvider(model="", effort="low", allowed_tools=[], max_turns=1, budget_usd=2.0)
    with Ticker("Claude 응답 기다리는 중"):
        out = p.vision(SYSTEM, parts, schema=SCHEMA,
                       intro=f"슬라이드 {len(need)}장의 글자를 읽어라.")
    by_no = {int(s["no"]): s.get("text", "") for s in (out.get("slides") or [])}
    for r in need:
        r["text"] = by_no.get(r["no"], "")
    print(f"  완료 · ${p.last_cost_usd:.2f}")


def _find_pdf(P) -> Path:
    cands = sorted(p for p in P.context.iterdir() if p.is_file() and p.suffix.lower() == ".pdf") \
        if P.context.is_dir() else []
    if not cands:
        die(f"{P.context} 에 PDF가 없습니다 — 웹 UI로 드랍하거나 경로를 인자로 넘기세요")
    if len(cands) > 1:
        print(f"경고: {P.context} 에 PDF가 {len(cands)}개 — {cands[0].name}을 씁니다")
    return cands[0]


def main() -> None:
    ap = argparse.ArgumentParser(description="노트북LM 슬라이드 PDF → 슬라이드 PNG + 글자")
    ap.add_argument("pdf", nargs="?", default=None,
                    help="슬라이드 PDF 경로 (안 주면 웹 UI로 드랍된 것을 찾는다)")
    ap.add_argument("--new", action="store_true",
                    help="새 워크스페이스를 만든다(웹 UI로 드랍했을 땐 이미 만들어져 있다)")
    a = ap.parse_args()

    if a.pdf:
        pdf = Path(a.pdf).expanduser().resolve()
        if not pdf.is_file():
            die(f"PDF가 없습니다: {pdf}")
        P = paths(new_workspace(pdf.name) if a.new else current_workspace())
        print(f"워크스페이스 — {P.ws.name}")
        # 원본을 워크스페이스 안에 보관한다 — 바깥 아무 경로에서 넘겨받았어도 마찬가지
        P.context.mkdir(parents=True, exist_ok=True)
        kept = P.context / pdf.name
        if pdf.resolve() != kept.resolve():
            kept.write_bytes(pdf.read_bytes())
            pdf = kept
    else:
        P = paths(current_workspace())
        print(f"워크스페이스 — {P.ws.name}")
        pdf = _find_pdf(P)

    print(f"1/2 래스터라이즈 — {pdf.name}")
    rows = rasterize(pdf, P.slides)
    print("2/2 슬라이드 글자 채우기")
    fill_vision(rows)

    for r in rows:
        r.pop("png", None)
    save_json(P.slides / "text.json", rows)
    print(f"완료 — {len(rows)}장 · {P.slides / 'text.json'}")


if __name__ == "__main__":
    main()
