# -*- coding: utf-8 -*-
"""S7 — [공통] deck.mp4 → 모션 마스크 지정기 HTML. 여기부터는 사람이 상자를 그린다.

    output/NN/06/deck.mp4
        → tools/motion/make_picker.py 실행
        → output/NN/06/deck-마스크지정기.html   (브라우저로 자동으로 연다)
        → output/NN/06/_deck-stills/s00.png…    (s8이 상자를 오릴 때 씀)

이 HTML에서 글자/그림/빛 상자를 슬라이드마다 그리고, «zones.json 내려받기»로
`deck-zones.json`을 받아 output/NN/06/ 안에 넣어 두면 s8로 넘어간다 — 이 자리는
자동화하지 않는다(위치 지정은 수작업).
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.common import ROOT, current_workspace, die, paths, picker_html


def _open(p: Path) -> None:
    try:
        if sys.platform == "win32":
            os.startfile(str(p))  # noqa: S606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p)])
    except OSError:
        pass


def main() -> None:
    P = paths(current_workspace())
    print(f"워크스페이스 — {P.ws.name}")
    if not P.deck_mp4.is_file():
        die(f"{P.deck_mp4} 가 없습니다 — s6을 먼저 돌리세요")

    make_picker = ROOT / "tools" / "motion" / "make_picker.py"
    print(f"지정기 만드는 중 — {P.deck_mp4.name}")
    r = subprocess.run([sys.executable, str(make_picker), str(P.deck_mp4)],
                       cwd=str(make_picker.parent))
    if r.returncode != 0:
        die(f"지정기를 만들지 못했습니다 (종료 {r.returncode})")

    html = picker_html(P.deck_mp4)
    if not html.is_file():
        die(f"{html} 가 만들어지지 않았습니다")
    _open(html)
    print(f"열었습니다 — {html.name}")
    print("상자(글자/그림/빛)를 슬라이드마다 그리고 시간을 찍은 뒤,")
    print(f"«zones.json 내려받기»로 받은 파일을 {html.with_name('deck-zones.json')} 로 저장하세요.")
    print("다 됐으면 s8_autotime.py를 돌립니다.")


if __name__ == "__main__":
    main()
