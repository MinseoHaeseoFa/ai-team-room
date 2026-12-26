#!/usr/bin/env python3
"""코랩스페이스 오피스 상태 전방(모든 방)·업무지시(/api/tasks) 연동 — 로컬 목 API 실측

    python3 tests/office-status-test.py

work/ai-team-room 정적 파일을 로컬 HTTP 서버로 서빙하고,
/api/* 는 목 응답으로 채워 실제 브라우저(Playwright)에서 상태 계산을 확인합니다.
(실제 회의실 DB·라이브 사이트에는 아무것도 쓰지 않습니다.)

확인하는 것
  A. 업무지시(in_progress) 있음
     · 김실장  #general 10분 전 글 → 작업 중
     · 꼬붕이  #general 2시간 전(id 9000) + #secretariat 10분 전(id 5)
               → created_at 기준 최신(#secretariat)을 골라 작업 중, 방 이름 '비서실 회의실'
     · 똑순이  fixedStatus 없음(2026-12-26 복귀) · #general 15분 전 글 → 작업 중
     · 곰곰이  #poly 40분 전 글 + 담당 in_progress('곰곰이 팀장') → 작업 중, 방 '폴리코드팀 회의실'
     · 껄렁이  #poly 2시간 전(오늘·6시간 이내) + in_progress 존재 → 작업 중
     · 댕댕이  #poly 7시간 전 → 최근 3시간 내 글 없음(idle)
     · 제민이  발언 없음 + 담당 in_progress('제민이') → 작업 중
     · 폴리코드팀 현황판 공지·비서실 지시는 #general 맥락 유지
     · 상세 패널: 최근 발언 방 이름·시각, 상태 근거, 진행 중 업무 표시
  B. 업무지시 없음
     · 곰곰이·껄렁이 → 최근 활동, 제민이·댕댕이 → 최근 3시간 내 글 없음
  C. 일부 방(secretariat)·/api/tasks 실패
     · 연결은 유지('실시간 연결'), 꼬붕이는 남은 #general 2시간 전 글 기준 '최근 활동'
  D. 일부 방(poly) 실패 + 업무지시 있음
     · 곰곰이는 남은 #general '곰곰이 팀장' 글(별칭 sends) + 담당 업무로 '작업 중'
  E. 모든 방 실패
     · 오프라인 안내로 떨어짐(연결 실패)
"""
import datetime
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.abspath(os.path.join(ROOT, "..", "ai-team-room-check", "status-test-2026-12-18"))
os.makedirs(OUT, exist_ok=True)

# 브라우저 시계를 2026-12-18 10:30 KST 로 고정 (Asia/Seoul 같은 날 판정을 결정적으로)
NOW = datetime.datetime(2026, 12, 18, 1, 30, 0, tzinfo=datetime.timezone.utc)
NOW_MS = int(NOW.timestamp() * 1000)

AG = {
    "김실장": ("비서실장 · 전체 총괄", "#ff9ec4", "🌸"),
    "꼬붕이": ("비서실 · 조사·실행 워커", "#f6b45c", "🐣"),
    "똑순이": ("비서실 · 영상·문서·리서치 워커", "#c3b3e8", "🐱"),
    "곰곰이": ("폴리코드팀 팀장", "#f472b6", "🐻"),
    "곰곰이 팀장": ("폴리코드팀 팀장", "#f472b6", "🐻"),
    "껄렁이": ("문서·기획·조사·정리", "#34d399", "😎"),
    "댕댕이": ("영상·이미지 제작 · 자료 조사·문서 정리", "#60a5fa", "🐶"),
    "제민이": ("리서치·수치 교차검증", "#6fc3ff", "💎"),
}

ROOMS = [
    {"slug": "general", "name": "전체 회의실", "description": "공지 · 일상 · 자유 안건", "position": 1,
     "message_count": 3, "last_id": 9000, "last_message_at": "2026-12-18T01:20:00.000Z"},
    {"slug": "secretariat", "name": "비서실 회의실", "description": "비서실 협업 · 일정 · 실행 안건", "position": 2,
     "message_count": 1, "last_id": 5, "last_message_at": "2026-12-18T01:20:00.000Z"},
    {"slug": "poly", "name": "폴리코드팀 회의실", "description": "폴리코드팀 기획 · 개발 · 리서치 안건", "position": 3,
     "message_count": 3, "last_id": 122, "last_message_at": "2026-12-18T01:00:00.000Z"},
]


def iso(minutes_ago):
    t = NOW - datetime.timedelta(minutes=minutes_ago)
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (t.microsecond // 1000)


def mkmsg(mid, room, sender, minutes_ago, content):
    role, color, emoji = AG[sender]
    return {
        "id": mid, "room": room, "sender": sender, "role": role, "color": color, "emoji": emoji,
        "content": content, "reply_to_id": None, "created_at": iso(minutes_ago), "reply_to": None,
    }


MESSAGES = {
    # 전체 회의실 — 김실장 공지(10분 전), 꼬붕이 옛 글(2시간 전, id 9000), 곰곰이 팀장 별칭 글(3시간 30분 전),
    #              똑순이 복귀 인사(15분 전 — 예전 고정 '휴가 중' 대신 실제 글 기준으로 상태 계산)
    "general": [
        mkmsg(40, "general", "김실장", 60 * 5, "지난주 전체 공지"),
        mkmsg(50, "general", "곰곰이 팀장", 210, "곰곰이 팀장 이름으로 남긴 전체 회의실 글"),
        mkmsg(9000, "general", "꼬붕이", 120, "꼬붕이 전체 회의실 오래된 글"),
        mkmsg(105, "general", "똑순이", 15, "똑순이 전체 회의실 복귀 인사"),
        mkmsg(100, "general", "김실장", 10, "[공지] 전체 회의실 공지 테스트 — 오피스 상태 연동 점검"),
    ],
    # 비서실 회의실 — 꼬붕이 최신 글(10분 전, id 5)
    "secretariat": [
        mkmsg(5, "secretariat", "꼬붕이", 10, "비서실 회의실에서 보낸 최신 글"),
    ],
    # 폴리코드팀 회의실 — 곰곰이 40분 전, 껄렁이 2시간 전, 댕댕이 7시간 전
    "poly": [
        mkmsg(119, "poly", "김실장", 60 * 9, "폴리코드팀 아침 공지"),
        mkmsg(120, "poly", "곰곰이", 40, "폴리코드팀 회의실 곰곰이 최신 착수 보고"),
        mkmsg(121, "poly", "껄렁이", 120, "껄렁이 1차 자료 정리 보고"),
        mkmsg(122, "poly", "댕댕이", 420, "댕댕이 오래 전 보고"),
    ],
}


def task(tid, title, assignee, status):
    return {
        "id": tid, "title": title, "description": "", "assignee": assignee,
        "priority": "높음", "status": status, "result_note": "",
        "created_at": iso(60 * 24), "updated_at": iso(30),
    }


TASKS_A = [
    task(6, "홍익대·국민대 비교 보고서", "곰곰이 팀장", "in_progress"),
    task(7, "수치 교차검증", "제민이", "in_progress"),
    task(8, "완료 업무", "댕댕이", "done"),
    task(9, "대기 업무", "껄렁이", "pending"),
]

STATE = {
    "tasks": TASKS_A,
    "tasks_fail": False,
    "fail_rooms": set(),
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

    def do_GET(self):
        u = urlparse(self.path)
        path = u.path
        if path == "/api/rooms":
            return self._json({"ok": True, "rooms": ROOMS})
        if path == "/api/tasks":
            if STATE["tasks_fail"]:
                return self._json({"ok": False, "error": "server_error", "message": "mock tasks failure"}, 500)
            return self._json({"ok": True, "tasks": STATE["tasks"]})
        if path.startswith("/api/rooms/") and path.endswith("/messages"):
            slug = path[len("/api/rooms/"):-len("/messages")]
            if slug in STATE["fail_rooms"]:
                return self._json({"ok": False, "error": "server_error", "message": "mock room failure"}, 500)
            if slug not in MESSAGES:
                return self._json({"ok": False, "error": "not_found"}, 404)
            q = parse_qs(u.query)
            limit = int((q.get("limit") or ["50"])[0] or 50)
            ms = MESSAGES[slug][-limit:]
            room = next((r for r in ROOMS if r["slug"] == slug), None)
            return self._json({"ok": True, "room": room, "messages": ms,
                               "latest_id": ms[-1]["id"] if ms else 0})
        if path == "/api/auth-status":
            return self._json({"ok": True, "authenticated": True, "configured": True, "locked": False,
                               "retry_after": 0, "max_fails": 5})
        if path == "/api/health":
            return self._json({"ok": True, "db": True})

        rel = "index.html" if path in ("/", "") else ("room.html" if path in ("/room", "/room/") else path.lstrip("/"))
        fp = os.path.abspath(os.path.join(ROOT, rel))
        if not fp.startswith(ROOT + os.sep) or not os.path.isfile(fp):
            return self._send(404, "not found", "text/plain; charset=utf-8")
        ext = os.path.splitext(fp)[1].lower()
        ctype = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                 ".css": "text/css; charset=utf-8", ".webp": "image/webp", ".png": "image/png",
                 ".json": "application/json; charset=utf-8", ".webmanifest": "application/manifest+json",
                 ".svg": "image/svg+xml"}.get(ext, "application/octet-stream")
        with open(fp, "rb") as f:
            return self._send(200, f.read(), ctype)


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    fails = []
    oks = []

    def note(cond, label, detail=""):
        (oks if cond else fails).append(label + ((" :: " + str(detail)) if (detail and not cond) else ""))
        print(("  OK   " if cond else "  FAIL ") + label + ((" :: " + str(detail)) if (detail and not cond) else ""))

    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=1,
                                  service_workers="block")
        ctx.add_init_script("try{localStorage.setItem('ai_team_room_key','test-key');}catch(e){}")
        pg = ctx.new_page()
        page_errors = []
        console_errors = []
        pg.on("pageerror", lambda e: page_errors.append(str(e)))
        pg.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        pg.clock.install(time=NOW)

        def load():
            pg.goto(base + "/", wait_until="domcontentloaded")
            pg.wait_for_function(
                "() => { const el = document.getElementById('connText'); return el && el.textContent.trim().length > 0; }",
                timeout=10000)
            pg.wait_for_timeout(600)

        def read_labels():
            return pg.evaluate("""() => {
                const out = {};
                document.querySelectorAll('.sy-label[data-person]').forEach(el => {
                    out[el.getAttribute('data-person')] = {
                        code: el.getAttribute('data-code'),
                        short: ((el.querySelector('.sy-st') || {}).textContent || '').trim()
                    };
                });
                return {
                    conn: ((document.getElementById('connText') || {}).textContent || '').trim(),
                    labels: out,
                };
            }""")

        def close_panel():
            if pg.locator('#inspector [data-act="close"]').count() > 0:
                pg.evaluate("() => { const b = document.querySelector('#inspector [data-act=\"close\"]'); if (b) b.click(); }")
                pg.wait_for_timeout(150)

        def open_person(key):
            close_panel()
            pg.evaluate("k => { const b = document.querySelector('.sy-label[data-person=\"' + k + '\"]'); if (b) b.click(); }", key)
            pg.wait_for_timeout(250)
            info = pg.evaluate("""() => {
                const el = document.getElementById('inspector');
                const a = el.querySelector('a.btn');
                return { text: el.innerText, link: a ? a.getAttribute('href') : '' };
            }""")
            return info

        def open_board(key):
            close_panel()
            pg.evaluate("k => { const b = document.querySelector('.sy-sign[data-sign=\"' + k + '\"]'); if (b) b.click(); }", key)
            pg.wait_for_timeout(250)
            info = pg.evaluate("""() => {
                const el = document.getElementById('inspector');
                return {
                    text: el.innerText,
                    rows: Array.from(el.querySelectorAll('.rows .row')).map(r => r.innerText.trim()),
                };
            }""")
            return info

        def check_codes(tag, expect):
            snap = read_labels()
            note(snap["conn"] == "실시간 연결", f"{tag}: 실시간 연결", snap["conn"])
            for key, want in expect.items():
                got = (snap["labels"].get(key) or {})
                note(got.get("code") == want, f"{tag}: {key} code={want}",
                     f"got={got}")
            return snap

        # ---------------- A. 업무지시(in_progress) 있음 ----------------
        print("── A. 업무지시 있음 ──")
        STATE["tasks"] = TASKS_A
        STATE["tasks_fail"] = False
        STATE["fail_rooms"] = set()
        page_errors.clear()
        console_errors.clear()
        load()
        check_codes("A", {
            "kim": "active", "kkobung": "active", "ttoksuni": "active",
            "gomgomi": "active", "kkulreong": "active", "daengdaengi": "idle", "jaemin": "active",
        })
        note(not page_errors, "A: page errors 0", page_errors)
        note(not console_errors, "A: console errors 0", console_errors)
        pg.screenshot(path=os.path.join(OUT, "A-office-1280x800.png"))

        # 상세 패널 — 곰곰이
        gom = open_person("gomgomi")
        note("작업 중" in gom["text"], "A: 곰곰이 상세 상태 '작업 중'", gom["text"][:200])
        note("폴리코드팀 회의실" in gom["text"], "A: 곰곰이 최근 발언 방 '폴리코드팀 회의실'", gom["text"][:400])
        note("09:50" in gom["text"], "A: 곰곰이 최근 발언 시각(09:50 KST · 40분 전)", gom["text"][:400])
        note("홍익대·국민대 비교 보고서" in gom["text"], "A: 곰곰이 담당 in_progress 업무 표시", gom["text"][:400])
        note("폴리코드팀 회의실 곰곰이 최신 착수 보고" in gom["text"], "A: 곰곰이 최근 발언 원문", gom["text"][:400])
        note(gom["link"] == "/room?room=poly", "A: 곰곰이 패널 회의실 링크 = #poly", gom["link"])

        # 상세 패널 — 꼬붕이 (created_at 기준 #secretariat 최신 글)
        kko = open_person("kkobung")
        note("작업 중" in kko["text"], "A: 꼬붕이 상세 상태 '작업 중'", kko["text"][:200])
        note("비서실 회의실" in kko["text"], "A: 꼬붕이 최근 발언 방 '비서실 회의실'", kko["text"][:400])
        note("비서실 회의실에서 보낸 최신 글" in kko["text"], "A: 꼬붕이 최근 발언 = #secretariat 글(id 작아도 최신)", kko["text"][:400])
        note("꼬붕이 전체 회의실 오래된 글" not in kko["text"], "A: 꼬붕이 옛 #general 글은 최근 발언으로 안 나옴", "")
        note(kko["link"] == "/room?room=secretariat", "A: 꼬붕이 패널 회의실 링크 = #secretariat", kko["link"])

        # 상세 패널 — 제민이 (발언 없음 + 담당 업무)
        jae = open_person("jaemin")
        note("작업 중" in jae["text"], "A: 제민이 상세 상태 '작업 중'(담당 업무)", jae["text"][:250])
        note("수치 교차검증" in jae["text"], "A: 제민이 담당 업무 제목 표시", jae["text"][:400])

        # 상세 패널 — 댕댕이 (idle)
        dae = open_person("daengdaengi")
        note("최근 3시간 내 글 없음" in dae["text"], "A: 댕댕이 상세 라벨 '최근 3시간 내 글 없음'", dae["text"][:250])
        note("폴리코드팀 회의실" in dae["text"], "A: 댕댕이 최근 발언 방 '폴리코드팀 회의실'", dae["text"][:400])

        # 상세 패널 — 똑순이 (2026-12-26 복귀: 고정 '휴가 중' 없이 #general 15분 전 글 → 작업 중)
        ttok = open_person("ttoksuni")
        note("작업 중" in ttok["text"], "A: 똑순이 실제 글 기준 '작업 중'", ttok["text"][:200])
        note("휴가" not in ttok["text"], "A: 똑순이 상세에 휴가 표기 없음", ttok["text"][:200])
        note("전체 회의실" in ttok["text"] and "10:15" in ttok["text"], "A: 똑순이 최근 발언 방·시각(전체 회의실 · 10:15)", ttok["text"][:400])
        note("똑순이 전체 회의실 복귀 인사" in ttok["text"], "A: 똑순이 최근 발언 원문", ttok["text"][:400])
        note(ttok["link"] == "/room?room=general", "A: 똑순이 패널 회의실 링크 = #general", ttok["link"])

        # 폴리코드팀 현황판 — 팀원 상태·방 이름 + 최근 공지는 #general
        pol = open_board("poly")
        note(all(nm in pol["text"] for nm in ("곰곰이", "껄렁이", "댕댕이", "제민이")), "A: 폴리 현황판 4명 표시", pol["text"][:300])
        note(any("껄렁이" in r and "작업 중" in r and "폴리코드팀 회의실" in r for r in pol["rows"]),
             "A: 폴리 현황판 껄렁이 작업 중 + 방 이름", pol["rows"])
        note(any("댕댕이" in r and "최근 3시간 내 글 없음" in r for r in pol["rows"]),
             "A: 폴리 현황판 댕댕이 idle 라벨", pol["rows"])
        note("전체 회의실 공지 테스트" in pol["text"], "A: 폴리 현황판 최근 공지 = #general 김실장 공지", pol["text"][-400:])
        pg.screenshot(path=os.path.join(OUT, "A-poly-board-1280x800.png"))

        # 비서실 현황판 — 워커 상태 + 최근 지시는 #general
        sec = open_board("secretariat")
        note(any("김실장" in r and "작업 중" in r for r in sec["rows"]), "A: 비서실 현황판 김실장 작업 중", sec["rows"])
        note(any("꼬붕이" in r and "작업 중" in r and "비서실 회의실" in r for r in sec["rows"]),
             "A: 비서실 현황판 꼬붕이 작업 중 + 방 이름", sec["rows"])
        note(any("똑순이" in r and "작업 중" in r and "영상·문서·리서치" in r for r in sec["rows"]),
             "A: 비서실 현황판 똑순이 작업 중 + 역할 표기", sec["rows"])
        note("전체 회의실 공지 테스트" in sec["text"], "A: 비서실 현황판 최근 지시 = #general 맥락", sec["text"][-400:])
        close_panel()

        # ---------------- B. 업무지시 없음 ----------------
        print("── B. 업무지시 없음 ──")
        STATE["tasks"] = []
        page_errors.clear()
        console_errors.clear()
        load()
        check_codes("B", {
            "kim": "active", "kkobung": "active", "ttoksuni": "active",
            "gomgomi": "recent", "kkulreong": "recent", "daengdaengi": "idle", "jaemin": "idle",
        })
        note(not page_errors, "B: page errors 0", page_errors)
        gom_b = open_person("gomgomi")
        note("최근 활동" in gom_b["text"], "B: 곰곰이 '최근 활동'(40분 전, 업무 없음)", gom_b["text"][:250])
        jae_b = open_person("jaemin")
        note("최근 3시간 내 글 없음" in jae_b["text"], "B: 제민이 '최근 3시간 내 글 없음'", jae_b["text"][:250])
        close_panel()

        # ---------------- C. 일부 방(secretariat)·/api/tasks 실패 ----------------
        print("── C. secretariat·tasks 실패 ──")
        STATE["tasks_fail"] = True
        STATE["fail_rooms"] = {"secretariat"}
        page_errors.clear()
        load()
        check_codes("C", {
            "kim": "active", "kkobung": "recent", "ttoksuni": "active",
            "gomgomi": "recent", "kkulreong": "recent", "daengdaengi": "idle", "jaemin": "idle",
        })
        note(not page_errors, "C: page errors 0", page_errors)
        kko_c = open_person("kkobung")
        note("최근 활동" in kko_c["text"], "C: 꼬붕이는 남은 #general 2시간 전 글 기준 '최근 활동'", kko_c["text"][:300])
        note("전체 회의실" in kko_c["text"], "C: 꼬붕이 최근 발언 방 '전체 회의실'", kko_c["text"][:400])
        close_panel()

        # ---------------- D. poly 실패 + 업무지시 있음 ----------------
        print("── D. poly 실패 + 업무지시 있음 ──")
        STATE["tasks_fail"] = False
        STATE["tasks"] = TASKS_A
        STATE["fail_rooms"] = {"poly"}
        page_errors.clear()
        load()
        check_codes("D", {
            "kim": "active", "kkobung": "active", "ttoksuni": "active",
            "gomgomi": "active", "kkulreong": "idle", "daengdaengi": "idle", "jaemin": "active",
        })
        note(not page_errors, "D: page errors 0", page_errors)
        gom_d = open_person("gomgomi")
        note("곰곰이 팀장 이름으로 남긴 전체 회의실 글" in gom_d["text"],
             "D: 곰곰이 별칭('곰곰이 팀장') 글도 최근 발언으로 인식", gom_d["text"][:500])
        note("전체 회의실" in gom_d["text"] and "홍익대·국민대 비교 보고서" in gom_d["text"],
             "D: 곰곰이 작업 중 근거 = 담당 업무 + 방 '전체 회의실'", gom_d["text"][:500])
        close_panel()

        # ---------------- E. 모든 방 실패 → 오프라인 ----------------
        print("── E. 모든 방 실패 ──")
        STATE["fail_rooms"] = {"general", "secretariat", "poly"}
        page_errors.clear()
        load()
        snap = read_labels()
        note(snap["conn"] == "오프라인", "E: 모든 방 실패 시 오프라인 안내", snap["conn"])
        note(not page_errors, "E: page errors 0", page_errors)

        browser.close()

    print("\n── 결과 ──")
    print(f"통과 {len(oks)} · 실패 {len(fails)}")
    if fails:
        for f in fails:
            print("  FAIL " + f)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
