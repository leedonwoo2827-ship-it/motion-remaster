# -*- coding: utf-8 -*-
"""공통 경로 · 자잘한 헬퍼.

작업마다 폴더 하나(워크스페이스)가 새로 생긴다 — `output/2608181930-슬라이드이름/`
처럼 **만든 시각 + 짧은 이름**이다(이 저장소 자체의 폴더명 관례와 같다). 그 안은
단계 순서대로 `00`, `01`, `02` … 로만 부른다 — 설명은 이 파일(코드)이 갖고 있으면
되지 폴더 이름까지 길게 늘어놓을 필요는 없다. 드래그드랍으로 새 PDF를 넣으면
그 순간 워크스페이스가 하나 새로 생기고, 그 안에서 한 덱의 전 과정이 끝난다.
**바깥에는 아무것도 안 만든다** — 이 프로젝트 폴더 하나로 자기완결적이다.

    output/YYMMDDHHmm-슬러그/
      00/     드래그드랍으로 들어온 원본 — PDF · 내레이션(모드 A) 또는 audio/ 폴더(모드 B)
      01/     s1 산출 — 슬라이드 PNG + text.json                         [공통]
      02/     s2 산출 — 원본 오디오 1개 전체의 단어 타임스탬프            [모드 A]
      03/     s3 산출 — 슬라이드별 원본 오디오 구간                       [모드 A]
      04/     s4a/s4b 산출 — 슬라이드별 오디오(.m4a로 통일)               [공통]
      05/     s5 산출 — 슬라이드별 오디오의 단어 타임스탬프               [공통]
      06/     s6 산출(deck.mp4) · s7 산출(마스크지정기.html·stills) ·
              사람이 넣는 deck-zones.json · s9 산출(deck-motion.mp4)

s1~s9는 전부 **이름이 가장 늦은(=시각이 가장 최근인) 워크스페이스**를 대상으로
돈다 — 굳이 어느 폴더인지 매번 지정할 필요가 없다. 시각이 앞자리라 폴더명을
문자열로 정렬해도 시간 순서와 같다. 새 덱을 시작할 때만(=새 PDF를 드랍할 때만)
워크스페이스가 하나 새로 생긴다.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

# ★ 윈도 한글 로캘 콘솔의 기본 stdout 인코딩은 cp949라, 이 파일들이 곳곳에 쓰는
#   em dash(—) 같은 문자를 못 만나면 UnicodeEncodeError로 죽는다(2026-08-18 실측
#   — server.py를 거치지 않고 터미널에서 스크립트를 직접 돌렸을 때 재현됨).
#   모든 스크립트가 이 파일을 제일 먼저 import하니 여기서 한 번만 고치면 된다.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001 — 표시용 보정이다. 안 되면 그냥 넘어간다
        pass

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT / "output"

# ffmpeg가 소스로 읽을 수 있는 오디오 확장자 — 포맷은 여기서만 갈라 보고,
# 그 뒤로는 전부 .m4a(aac)로 재인코딩해 통일한다(다운스트림이 확장자를 몰라도 되게).
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".webm", ".mp4"}

DECK_NAME = "deck"
W, H = 1920, 1080


def slugify(name: str, maxlen: int = 16) -> str:
    """파일명 → 폴더 이름에 쓸 짧은 조각. 한글·영문·숫자만 남긴다."""
    stem = Path(name).stem
    cleaned = re.sub(r"[^0-9A-Za-z가-힣]+", "", stem)
    return (cleaned or "slide")[:maxlen]


def _workspace_dirs() -> list[Path]:
    if not OUTPUT_DIR.is_dir():
        return []
    return sorted((p for p in OUTPUT_DIR.iterdir() if p.is_dir()), key=lambda p: p.name)


def latest_workspace_or_none() -> Path | None:
    """이름이 가장 늦은 워크스페이스. 하나도 없으면 **만들지 않고** None.

    웹 서버가 상태만 조회할 때 쓴다 — 페이지를 열어 보기만 해도 빈 폴더가
    생기면 안 되므로, 여기서는 부작용(폴더 생성)을 내지 않는다.
    """
    dirs = _workspace_dirs()
    return dirs[-1] if dirs else None


def current_workspace() -> Path:
    """이름이 가장 늦은(=가장 최근) 워크스페이스. 하나도 없으면 새로 만든다.

    CLI로 스크립트를 바로 돌릴 때(웹 UI 없이) 편하라고 있는 자동 생성이다.
    """
    return latest_workspace_or_none() or new_workspace()


def new_workspace(slug_source: str = "") -> Path:
    """`YYMMDDHHmm-슬러그` 폴더를 새로 만든다 — 새 PDF를 드랍할 때만 부른다."""
    ts = datetime.now().strftime("%y%m%d%H%M")
    name = f"{ts}-{slugify(slug_source) if slug_source else 'slide'}"
    p = OUTPUT_DIR / name
    p.mkdir(parents=True, exist_ok=True)
    return p


def paths(ws: Path) -> SimpleNamespace:
    """그 워크스페이스 안의 모든 자리 이름 — 폴더 자체는 00~06 숫자로만 부른다.

    ★ 산출물은 지우지 않는다. `_seg/`(조각 mp4)·`_order_crops/`(상자 오려낸 것) 같은
      중간산물도 다시 볼 수 있게 그대로 남겨 둔다 — 다음 실행이 지나가며 치우지
      않는다.
    """
    dist = ws / "06"
    return SimpleNamespace(
        ws=ws,
        context=ws / "00",
        context_audio=ws / "00" / "audio",
        slides=ws / "01",
        full=ws / "02",
        bounds=ws / "03",
        audio=ws / "04",
        words=ws / "05",
        dist=dist,
        seg=dist / "_seg",
        deck_mp4=dist / f"{DECK_NAME}.mp4",
    )


def slide_texts(P: SimpleNamespace) -> list[dict[str, Any]]:
    """01/text.json — 슬라이드 개수·순서의 기준(공통으로 쓴다)."""
    p = P.slides / "text.json"
    if not p.is_file():
        die(f"{p} 가 없습니다 — s1을 먼저 돌리세요")
    return load_json(p)


def stills_dir(mp4: Path) -> Path:
    return mp4.with_name(f"_{mp4.stem}-stills")


def picker_html(mp4: Path) -> Path:
    return mp4.with_name(mp4.stem + "-마스크지정기.html")


def zones_json(mp4: Path) -> Path:
    return mp4.with_name(mp4.stem + "-zones.json")


def load_json(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8-sig"))


def save_json(p: Path, data: Any) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def mmss(t: float) -> str:
    t = max(0.0, float(t))
    return f"{int(t // 60)}:{t % 60:04.1f}"


def die(msg: str) -> None:
    raise SystemExit(f"오류: {msg}")
