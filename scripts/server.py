# -*- coding: utf-8 -*-
"""드래그드랍 업로드 서버 — run.bat이 이걸 띄운다.

PDF를 드랍하면 새 워크스페이스(`output/YYMMDDHHmm-슬러그/`)가 생기고, 그 00/
안에 원본이 저장된다. 오디오를 드랍하면 **지금 가장 최근** 워크스페이스의 00/
(파일 하나) 또는 00/audio/(여러 개, 슬라이드별)에 들어간다 — 그래서 PDF를 먼저
드랍해야 새 작업이 시작된다.

순수 표준 라이브러리만 쓴다(추가 의존성 없음) — `http.server.SimpleHTTPRequestHandler`
를 그대로 밑에 깔아서 `/output/...` 경로는 디렉터리 목록·파일 다운로드가 공짜로
된다. `/`·`/api/...`만 얹어서 처리한다.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from llm.claude_provider import find_cli, status as claude_status
from scripts.common import (OUTPUT_DIR, ROOT, latest_workspace_or_none, load_json,
                            new_workspace, paths, zones_json)

PORT = int(os.environ.get("MOTION_PORT") or 8818)
MAX_UPLOAD = 4 * 1024 * 1024 * 1024  # 4GB — 넉넉하게, 강의 녹음이 길 수 있다
SCRIPTS_DIR = ROOT / "scripts"

# ── 파이프라인 실행 상태 — "시작" 버튼 하나가 s1~s7(지정기 열기)까지 돌린다.
# 백그라운드 스레드 하나만 돌고, 페이지는 이 상태를 1초마다 물어본다(폴링) —
# 화면이 안 바뀌면 사람은 멈춘 걸로 읽는다는 260812 하우스룰과 같은 이유.
RUN_LOCK = threading.Lock()
RUN_STATE: dict = {"running": False, "stage": "", "step": "", "step_index": 0, "step_total": 0,
                   "log": [], "error": None, "done": False, "t0": 0.0}


def _run_log(line: str) -> None:
    with RUN_LOCK:
        RUN_STATE["log"].append(line)
        if len(RUN_STATE["log"]) > 500:
            RUN_STATE["log"] = RUN_STATE["log"][-500:]


def _run_step(label: str, i: int = 0, n: int = 0) -> None:
    with RUN_LOCK:
        RUN_STATE["step"] = label
        RUN_STATE["step_index"] = i
        RUN_STATE["step_total"] = n
    _run_log(f"── {label} ──")


def _run_script(py: str, script: Path, args: tuple = ()) -> None:
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    proc = subprocess.Popen([py, str(script), *args], cwd=str(ROOT), env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace", bufsize=1)
    for line in proc.stdout or []:
        line = line.rstrip()
        if line:
            _run_log(line)
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"{script.name} 실패 (종료 {rc})")


def _run_prepare() -> None:
    """s1 -> (모드 A: s2,s3,s4a / 모드 B: s4b) -> s5 -> s6.

    여기서 멈춘다 — "마스크 지정기 열기"는 사람이 바닥의 버튼을 눌러야 새 창이
    뜬다(자동으로 안 연다: 다른 걸 보고 있는데 갑자기 창이 뜨는 걸 원치 않는다는
    피드백).
    """
    py = sys.executable
    try:
        with RUN_LOCK:
            RUN_STATE.update(running=True, stage="prepare", step="시작", log=[], error=None,
                             done=False, t0=time.time())

        ws = latest_workspace_or_none()
        if ws is None:
            raise RuntimeError("워크스페이스가 없습니다 — PDF를 먼저 놓으세요")
        P = paths(ws)
        mode_b = P.context_audio.is_dir() and any(P.context_audio.iterdir())

        chain = [("s1 · 슬라이드 추출", "s1_slides_from_pdf.py")]
        if mode_b:
            chain.append(("s4b · 오디오 나누기 (이미 슬라이드별로 나뉜 파일)", "s4b_split_audio.py"))
        else:
            chain += [("s2 · 오디오 전체 전사", "s2_transcribe_full.py"),
                     ("s3 · 슬라이드 경계 찾기", "s3_match_slides.py"),
                     ("s4a · 오디오 자르기", "s4a_cut_audio.py")]
        chain += [("s5 · 슬라이드별 전사", "s5_transcribe_slides.py"),
                 ("s6 · 영상 조립", "s6_assemble.py")]

        n = len(chain)
        for i, (label, script) in enumerate(chain, 1):
            _run_step(label, i, n)
            _run_script(py, SCRIPTS_DIR / script)

        with RUN_LOCK:
            RUN_STATE.update(step="영상 조립 완료 — 아래에서 마스크 지정기를 여세요",
                             done=True, running=False)
    except Exception as e:  # noqa: BLE001 — 화면에 그대로 보여줘야 하는 사용자 메시지
        with RUN_LOCK:
            RUN_STATE.update(error=str(e), running=False)
        _run_log(f"[실패] {e}")


def _run_open_picker() -> None:
    """s7만 — 사람이 버튼을 눌렀을 때만 돈다."""
    py = sys.executable
    try:
        with RUN_LOCK:
            RUN_STATE.update(running=True, stage="picker", step="s7 · 마스크 지정기 여는 중",
                             step_index=1, step_total=1, log=[], error=None, done=False,
                             t0=time.time())
        _run_script(py, SCRIPTS_DIR / "s7_open_picker.py")
        with RUN_LOCK:
            RUN_STATE.update(step="마스크 지정기가 새 창에서 열렸습니다 — 상자를 그리세요",
                             done=True, running=False)
    except Exception as e:  # noqa: BLE001
        with RUN_LOCK:
            RUN_STATE.update(error=str(e), running=False)
        _run_log(f"[실패] {e}")


def _run_finish() -> None:
    """s8(라벨 시각 채우기) -> s9(전체 굽기). zones.json이 이미 06/에 있어야 한다."""
    py = sys.executable
    try:
        with RUN_LOCK:
            RUN_STATE.update(running=True, stage="finish", step="시작", log=[], error=None,
                             done=False, t0=time.time())

        chain = [("s8 · 라벨이 실제로 말하는 순간 찾기", "s8_autotime.py", ()),
                 ("s9 · 최종본 굽기", "s9_bake.py", ())]
        n = len(chain)
        for i, (label, script, args) in enumerate(chain, 1):
            _run_step(label, i, n)
            _run_script(py, SCRIPTS_DIR / script, args)

        with RUN_LOCK:
            RUN_STATE.update(step="완성 — deck-motion.mp4", done=True, running=False)
    except Exception as e:  # noqa: BLE001
        with RUN_LOCK:
            RUN_STATE.update(error=str(e), running=False)
        _run_log(f"[실패] {e}")


def _safe_name(name: str) -> str:
    name = Path(urllib.parse.unquote(name or "")).name  # 경로 조각 제거
    return name or "file"


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(ROOT), **kw)

    def log_message(self, fmt, *args):  # 콘솔을 덜 시끄럽게
        pass

    # ── 라우팅 ──
    def do_GET(self):
        if self.path == "/" or self.path.startswith("/?"):
            return self._send_html(INDEX_HTML)
        if self.path == "/api/status":
            return self._send_json(self._status())
        if self.path == "/api/workspaces":
            return self._send_json(self._workspaces())
        if self.path == "/api/claude_status":
            return self._send_json(claude_status())
        if self.path == "/api/run_status":
            with RUN_LOCK:
                return self._send_json(dict(RUN_STATE))
        return super().do_GET()  # /output/... 등은 그대로 정적 서빙

    def do_POST(self):
        if self.path.startswith("/api/upload/"):
            return self._upload(self.path.rsplit("/", 1)[-1])
        if self.path == "/api/claude_login":
            return self._claude_login()
        if self.path.startswith("/api/workspace_delete"):
            return self._delete_workspace()
        if self.path == "/api/workspace_new":
            # ★ 아무것도 안 넣고 "+ 새 작업"을 두 번 누르면 빈 폴더가 계속 쌓인다
            #   (실제로 겪음). 지금 워크스페이스가 완전히 비어 있으면 그걸 그대로
            #   쓰고, 새로 만들지 않는다.
            cur = latest_workspace_or_none()
            cur_ctx = paths(cur).context if cur is not None else None
            if cur is not None and (cur_ctx is None or not cur_ctx.is_dir()
                                    or not any(cur_ctx.glob("**/*"))):
                return self._send_json({"ok": True, "workspace": cur.name, "reused": True})
            ws = new_workspace()
            return self._send_json({"ok": True, "workspace": ws.name, "reused": False})
        if self.path == "/api/run":
            return self._start_run(_run_prepare)
        if self.path == "/api/open_picker":
            return self._start_run(_run_open_picker)
        if self.path == "/api/finish":
            return self._start_run(_run_finish)
        self.send_error(404)

    def _start_run(self, target) -> None:
        with RUN_LOCK:
            if RUN_STATE["running"]:
                return self._send_json({"ok": False, "error": "이미 실행 중입니다"}, 409)
        threading.Thread(target=target, daemon=True).start()
        self._send_json({"ok": True})

    # ── claude 로그인 창 ──
    def _claude_login(self) -> None:
        """OAuth 로그인은 진짜 터미널이 있어야 한다(디바이스 코드·브라우저 뜨는 흐름) —
        그래서 브라우저 안에서 흉내내지 않고 콘솔 창을 하나 새로 띄운다."""
        exe = find_cli()
        if exe is None:
            return self._send_json(
                {"ok": False, "error": "claude CLI를 찾지 못했습니다 — setup.bat을 먼저 돌리세요"}, 400)
        if sys.platform != "win32":
            return self._send_json(
                {"ok": False, "error": "터미널에서 직접 `claude login`을 실행하세요"}, 400)
        subprocess.Popen(["cmd", "/c", "start", "Claude Login", "cmd", "/k",
                          str(exe), "login"])
        self._send_json({"ok": True})

    # ── 업로드 ──
    def _upload(self, kind: str) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_UPLOAD:
            return self._send_json({"ok": False, "error": "파일 크기가 이상합니다"}, 400)
        name = _safe_name(self.headers.get("X-Filename", ""))
        body = self.rfile.read(length)

        try:
            if kind == "pdf":
                # ★ "+ 새 작업" 버튼이 이미 워크스페이스를 만들어 둔다. 여기서 또
                #   new_workspace()를 부르면 그 빈 폴더는 고아가 되고 PDF는 엉뚱한
                #   둘째 폴더로 들어가 s1이 "PDF가 없습니다"로 실패한다(실제로 겪음).
                #   있으면 그걸 쓰고, 정말 하나도 없을 때만(=API를 직접 두드릴 때) 만든다.
                ws = latest_workspace_or_none() or new_workspace(name)
                P = paths(ws)
                P.context.mkdir(parents=True, exist_ok=True)
                (P.context / name).write_bytes(body)
                dst = f"{ws.name}/00/{name}"
            elif kind == "audio_single":
                ws = latest_workspace_or_none()
                if ws is None:
                    return self._send_json(
                        {"ok": False, "error": "먼저 슬라이드 PDF를 놓아 작업을 시작하세요"}, 400)
                P = paths(ws)
                P.context.mkdir(parents=True, exist_ok=True)
                (P.context / name).write_bytes(body)
                dst = f"{P.ws.name}/00/{name}"
            elif kind == "audio_multi":
                idx = int(self.headers.get("X-Index") or 0)
                ws = latest_workspace_or_none()
                if ws is None:
                    return self._send_json(
                        {"ok": False, "error": "먼저 슬라이드 PDF를 놓아 작업을 시작하세요"}, 400)
                P = paths(ws)
                P.context_audio.mkdir(parents=True, exist_ok=True)
                saved = f"{idx:03d}-{name}"
                (P.context_audio / saved).write_bytes(body)
                dst = f"{P.ws.name}/00/audio/{saved}"
            elif kind == "zones":
                ws = latest_workspace_or_none()
                if ws is None:
                    return self._send_json({"ok": False, "error": "작업이 없습니다"}, 400)
                P = paths(ws)
                if not P.deck_mp4.is_file():
                    return self._send_json(
                        {"ok": False, "error": "deck.mp4가 아직 없습니다 — 먼저 \"시작\"을 끝내세요"}, 400)
                try:
                    json.loads(body.decode("utf-8-sig"))
                except (UnicodeDecodeError, json.JSONDecodeError) as e:
                    return self._send_json({"ok": False, "error": f"올바른 zones.json이 아닙니다: {e}"}, 400)
                target = zones_json(P.deck_mp4)
                target.write_bytes(body)
                dst = f"{P.ws.name}/06/{target.name}"
            else:
                return self._send_json({"ok": False, "error": f"모르는 종류: {kind}"}, 400)
        except OSError as e:
            return self._send_json({"ok": False, "error": str(e)}, 500)

        self._send_json({"ok": True, "saved": dst, **self._status()})

    # ── 상태 ──
    def _status(self) -> dict:
        ws = latest_workspace_or_none()
        if ws is None:
            return {"workspace": None, "steps": []}
        P = paths(ws)

        def any_files(d: Path, pattern: str = "*") -> bool:
            return d.is_dir() and any(d.glob(pattern))

        zj = zones_json(P.deck_mp4)
        zones_exist = P.deck_mp4.is_file() and zj.is_file()
        timed = False
        if zones_exist:
            try:
                data = load_json(zj)
                timed = any((b.get("t") or "").strip()
                           for sc in (data.get("scenes") or [])
                           for b in (sc.get("boxes") or []))
            except Exception:  # noqa: BLE001 — 체크리스트일 뿐, 못 읽으면 그냥 미완료로
                timed = False

        steps = [
            {"key": "materials", "label": "재료 (PDF·오디오)", "done": any_files(P.context)},
            {"key": "slides", "label": "슬라이드 추출 · s1", "done": (P.slides / "text.json").is_file()},
            {"key": "audio", "label": "오디오 분리 · s4a/s4b", "done": any_files(P.audio, "*.m4a")},
            {"key": "words", "label": "단어 타임스탬프 · s5", "done": any_files(P.words, "*.json")},
            {"key": "deck", "label": "영상 조립 · s6", "done": P.deck_mp4.is_file()},
            {"key": "zones", "label": "상자 그리기 · s7 (수작업)", "done": zones_exist, "manual": True},
            {"key": "timed", "label": "라벨 시각 채우기 · s8", "done": timed},
            {"key": "motion", "label": "최종본 굽기 · s9",
             "done": P.deck_mp4.with_name("deck-motion.mp4").is_file()},
        ]
        return {"workspace": P.ws.name, "steps": steps}

    def _workspaces(self) -> dict:
        if not OUTPUT_DIR.is_dir():
            return {"workspaces": []}
        rows = []
        for d in sorted((p for p in OUTPUT_DIR.iterdir() if p.is_dir()),
                        key=lambda p: p.name, reverse=True):
            motion = d / "06" / "deck-motion.mp4"
            rows.append({"name": d.name, "motion_ready": motion.is_file()})
        return {"workspaces": rows}

    def _delete_workspace(self) -> None:
        """워크스페이스 폴더를 통째로 지운다 — 되돌릴 수 없다.

        이름은 `output/` 바로 아래 폴더 하나로만 한정한다(경로 조각·상위 이동
        전부 걸러진다) — 엉뚱한 경로를 지우는 사고를 코드로 막는다.
        """
        qs = urllib.parse.urlparse(self.path).query
        name = _safe_name((urllib.parse.parse_qs(qs).get("name") or [""])[0])
        target = (OUTPUT_DIR / name).resolve()
        if not name or target.parent != OUTPUT_DIR.resolve() or not target.is_dir():
            return self._send_json({"ok": False, "error": "그런 작업 폴더가 없습니다"}, 400)
        try:
            shutil.rmtree(target)
        except OSError as e:
            return self._send_json({"ok": False, "error": str(e)}, 500)
        self._send_json({"ok": True})

    # ── 응답 헬퍼 ──
    def _send_json(self, data: dict, code: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, html: str) -> None:
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


INDEX_HTML = r"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>motion-remaster</title>
<style>
:root {
  --paper: #f5f6f7;
  --paper-deep: #eaecef;
  --bone: #ffffff;
  --ink: #1b2028;
  --text: #2b303a;
  --text-2: #656d7a;
  --text-3: #8f97a3;
  --hairline: rgb(27 32 40 / .10);

  --brand-wash: #e7ecf6;
  --brand-soft: #a9bfe0;
  --sky-400: #6f93c9;
  --sky-500: #3f6bab;
  --brand: #35548f;
  --brand-hover: #263f70;
  --brand-deep: #1b2c4d;

  --ok: #257c36;    --ok-bg: #dae4d7;
  --warn: #8c6608;  --warn-bg: #e8e1d0;
  --err: #b01f41;   --err-bg: #edd7d8;

  --rail: #171c28;
  --rail-ink: #eef1f6;
  --rail-ink-2: #a7b0c2;
  --rail-ink-3: #77809445;
  --rail-hover: #212739;
  --rail-active: #262e46;
  --rail-brand: #8fb0dd;
  --rail-hairline: rgb(255 255 255 / .08);

  --font: -apple-system, BlinkMacSystemFont, "Segoe UI", "Malgun Gothic", "맑은 고딕",
          system-ui, sans-serif;
  --r: 14px; --r-lg: 20px; --r-pill: 999px;
  --rail-w: 220px; --info-w: 260px;
  --ease: cubic-bezier(.4, 0, .2, 1);
}
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; }
body {
  font-family: var(--font);
  color: var(--text);
  background: var(--paper);
  -webkit-font-smoothing: antialiased;
}

.shell { display: grid; grid-template-columns: var(--rail-w) 1fr var(--info-w); min-height: 100vh; }
@media (max-width: 900px) { .shell { grid-template-columns: 1fr; } .rail, .info { position: static; } }

/* ── 좌측 레일 ── */
.rail {
  background: var(--rail); color: var(--rail-ink-2); padding: 26px 18px;
  display: flex; flex-direction: column; gap: 18px; min-height: 100vh;
}
.rail-brand { font-size: 18px; font-weight: 800; color: var(--rail-ink); letter-spacing: -.02em; line-height: 1.25; }
.rail-brand span { color: var(--rail-brand); }
.rail-new-btn {
  display: flex; align-items: center; justify-content: center; gap: 6px;
  font-family: inherit; font-size: 13px; font-weight: 700; color: #fff;
  background: var(--brand); border: 0; border-radius: 10px; padding: 11px 12px; cursor: pointer;
}
.rail-new-btn:hover { background: var(--brand-hover); }
.rail-hist { flex: 1; overflow-y: auto; }
.rail h2 {
  font-size: 11px; font-weight: 700; color: var(--rail-ink-3); text-transform: uppercase;
  letter-spacing: .06em; margin: 0 0 10px;
}
.rail-row {
  display: flex; align-items: stretch; gap: 4px; border-radius: 10px; margin-bottom: 4px;
  box-shadow: inset 0 0 0 1px var(--rail-hairline);
}
.rail-link {
  flex: 1; display: block; padding: 10px 10px; text-decoration: none;
  color: var(--rail-ink-2); font-size: 12.5px; min-width: 0;
}
.rail-row:hover { background: var(--rail-hover); }
.rail-row:hover .rail-link { color: var(--rail-ink); }
.rail-link .name { display: block; font-weight: 650; color: var(--rail-ink); margin-bottom: 3px;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rail-badge { font-size: 10px; font-weight: 700; padding: 2px 7px; border-radius: var(--r-pill); }
.rail-badge.ready { background: rgb(37 124 54 / .25); color: #8fdb9f; }
.rail-badge.pending { background: rgb(255 255 255 / .10); color: var(--rail-ink-3); }
.rail-del {
  flex: 0 0 auto; align-self: center; width: 24px; height: 24px; margin-right: 6px;
  border: 0; border-radius: 50%; background: transparent; color: var(--rail-ink-3);
  font-size: 15px; line-height: 1; cursor: pointer;
}
.rail-del:hover { background: rgb(176 31 65 / .25); color: #f2a6b6; }
.rail-empty { color: var(--rail-ink-3); font-size: 12px; }

.rail-claude {
  box-shadow: inset 0 0 0 1px var(--rail-hairline); border-radius: 10px; padding: 12px;
  font-size: 12.5px;
}
.rail-claude .kv { color: var(--rail-ink-2); }
.rail-claude .kv .v { color: var(--rail-ink); }
.rail-claude .tip { color: var(--rail-ink-3); }

/* 실행 사항(투두리스트) — 우측 정보 패널(밝은 카드) 안에 산다 */
.step-row { display: flex; align-items: center; gap: 9px; font-size: 12.5px; padding: 5px 0; }
.step-row .mark {
  width: 16px; height: 16px; border-radius: 50%; flex: 0 0 auto;
  display: flex; align-items: center; justify-content: center;
  font-size: 10px; font-weight: 800; background: var(--paper-deep); color: transparent;
}
.step-row.done .mark { background: var(--ok); color: #fff; }
.step-row.done .mark::after { content: "\2713"; }
.step-row .label { color: var(--text-3); }
.step-row.done .label { color: var(--ink); font-weight: 600; }
.step-row.manual .mark { background: var(--warn-bg); color: var(--warn); }
.step-row.manual .mark::after { content: "\270B"; font-size: 9px; }
.step-row.manual.done .mark { background: var(--ok); color: #fff; }
.step-row.manual.done .mark::after { content: "\2713"; }
.step-row.manual .label::after {
  content: "손으로"; margin-left: 6px; font-size: 9.5px; font-weight: 700; color: var(--warn);
  background: var(--warn-bg); padding: 1px 6px; border-radius: var(--r-pill);
}

/* ── 가운데 ── */
.main { padding: 48px 32px 80px; max-width: 760px; margin: 0 auto; width: 100%; }
h1 { margin: 0 0 6px; font-size: 25px; font-weight: 800; letter-spacing: -.02em; color: var(--ink); }
.sub { color: var(--text-2); font-size: 14px; line-height: 1.6; margin-bottom: 30px; }

.grid { display: grid; grid-template-columns: 1fr 1fr; gap: 18px; margin-bottom: 10px; }
@media (max-width: 620px) { .grid { grid-template-columns: 1fr; } }

.drop {
  position: relative; background: var(--bone); border-radius: var(--r-lg);
  box-shadow: inset 0 0 0 1.5px var(--hairline);
  padding: 30px 22px; text-align: center; cursor: pointer;
  transition: box-shadow .15s var(--ease), background .15s var(--ease);
  min-height: 180px; display: flex; flex-direction: column; align-items: center;
  justify-content: center; gap: 10px;
}
.drop:hover { box-shadow: inset 0 0 0 1.5px var(--sky-400); }
.drop.over { background: var(--brand-wash); box-shadow: inset 0 0 0 2px var(--brand); }
.drop .icon {
  width: 48px; height: 48px; border-radius: 50%; background: var(--brand-wash);
  color: var(--brand); display: flex; align-items: center; justify-content: center;
  font-size: 22px; font-weight: 800;
}
.drop h3 { margin: 4px 0 0; font-size: 15.5px; font-weight: 700; color: var(--ink); }
.drop p { margin: 0; font-size: 12.5px; color: var(--text-3); line-height: 1.6; }
.drop input { display: none; }

.filelist { margin-top: 14px; width: 100%; text-align: left; }
.file-row {
  display: flex; align-items: center; gap: 8px; font-size: 12.5px; color: var(--text-2);
  background: var(--paper-deep); border-radius: 8px; padding: 6px 10px; margin-top: 6px;
}
.file-row .ok { color: var(--ok); font-weight: 800; }
.file-row .name { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.file-row .clock { font-variant-numeric: tabular-nums; color: var(--text-3); }

/* ── 우측 정보 패널 ── */
.info { padding: 26px 20px; display: flex; flex-direction: column; gap: 14px; }
.card {
  background: var(--bone); border-radius: var(--r); box-shadow: inset 0 0 0 1.5px var(--hairline);
  padding: 16px 16px;
}
.card h2 {
  font-size: 11px; font-weight: 700; color: var(--text-3); text-transform: uppercase;
  letter-spacing: .06em; margin: 0 0 10px;
}
.kv { display: flex; align-items: center; justify-content: space-between; gap: 8px; font-size: 12.5px; margin-bottom: 8px; }
.kv:last-child { margin-bottom: 0; }
.kv .k { color: var(--text-2); }
.kv .v { font-weight: 700; color: var(--ink); text-align: right; }
.dot { display: inline-block; width: 7px; height: 7px; border-radius: 50%; margin-right: 6px; background: var(--text-3); }
.dot.on { background: var(--ok); }
.dot.warn { background: var(--warn); }

.mini-btn {
  font-family: inherit; font-size: 11.5px; font-weight: 700; color: #fff; background: var(--brand);
  border: 0; border-radius: var(--r-pill); padding: 6px 12px; cursor: pointer; margin-top: 8px; width: 100%;
}
.mini-btn:hover { background: var(--brand-hover); }
.tip { font-size: 12px; color: var(--text-3); line-height: 1.6; }

/* ── 가운데 대기 상태 ── */
.idle-card { display: flex; align-items: center; justify-content: center; padding: 70px 0; }
.cta-btn {
  font-family: inherit; font-size: 14px; font-weight: 700; color: #fff; background: var(--brand);
  border: 0; border-radius: var(--r-pill); padding: 12px 24px; cursor: pointer;
}
.cta-btn:hover { background: var(--brand-hover); }
.cta-btn:disabled { background: var(--paper-deep); color: var(--text-3); cursor: not-allowed; }
.cta-btn.ghost {
  background: var(--bone); color: var(--brand); box-shadow: inset 0 0 0 1.5px var(--brand);
  margin-left: 10px;
}
.cta-btn.ghost:hover { background: var(--brand-wash); }

/* ── 새 작업 모달 ── */
.modal-overlay {
  position: fixed; inset: 0; background: rgb(20 24 32 / .55); display: flex;
  align-items: center; justify-content: center; z-index: 50; padding: 24px;
}
.modal-overlay[hidden] { display: none; }
.modal {
  background: var(--bone); border-radius: var(--r-lg); padding: 30px; width: 100%;
  max-width: 720px; max-height: 88vh; overflow-y: auto; position: relative;
  box-shadow: 0 24px 64px rgb(18 26 40 / .25);
}
.modal-close {
  position: absolute; top: 16px; right: 16px; width: 30px; height: 30px; border-radius: 50%;
  border: 0; background: var(--paper-deep); color: var(--text-2); font-size: 16px; cursor: pointer;
}
.modal-close:hover { background: var(--brand-wash); color: var(--brand); }
.modal-title { font-size: 17px; font-weight: 800; color: var(--ink); margin: 0 0 18px; }
.modal-title span { color: var(--brand); }
.modal-grid { margin-bottom: 6px; }
.modal-run { border-top: 1px solid var(--hairline); margin-top: 18px; padding-top: 18px; }
.run-progress { margin-top: 14px; }
.run-big {
  display: flex; align-items: baseline; justify-content: center; gap: 10px; margin-bottom: 12px;
}
.run-clock-big {
  font-variant-numeric: tabular-nums; font-size: 42px; font-weight: 800; color: var(--ink);
  letter-spacing: -.02em; line-height: 1;
}
.run-frac { font-size: 14px; font-weight: 700; color: var(--text-3); }
.run-bar { height: 6px; border-radius: var(--r-pill); background: var(--paper-deep); overflow: hidden; margin-bottom: 12px; }
.run-bar-fill { height: 100%; width: 0%; background: var(--brand); transition: width .3s var(--ease); }
.run-step {
  display: flex; justify-content: center; align-items: baseline; font-size: 13px;
  font-weight: 650; color: var(--ink); margin-bottom: 8px; text-align: center;
}
.run-clock { font-variant-numeric: tabular-nums; color: var(--text-3); font-weight: 700; }
.run-log {
  background: var(--ink); color: #cfd6e2; font-size: 11.5px; line-height: 1.6; border-radius: 10px;
  padding: 12px 14px; max-height: 220px; overflow-y: auto; margin: 0; white-space: pre-wrap;
  word-break: break-all; font-family: ui-monospace, Consolas, monospace;
}
.run-error {
  margin-top: 10px; font-size: 12.5px; color: var(--err); background: var(--err-bg);
  border-radius: 8px; padding: 8px 10px;
}
.drop-zones { min-height: 120px; margin-top: 14px; padding: 20px; }
.finish-result {
  margin-top: 14px; font-size: 13px; color: var(--ok); background: var(--ok-bg);
  border-radius: 8px; padding: 10px 12px; font-weight: 650;
}
.finish-result a { color: var(--brand-hover); }
.run-area { margin-top: 10px; }
.run-area .empty { color: var(--text-3); font-size: 13.5px; padding: 30px 0; text-align: center; }
</style>
</head>
<body>
<div class="shell">
  <aside class="rail">
    <div class="rail-brand">motion<br><span>remaster</span></div>
    <button class="rail-new-btn" id="newWorkBtn">+ 새 작업</button>

    <div class="rail-hist">
      <h2>지난 작업</h2>
      <div id="railHistory"><div class="rail-empty">불러오는 중…</div></div>
    </div>
    <div class="rail-claude">
      <div class="kv"><span><span class="dot" id="claudeDot"></span>Claude 로그인</span>
        <span class="v" id="claudeState">확인 중…</span></div>
      <button id="claudeLoginBtn" class="mini-btn" hidden>로그인 창 열기</button>
      <div class="tip" id="claudeTip"></div>
    </div>
  </aside>

  <main class="main">
    <h1>motion-remaster</h1>
    <div class="sub">왼쪽 위 "+ 새 작업"을 누르면 PDF와 오디오를 넣는 창이 뜹니다.<br>
      "시작"을 누르면 이 창은 닫히고, 진행 상황은 여기 이 자리에 계속 남습니다.</div>

    <div class="run-area">
      <button class="cta-btn ghost" id="pickerBtn" hidden>마스크 지정기 열기</button>

      <div class="run-progress" id="runProgress" hidden>
        <div class="run-big">
          <span class="run-clock-big" id="runClockBig">0:00</span>
          <span class="run-frac" id="runFrac"></span>
        </div>
        <div class="run-bar"><div class="run-bar-fill" id="runBarFill"></div></div>
        <div class="run-step"><span id="runStepLabel">…</span></div>
        <pre class="run-log" id="runLog"></pre>
        <div class="run-error" id="runError" hidden></div>
      </div>

      <div class="drop drop-zones" id="dropZones" hidden>
        <div class="icon">JSON</div>
        <h3>zones.json 넣기</h3>
        <p>마스크 지정기에서 상자를 다 그린 뒤 «zones.json 내려받기»로 받은
          파일을 여기로 끌어다 놓으세요</p>
        <input type="file" id="inputZones" accept="application/json,.json">
        <div class="filelist" id="listZones"></div>
      </div>
      <button class="cta-btn" id="finishBtn" hidden disabled>마무리 (s8·s9 굽기)</button>

      <div class="finish-result" id="finishResult" hidden></div>

      <div class="empty" id="runEmpty">아직 시작 전입니다 — 왼쪽 위 "+ 새 작업"으로 시작하세요.</div>
    </div>
  </main>

  <aside class="info">
    <div class="card">
      <h2>현재 작업</h2>
      <div class="kv"><span class="k">워크스페이스</span><span class="v" id="wsName">…</span></div>
      <button class="mini-btn" id="resumeBtn">이어서 열기</button>
    </div>

    <div class="card">
      <h2>실행 사항</h2>
      <div id="stepList"><div class="rail-empty">작업이 없습니다.</div></div>
    </div>

    <div class="card">
      <h2>순서</h2>
      <div class="tip">PDF → 오디오 → "시작"이 s1~s6을 자동으로 돌림 → "마스크 지정기
        열기"로 새 창을 열어 상자를 직접 그리는 수작업 → 이후 s8·s9는 터미널에서.
        자세히는 docs/00-순서.md.</div>
    </div>
  </aside>
</div>

<div class="modal-overlay" id="modalOverlay" hidden>
  <div class="modal">
    <button class="modal-close" id="modalClose">&times;</button>
    <h2 class="modal-title">새 작업 — <span id="modalWs">…</span></h2>

    <div class="grid modal-grid">
      <div class="drop" id="dropPdf">
        <div class="icon">PDF</div>
        <h3>슬라이드 PDF</h3>
        <p>노트북LM "슬라이드 자료" 내보내기</p>
        <input type="file" id="inputPdf" accept="application/pdf">
        <div class="filelist" id="listPdf"></div>
      </div>

      <div class="drop" id="dropAudio">
        <div class="icon">♪</div>
        <h3>내레이션 오디오</h3>
        <p>mp3·wav·m4a 등. 1개 = 이어진 녹음,<br>여러 개 = 슬라이드별(놓은 순서대로)</p>
        <input type="file" id="inputAudio" accept="audio/*" multiple>
        <div class="filelist" id="listAudio"></div>
      </div>
    </div>

    <div class="modal-run">
      <button class="cta-btn" id="startBtn" disabled>시작</button>
    </div>
  </div>
</div>

<script>
const $ = (s) => document.querySelector(s);

function fmtBytes(n) {
  if (n > 1e6) return (n / 1e6).toFixed(1) + "MB";
  if (n > 1e3) return (n / 1e3).toFixed(0) + "KB";
  return n + "B";
}

function fmtClock(sec) {
  sec = Math.max(0, Math.floor(sec));
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  const mm = h ? String(m).padStart(2, "0") : String(m);
  return (h ? h + ":" : "") + mm + ":" + String(s).padStart(2, "0");
}

function renderSteps(el, steps, emptyMsg) {
  if (!steps || !steps.length) {
    el.innerHTML = `<div class="rail-empty">${emptyMsg}</div>`;
    return;
  }
  el.innerHTML = steps.map(st => `
    <div class="step-row ${st.done ? "done" : ""} ${st.manual ? "manual" : ""}">
      <span class="mark"></span><span class="label">${st.label}</span>
    </div>`).join("");
}

async function refreshStatus() {
  const r = await fetch("/api/status");
  const s = await r.json();
  $("#wsName").textContent = s.workspace || "(없음)";
  renderSteps($("#stepList"), s.steps, "작업이 없습니다.");
  return s;
}

async function refreshClaude() {
  const r = await fetch("/api/claude_status");
  const s = await r.json();
  const dot = $("#claudeDot"), state = $("#claudeState"), btn = $("#claudeLoginBtn"), tip = $("#claudeTip");
  if (!s.installed) {
    dot.className = "dot warn"; state.textContent = "CLI 없음";
    tip.textContent = "setup.bat을 먼저 돌려 claude CLI를 설치하세요.";
    btn.hidden = true;
  } else if (s.credentials) {
    dot.className = "dot on"; state.textContent = "로그인됨"; tip.textContent = ""; btn.hidden = true;
  } else {
    dot.className = "dot warn"; state.textContent = "로그인 필요";
    tip.textContent = "API 키가 아니라 구독 OAuth로만 동작합니다.";
    btn.hidden = false;
  }
}

$("#claudeLoginBtn").addEventListener("click", async () => {
  const r = await fetch("/api/claude_login", { method: "POST" });
  const s = await r.json();
  if (!s.ok) { alert(s.error || "로그인 창을 열지 못했습니다"); return; }
  $("#claudeTip").textContent = "새 콘솔 창에서 로그인을 마치세요.";
});

async function refreshHistory() {
  const r = await fetch("/api/workspaces");
  const { workspaces } = await r.json();
  const el = $("#railHistory");
  if (!workspaces.length) { el.innerHTML = '<div class="rail-empty">아직 없습니다.</div>'; return; }
  el.innerHTML = workspaces.map(w => `
    <div class="rail-row">
      <a class="rail-link" href="/output/${encodeURIComponent(w.name)}/06/" target="_blank">
        <span class="name">${w.name}</span>
        <span class="rail-badge ${w.motion_ready ? "ready" : "pending"}">${w.motion_ready ? "완성" : "진행중"}</span>
      </a>
      <button class="rail-del" data-name="${w.name}" title="이 작업 폴더 지우기">&times;</button>
    </div>`).join("");
  el.querySelectorAll(".rail-del").forEach(btn =>
    btn.addEventListener("click", () => deleteWorkspace(btn.dataset.name)));
}

async function deleteWorkspace(name) {
  if (!confirm(`"${name}" 작업 폴더를 완전히 지웁니다.\n되돌릴 수 없습니다 — 계속할까요?`)) return;
  const r = await fetch(`/api/workspace_delete?name=${encodeURIComponent(name)}`, { method: "POST" });
  const res = await r.json();
  if (!res.ok) { alert(res.error || "지우지 못했습니다"); return; }
  await refreshHistory();
  await syncIdleMainArea();
}

// ── 새 작업 모달 — PDF·오디오를 넣고 "시작"만 누르는 자리. 누르면 닫힌다 ──
let pdfReady = false, audioReady = false, zonesReady = false;

function updateStartBtn() {
  $("#startBtn").disabled = !(pdfReady && audioReady);
}

function updateFinishBtn() {
  $("#finishBtn").disabled = !zonesReady;
}

function openModal() {
  $("#modalOverlay").hidden = false;
  $("#modalWs").textContent = $("#wsName").textContent;
}

function closeModal() {
  $("#modalOverlay").hidden = true;
}

async function startNewWork() {
  const r = await fetch("/api/workspace_new", { method: "POST" });
  const res = await r.json();
  if (!res.ok) { alert("새 작업을 만들지 못했습니다"); return; }
  $("#listPdf").innerHTML = ""; $("#listAudio").innerHTML = "";
  pdfReady = false; audioReady = false; updateStartBtn();
  $("#startBtn").hidden = false;
  await refreshStatus();
  await refreshHistory();
  await syncIdleMainArea();
  openModal();
}

async function resumeCurrentWork() {
  const s = await refreshStatus();
  if (!s.workspace) { alert("아직 작업이 없습니다 — \"+ 새 작업\"으로 시작하세요"); return; }
  const done = (k) => (s.steps.find((x) => x.key === k) || {}).done;
  const materialsDone = done("materials");
  pdfReady = materialsDone; audioReady = materialsDone; updateStartBtn();
  const already = '<div class="file-row"><span class="ok">✓</span><span class="name">이미 올라간 재료</span></div>';
  $("#listPdf").innerHTML = materialsDone ? already : "";
  $("#listAudio").innerHTML = materialsDone ? already : "";
  $("#startBtn").hidden = done("deck");  // 이미 조립까지 됐으면 다시 누를 필요 없음
  openModal();
}

function showFinishResult(wsName) {
  $("#finishResult").hidden = false;
  $("#finishResult").innerHTML =
    `완성됐습니다 — <a href="/output/${encodeURIComponent(wsName)}/06/" target="_blank">deck-motion.mp4 폴더 열기</a>`;
}

$("#newWorkBtn").addEventListener("click", startNewWork);
$("#resumeBtn").addEventListener("click", resumeCurrentWork);
$("#modalClose").addEventListener("click", closeModal);
$("#modalOverlay").addEventListener("click", (e) => { if (e.target.id === "modalOverlay") closeModal(); });

// ── 메인 화면의 진행 영역 — 모달과 상관없이 항상 지금 워크스페이스 상태를 보여준다 ──
let runPollTimer = null;

function renderRun(s) {
  $("#runStepLabel").textContent = s.step || "";
  $("#runClockBig").textContent = fmtClock(s.t0 ? (Date.now() / 1000 - s.t0) : 0);
  const n = s.step_total || 0, i = s.step_index || 0;
  $("#runFrac").textContent = n ? `${i} / ${n} 단계` : "";
  $("#runBarFill").style.width = (n ? Math.round(i / n * 100) : 0) + "%";
  $("#runLog").textContent = (s.log || []).join("\n");
  $("#runLog").scrollTop = $("#runLog").scrollHeight;
  const errEl = $("#runError");
  if (s.error) { errEl.hidden = false; errEl.textContent = s.error; }
  else { errEl.hidden = true; }
}

function hideRunAreaButtons() {
  $("#pickerBtn").hidden = true;
  $("#dropZones").hidden = true;
  $("#finishBtn").hidden = true;
  $("#finishResult").hidden = true;
  $("#runProgress").hidden = true;
  $("#runEmpty").hidden = true;
}

// 아무것도 안 돌고 있을 때 — 지금 어디까지 됐는지 보고 다음 버튼을 띄운다
async function syncIdleMainArea() {
  if (runPollTimer) return;  // 뭔가 도는 중이면 그 화면을 건드리지 않는다
  const s = await refreshStatus();
  hideRunAreaButtons();
  const done = (k) => (s.steps || []).find((x) => x.key === k)?.done;
  if (!s.workspace) {
    $("#runEmpty").hidden = false;
    $("#runEmpty").textContent = "아직 시작 전입니다 — 왼쪽 위 \"+ 새 작업\"으로 시작하세요.";
  } else if (done("motion")) {
    showFinishResult(s.workspace);
  } else if (done("deck")) {
    $("#pickerBtn").hidden = false;
    $("#dropZones").hidden = false;
    $("#finishBtn").hidden = false;
    zonesReady = !!done("zones");
    if (zonesReady) {
      $("#listZones").innerHTML = '<div class="file-row"><span class="ok">✓</span><span class="name">이미 올라간 zones.json</span></div>';
    }
    updateFinishBtn();
  } else {
    $("#runEmpty").hidden = false;
    $("#runEmpty").textContent = done("materials")
      ? "재료가 준비됐습니다 — \"이어서 열기\"에서 \"시작\"을 누르세요."
      : "아직 시작 전입니다 — 왼쪽 위 \"+ 새 작업\"으로 시작하세요.";
  }
}

async function pollRunOnce() {
  const r = await fetch("/api/run_status");
  const s = await r.json();
  renderRun(s);
  if (!s.running) {
    clearInterval(runPollTimer); runPollTimer = null;
    await refreshHistory();
    await syncIdleMainArea();
  }
}

function resumeRunPoll() {
  if (runPollTimer) return;
  hideRunAreaButtons();
  $("#runProgress").hidden = false;
  pollRunOnce();
  runPollTimer = setInterval(pollRunOnce, 1000);
}

$("#startBtn").addEventListener("click", async () => {
  const r = await fetch("/api/run", { method: "POST" });
  const res = await r.json();
  if (!res.ok) { alert(res.error || "시작하지 못했습니다"); return; }
  closeModal();
  resumeRunPoll();
});

$("#pickerBtn").addEventListener("click", async () => {
  const r = await fetch("/api/open_picker", { method: "POST" });
  const res = await r.json();
  if (!res.ok) { alert(res.error || "열지 못했습니다"); return; }
  resumeRunPoll();
});

$("#finishBtn").addEventListener("click", async () => {
  const r = await fetch("/api/finish", { method: "POST" });
  const res = await r.json();
  if (!res.ok) { alert(res.error || "시작하지 못했습니다"); return; }
  resumeRunPoll();
});

function wireDrop(zoneId, inputId, onFiles) {
  const zone = document.getElementById(zoneId);
  const input = document.getElementById(inputId);
  zone.addEventListener("click", () => input.click());
  input.addEventListener("change", () => onFiles([...input.files]));
  ["dragenter", "dragover"].forEach(ev =>
    zone.addEventListener(ev, (e) => { e.preventDefault(); zone.classList.add("over"); }));
  ["dragleave", "drop"].forEach(ev =>
    zone.addEventListener(ev, (e) => { e.preventDefault(); zone.classList.remove("over"); }));
  zone.addEventListener("drop", (e) => onFiles([...(e.dataTransfer?.files || [])]));
}

async function upload(kind, file, index, listEl) {
  const row = document.createElement("div");
  row.className = "file-row";
  const t0 = Date.now();
  row.innerHTML = `<span class="name">${file.name}</span><span class="clock">0초</span>`;
  listEl.appendChild(row);
  const clockEl = row.querySelector(".clock");
  const timer = setInterval(() => {
    clockEl.textContent = Math.floor((Date.now() - t0) / 1000) + "초";
  }, 1000);

  const headers = { "X-Filename": encodeURIComponent(file.name) };
  if (index !== undefined) headers["X-Index"] = String(index);
  const r = await fetch(`/api/upload/${kind}`, { method: "POST", headers, body: file });
  const res = await r.json();
  clearInterval(timer);
  if (res.ok) {
    row.innerHTML = `<span class="ok">✓</span><span class="name">${file.name}</span>`;
  } else {
    row.innerHTML = `<span class="name">${file.name} — 실패: ${res.error || ""}</span>`;
  }
  await refreshStatus();
  await refreshHistory();
  return res.ok;
}

wireDrop("dropPdf", "inputPdf", async (files) => {
  if (!files.length) return;
  if (await upload("pdf", files[0], undefined, $("#listPdf"))) {
    pdfReady = true; updateStartBtn();
    $("#modalWs").textContent = $("#wsName").textContent;
  }
});

wireDrop("dropAudio", "inputAudio", async (files) => {
  if (!files.length) return;
  const kind = files.length === 1 ? "audio_single" : "audio_multi";
  let ok = true;
  for (let i = 0; i < files.length; i++) {
    ok = (await upload(kind, files[i], i, $("#listAudio"))) && ok;
  }
  if (ok) { audioReady = true; updateStartBtn(); }
});

wireDrop("dropZones", "inputZones", async (files) => {
  if (!files.length) return;
  if (await upload("zones", files[0], undefined, $("#listZones"))) {
    zonesReady = true; updateFinishBtn();
  }
});

// ── 초기 로드 — 뭔가 돌고 있으면 그 진행을 이어서 보여주고, 아니면 지금 상태를 본다 ──
(async () => {
  const rs = await (await fetch("/api/run_status")).json();
  if (rs.running) { resumeRunPoll(); } else { await syncIdleMainArea(); }
})();
refreshHistory();
refreshClaude();
</script>
</body>
</html>
"""


def main() -> None:
    httpd = HTTPServer(("0.0.0.0", PORT), Handler)
    print(f"motion-remaster  > http://localhost:{PORT}")
    print("Press Ctrl+C to stop.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
