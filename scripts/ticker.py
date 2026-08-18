# -*- coding: utf-8 -*-
"""오래 걸리는 호출 동안 초를 세어 보여준다 — 화면이 안 바뀌면 사람은 멈춘 걸로
읽고 다시 누른다(260812 docs/07-화면-규칙.md "규칙 2 — 누르면 시계가 돈다"와
같은 이유). Claude 호출·ffmpeg 굽기처럼 몇십 초~몇 분 가는 자리에 두른다.

    with Ticker("Claude 응답 기다리는 중"):
        raw = p.vision(...)
"""
from __future__ import annotations

import sys
import threading
import time


class Ticker:
    def __init__(self, label: str) -> None:
        self.label = label
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._t0 = 0.0

    def __enter__(self) -> "Ticker":
        self._t0 = time.time()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def _run(self) -> None:
        while not self._stop.is_set():
            elapsed = time.time() - self._t0
            sys.stdout.write(f"\r  {self.label} — {elapsed:0.0f}초 경과…   ")
            sys.stdout.flush()
            self._stop.wait(1.0)

    def __exit__(self, *exc) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        sys.stdout.write("\r" + " " * (len(self.label) + 30) + "\r")
        sys.stdout.flush()
