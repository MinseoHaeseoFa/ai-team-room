#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""코랩스페이스 ↔ 비서실 토큰 사용량 양방향 동기화(token-sync.py) — 가짜 서버 실측 (2026-12-18)

    python3 tests/token-sync-test.py

scheduled-actions/🏢-ai-팀-회의실-모니터링/token-sync.py 를 두 개의 로컬 가짜 서버
(코랩스페이스 /api/token-usage · 비서실 /api/dashboard·/api/status-sync)에 붙여 실행합니다.
실제 라이브 서버에는 아무것도 쓰지 않습니다.

확인하는 것
  1. 처음엔 비서실에만 값이 있음(kim 15 · kkobung 15 · ttoksoon 없음) → 코랩스페이스로 2건 끌어옴, 비서실로 푸시 0
  2. 같은 값으로 다시 돌리면 POST 0건 (핑퐁 없음)
  3. 코랩스페이스 쪽을 더 최신 시각으로 바꾸면 → 비서실로 푸시(status-sync), 다시 돌리면 0건
  4. 비서실 쪽을 더 최신 시각으로 바꾸면 → 코랩스페이스로 푸시(token-usage), 다시 돌리면 0건
  5. 초기화(null) 도 최신 쪽이면 반대쪽에 null 을 전달해 지움
  6. 값이 같으면 반대쪽 시각이 더 새로워도 POST 0건
  7. 09:00~23:00 KST 창 밖이면 아무 요청도 하지 않음
"""
import datetime
import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WS = os.path.abspath(os.path.join(ROOT, "..", ".."))
SYNC_SCRIPT = os.path.join(WS, "scheduled-actions", "🏢-ai-팀-회의실-모니터링", "token-sync.py")

KORLAB_KEY = "test_colab_key"
SECRETARY_KEY = "test_secretary_key"

fails = []
oks = []


def check(cond, msg, detail=""):
    if cond:
        oks.append(msg)
    else:
        fails.append(msg + ((" — " + str(detail)) if detail != "" else ""))


class Clock:
    def __init__(self):
        self.t = datetime.datetime(2026, 12, 18, 6, 0, 0, tzinfo=datetime.timezone.utc)

    def tick(self):
        self.t += datetime.timedelta(seconds=1)
        return self.t.strftime("%Y-%m-%dT%H:%M:%S.000Z")


clock = Clock()
colab_posts = []
sec_posts = []
http_hits = {"colab": 0, "sec": 0}

COLAB = {
    "kim": {"id": "kim", "name": "김실장", "emoji": "🌸", "team": "secretary", "usage_pct": None, "status": "normal", "reset_at": None, "note": "", "updated_at": None},
    "kkobung": {"id": "kkobung", "name": "꼬붕이", "emoji": "🐣", "team": "secretary", "usage_pct": None, "status": "normal", "reset_at": None, "note": "", "updated_at": None},
    "ttoksoon": {"id": "ttoksoon", "name": "똑순이", "emoji": "🐱", "team": "secretary", "usage_pct": None, "status": "normal", "reset_at": None, "note": "", "updated_at": None},
}
ALIASES = {"제민이": "jaemin", "김실장": "kim", "김팀장": "kim", "꼬붕이": "kkobung", "똑순이": "ttoksoon"}
SEC = {
    "kim": {"id": "kim", "name": "김실장", "quota_pct": 15, "quota_note": "사용량 15% · 11:04 기준", "quota_updated_at": "2026-12-18T02:04:26Z"},
    "kkobung": {"id": "kkobung", "name": "꼬붕이", "quota_pct": 15, "quota_note": "사용량 15% · 11:05 기준", "quota_updated_at": "2026-12-18T02:05:18Z"},
    "ttoksoon": {"id": "ttoksoon", "name": "똑순이", "quota_pct": None, "quota_note": "", "quota_updated_at": None},
}


def level_of(p):
    if p is None:
        return "none"
    if p >= 95:
        return "danger"
    if p >= 80:
        return "warn"
    return "normal"


class ColabHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, obj, status=200):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _auth(self):
        return self.headers.get("Authorization") == "Bearer " + KORLAB_KEY

    def do_GET(self):
        http_hits["colab"] += 1
        if not self._auth():
            return self._send({"ok": False, "code": "unauthorized"}, 401)
        rows = []
        for mid in ("kim", "kkobung", "ttoksoon"):
            m = dict(COLAB[mid])
            m["level"] = level_of(m["usage_pct"])
            m["stale"] = False
            rows.append(m)
        return self._send({
            "ok": True,
            "server_time": "2026-12-18T06:00:00.000Z",
            "thresholds": {"warn": 80, "danger": 95},
            "groups": [
                {"id": "secretary", "title": "비서실", "members": rows, "editable": True,
                 "reset_rule": {"kind": "daily", "time": "04:00", "timezone": "Asia/Seoul"}},
                {"id": "poly", "title": "폴리코드팀", "members": [], "editable": False},
            ],
        })

    def do_POST(self):
        http_hits["colab"] += 1
        if not self._auth():
            return self._send({"ok": False, "code": "unauthorized"}, 401)
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        colab_posts.append(body)
        raw = str(body.get("member") or body.get("user") or "")
        mid = ALIASES.get(raw, raw)
        if mid not in COLAB:
            return self._send({"ok": False, "code": "bad_member"}, 400)
        m = COLAB[mid]
        m["usage_pct"] = None if body.get("usage_pct") is None else int(round(float(body["usage_pct"])))
        m["note"] = body.get("note") or ""
        m["updated_at"] = clock.tick()
        out = dict(m)
        out["level"] = level_of(m["usage_pct"])
        out["stale"] = False
        return self._send({"ok": True, "member": out, "pushed_to_secretary": None})


class SecHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, obj, status=200):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _auth(self):
        return self.headers.get("Authorization") == "Bearer " + SECRETARY_KEY

    def do_GET(self):
        http_hits["sec"] += 1
        if not self._auth():
            return self._send({"ok": False, "code": "unauthorized"}, 401)
        if not self.path.startswith("/api/dashboard"):
            return self._send({"ok": False}, 404)
        return self._send({"ok": True, "server_time": "2026-12-18T06:00:00.000Z",
                           "team": [dict(SEC[k]) for k in ("kim", "kkobung", "ttoksoon")]})

    def do_POST(self):
        http_hits["sec"] += 1
        if not self._auth():
            return self._send({"ok": False, "code": "unauthorized"}, 401)
        if not self.path.startswith("/api/status-sync"):
            return self._send({"ok": False}, 404)
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        sec_posts.append(body)
        updated = []
        for it in body.get("staff") or []:
            mid = it.get("id")
            if mid not in SEC:
                continue
            if it.get("quota_pct") is None:
                SEC[mid]["quota_pct"] = None
                SEC[mid]["quota_note"] = ""
                SEC[mid]["quota_updated_at"] = None
            else:
                SEC[mid]["quota_pct"] = int(it["quota_pct"])
                SEC[mid]["quota_note"] = "사용량 %d%% · 15:00 기준" % int(it["quota_pct"])
                SEC[mid]["quota_updated_at"] = clock.tick()
            updated.append("staff:" + mid)
        return self._send({"ok": True, "updated": updated})


def start(handler):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv


def run_sync(env_extra=None):
    env = dict(os.environ)
    env.update({
        "KORLAB_BASE": "http://127.0.0.1:%d" % colab_srv.server_address[1],
        "SECRETARY_BASE": "http://127.0.0.1:%d" % sec_srv.server_address[1],
        "KORLAB_KEY": KORLAB_KEY,
        "SECRETARY_KEY": SECRETARY_KEY,
        "TOKEN_SYNC_STATE": state_path,
        "TOKEN_SYNC_IGNORE_HOURS": "1",
        "TOKEN_SYNC_TIMEOUT": "5",
    })
    if env_extra:
        env.update(env_extra)
    return subprocess.run([sys.executable, SYNC_SCRIPT], env=env, capture_output=True, text=True, timeout=30)


tmpdir = tempfile.mkdtemp(prefix="token-sync-test-")
state_path = os.path.join(tmpdir, "token_sync.json")
colab_srv = start(ColabHandler)
sec_srv = start(SecHandler)

try:
    # 1. 비서실 → 코랩스페이스 (kim·kkobung 15%)
    p = run_sync()
    check(p.returncode == 0, "1회차 종료 0", (p.returncode, p.stderr))
    check(colab_posts == [{"member": "kim", "usage_pct": 15}, {"member": "kkobung", "usage_pct": 15}],
          "1회차: 비서실에만 있는 kim·kkobung 15% → 코랩스페이스로 2건 푸시", colab_posts)
    check(sec_posts == [], "1회차: 비서실로 푸시 0건", sec_posts)
    check(COLAB["kim"]["usage_pct"] == 15 and COLAB["kkobung"]["usage_pct"] == 15 and COLAB["ttoksoon"]["usage_pct"] is None,
          "1회차 뒤 코랩스페이스 kim 15 · kkobung 15 · ttoksoon null")

    # 2. 같은 값으로 재실행 → 핑퐁 없음
    colab_posts.clear()
    sec_posts.clear()
    p = run_sync()
    check(p.returncode == 0, "2회차 종료 0", p.stderr)
    check(colab_posts == [] and sec_posts == [], "2회차: 같은 값 → POST 0건 (핑퐁 방지)", (colab_posts, sec_posts))

    # 3. 코랩스페이스가 더 최신 → 비서실로
    COLAB["kim"]["usage_pct"] = 40
    COLAB["kim"]["updated_at"] = clock.tick()
    colab_posts.clear()
    sec_posts.clear()
    p = run_sync()
    check(p.returncode == 0, "3회차 종료 0", p.stderr)
    check(sec_posts == [{"staff": [{"id": "kim", "quota_pct": 40}]}], "3회차: 코랩스페이스 김실장 40% → 비서실 status-sync", sec_posts)
    check(SEC["kim"]["quota_pct"] == 40 and bool(SEC["kim"]["quota_updated_at"]), "3회차 뒤 비서실 kim 40% · quota_updated_at 갱신")
    check(colab_posts == [], "3회차: 코랩스페이스로 푸시 0건", colab_posts)

    colab_posts.clear()
    sec_posts.clear()
    p = run_sync()
    check(p.returncode == 0 and colab_posts == [] and sec_posts == [], "3회차 뒤 재실행: POST 0건 (핑퐁 방지)", (colab_posts, sec_posts))

    # 4. 비서실이 더 최신 → 코랩스페이스로
    SEC["kkobung"]["quota_pct"] = 70
    SEC["kkobung"]["quota_note"] = "사용량 70% · 15:10 기준"
    SEC["kkobung"]["quota_updated_at"] = clock.tick()
    colab_posts.clear()
    sec_posts.clear()
    p = run_sync()
    check(p.returncode == 0, "4회차 종료 0", p.stderr)
    check(len(colab_posts) == 1 and colab_posts[0].get("member") == "kkobung" and colab_posts[0].get("usage_pct") == 70,
          "4회차: 비서실 꼬붕이 70% → 코랩스페이스로", colab_posts)
    check(sec_posts == [], "4회차: 비서실로 푸시 0건", sec_posts)
    check(COLAB["kkobung"]["usage_pct"] == 70, "4회차 뒤 코랩스페이스 kkobung 70%")

    colab_posts.clear()
    sec_posts.clear()
    p = run_sync()
    check(p.returncode == 0 and colab_posts == [] and sec_posts == [], "4회차 뒤 재실행: POST 0건", (colab_posts, sec_posts))

    # 5. 초기화(null) — 코랩스페이스가 최신
    COLAB["kkobung"]["usage_pct"] = None
    COLAB["kkobung"]["updated_at"] = clock.tick()
    colab_posts.clear()
    sec_posts.clear()
    p = run_sync()
    check(sec_posts == [{"staff": [{"id": "kkobung", "quota_pct": None}]}], "5회차: 코랩스페이스 초기화(null) → 비서실도 지움", sec_posts)
    check(SEC["kkobung"]["quota_pct"] is None and SEC["kkobung"]["quota_updated_at"] is None, "5회차 뒤 비서실 kkobung null")

    # 6. 값이 같으면 시각이 달라도 POST 없음
    SEC["ttoksoon"]["quota_pct"] = 15
    SEC["ttoksoon"]["quota_updated_at"] = "2026-12-18T05:00:00Z"
    COLAB["ttoksoon"]["usage_pct"] = 15
    COLAB["ttoksoon"]["updated_at"] = "2026-12-18T04:00:00Z"
    colab_posts.clear()
    sec_posts.clear()
    p = run_sync()
    check(p.returncode == 0 and colab_posts == [] and sec_posts == [], "6회차: 값이 같으면 시각이 달라도 POST 0건", (colab_posts, sec_posts))

    # 7. 시간 창 밖이면 요청 자체를 하지 않음
    hits_before = dict(http_hits)
    p = run_sync({"TOKEN_SYNC_IGNORE_HOURS": "", "TOKEN_SYNC_NOW_HOUR": "3"})
    check(p.returncode == 0 and http_hits == hits_before, "7회차: 03시 KST → 요청 0건(시간 창 밖)", http_hits)
    p = run_sync({"TOKEN_SYNC_IGNORE_HOURS": "", "TOKEN_SYNC_NOW_HOUR": "14"})
    check(p.returncode == 0 and http_hits != hits_before, "7회차: 14시 KST → 정상 조회", http_hits)

    # 상태 기록
    st = json.loads(Path(state_path).read_text(encoding="utf-8"))
    check("last_run_at" in st and isinstance(st.get("actions"), list) and st.get("errors") == [], "state/token_sync.json 기록", st.get("last_run_at"))

    # 정적: check.sh 가 token-sync.py 를 부르는지
    chk = Path(os.path.join(WS, "scheduled-actions", "🏢-ai-팀-회의실-모니터링", "check.sh")).read_text(encoding="utf-8")
    check("token-sync.py" in chk, "check.sh 에 token-sync.py 호출 포함")
finally:
    colab_srv.shutdown()
    sec_srv.shutdown()

print("── 토큰 사용량 양방향 동기화(token-sync.py) — 가짜 서버 검사 ──")
for o in oks:
    print("  OK   " + o)
for f in fails:
    print("  FAIL " + f)
print("\n통과 %d · 실패 %d" % (len(oks), len(fails)))
sys.exit(1 if fails else 0)
