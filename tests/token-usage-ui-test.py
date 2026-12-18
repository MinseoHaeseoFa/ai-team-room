#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""코랩스페이스 📊 토큰 사용량 팝업 · 하단 버튼 배치 — 로컬 브라우저 실측 (2026-12-18)

    python3 tests/token-usage-ui-test.py

work/ai-team-room 정적 파일을 로컬 HTTP 서버로 서빙하고 /api/* 는 목 응답으로 채워
실제 브라우저(Playwright Chromium)에서 배치·팝업·저장·반응형을 확인합니다.
(실제 회의실 D1·라이브 사이트에는 아무것도 쓰지 않습니다.)

확인하는 것
  A. 하단 버튼 배치 — 1440·1280·1024·800·760(한 줄) / 759·390(프리셋 위 양쪽)
     12~16px 간격 · 가운데 정렬 · .hint 와 겹침 0 · 가로 넘침 0
  B. 팝업 열기 — 열 때 GET /api/token-usage 1회 · 자동 폴링 없음(대기해도 1회) · 새로고침 버튼에만 2회
  C. 표시 — 비서실(직접 입력·이전 주기 배지·04:00 다음 리셋) / 폴리코드팀(바·%·80↑ 노랑·95↑ 빨강·리셋·마지막 갱신)
     상태 hold(갱신 보류)·unavailable(확인 불가) · 안내 문구
  D. 비서실 편집 — 저장 POST · 초기화(null) POST · 잘못된 입력 거부 · 저장 뒤 추가 GET 없음
  E. 401 → 회의실 비밀번호 연결(/api/session) → 다시 불러오기
  F. ESC·배경·닫기 버튼으로 닫기
  G. 390px 팝업이 화면 밖으로 넘치지 않음 + 스크린샷(390 · 1280)
"""
import copy
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WS = os.path.abspath(os.path.join(ROOT, "..", ".."))
SHOTS = os.path.join(WS, "downloads")
os.makedirs(SHOTS, exist_ok=True)

NOW = "2026-12-18T06:10:00.000Z"  # 15:10 KST


def mk_usage(status_overrides=None):
    """비서실 3인 + 폴리코드팀 4인 — 시각·임계치·상태를 두루 담은 표본."""
    data = {
        "ok": True,
        "server_time": NOW,
        "thresholds": {"warn": 80, "danger": 95},
        "groups": [
            {
                "id": "secretary", "title": "비서실", "subtitle": "김실장 · 꼬붕이 · 똑순이",
                "note": "매일 04:00 KST 일일 리셋 기준 · 대표님 직접 입력", "editable": True,
                "reset_rule": {"kind": "daily", "time": "04:00", "timezone": "Asia/Seoul",
                               "cycle_start": "2026-12-17T19:00:00.000Z", "next_reset_at": "2026-12-18T19:00:00.000Z"},
                "members": [
                    {"id": "kim", "name": "김실장", "emoji": "🌸", "team": "secretary", "usage_pct": 51, "level": "normal",
                     "status": "normal", "reset_at": None, "note": "", "updated_at": "2026-12-18T02:04:26.000Z", "updated_by": "manual", "stale": False},
                    {"id": "kkobung", "name": "꼬붕이", "emoji": "🐣", "team": "secretary", "usage_pct": 58, "level": "normal",
                     "status": "normal", "reset_at": None, "note": "", "updated_at": "2026-12-18T02:05:18.000Z", "updated_by": "manual", "stale": False},
                    {"id": "ttoksoon", "name": "똑순이", "emoji": "🐱", "team": "secretary", "usage_pct": 23, "level": "normal",
                     "status": "normal", "reset_at": None, "note": "", "updated_at": "2026-12-17T10:00:00.000Z", "updated_by": "manual", "stale": True},
                ],
            },
            {
                "id": "poly", "title": "폴리코드팀", "subtitle": "곰곰이 팀장 · 껄렁이 · 댕댕이 · 제민이",
                "note": "매일 09:00 · 17:00 팀원 보고 기준", "editable": False,
                "members": [
                    {"id": "gomgomi", "name": "곰곰이 팀장", "emoji": "🐻", "team": "poly", "usage_pct": 42, "level": "normal",
                     "status": "normal", "reset_at": "2026-12-19T00:00:00+09:00", "note": "", "updated_at": "2026-12-18T05:51:00.000Z", "updated_by": "api:gomgomi", "stale": False},
                    {"id": "kkulreong", "name": "껄렁이", "emoji": "😎", "team": "poly", "usage_pct": 80, "level": "warn",
                     "status": "normal", "reset_at": "2026-12-19T09:00:00+09:00", "note": "", "updated_at": "2026-12-18T05:52:00.000Z", "updated_by": "api:kkulreong", "stale": False},
                    {"id": "daengdaengi", "name": "댕댕이", "emoji": "🐶", "team": "poly", "usage_pct": 95, "level": "danger",
                     "status": "normal", "reset_at": "2026-12-19T17:00:00+09:00", "note": "", "updated_at": "2026-12-18T05:53:00.000Z", "updated_by": "api:daengdaengi", "stale": False},
                    {"id": "jaemin", "name": "제민이", "emoji": "💎", "team": "poly", "usage_pct": None, "level": "none",
                     "status": "hold", "reset_at": "2026-12-19T00:00:00+09:00", "note": "100% 근접으로 이번 보고 생략",
                     "updated_at": "2026-12-18T05:54:00.000Z", "updated_by": "api:jaemin", "stale": False},
                ],
            },
        ],
    }
    if status_overrides:
        for g in data["groups"]:
            for m in g["members"]:
                if m["id"] in status_overrides:
                    m.update(status_overrides[m["id"]])
    return data


STATE = {
    "usage": mk_usage(),
    "gets": 0,
    "posts": [],
    "session_posts": [],
    "unauth": False,
}

ROOMS = [
    {"slug": "general", "name": "전체 회의실", "description": "공지", "position": 1},
    {"slug": "secretariat", "name": "비서실 회의실", "description": "비서실", "position": 2},
    {"slug": "poly", "name": "폴리코드팀 회의실", "description": "폴리", "position": 3},
]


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
        if path == "/api/token-usage":
            STATE["gets"] += 1
            if STATE["unauth"]:
                return self._json({"ok": False, "code": "unauthorized", "message": "로그인이 필요합니다."}, 401)
            return self._json(STATE["usage"])
        if path == "/api/rooms":
            return self._json({"ok": True, "rooms": ROOMS})
        if path.startswith("/api/rooms/") and path.endswith("/messages"):
            slug = path[len("/api/rooms/"):-len("/messages")]
            room = next((r for r in ROOMS if r["slug"] == slug), ROOMS[0])
            return self._json({"ok": True, "room": room, "messages": [], "latest_id": 0})
        if path == "/api/tasks":
            return self._json({"ok": True, "tasks": [], "assignees": [], "priorities": [], "statuses": []})
        if path == "/api/auth-status":
            return self._json({"ok": True, "authenticated": True, "configured": True, "locked": False, "retry_after": 0, "max_fails": 5})
        if path == "/api/health":
            return self._json({"ok": True, "db": True})

        rel = "index.html" if path in ("/", "") else (path.lstrip("/") or "index.html")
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

    def do_POST(self):
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n).decode("utf-8") if n else "{}"
        body = json.loads(raw or "{}")
        if u.path == "/api/token-usage":
            STATE["posts"].append(body)
            member_id = body.get("member")
            found = None
            for g in STATE["usage"]["groups"]:
                for m in g["members"]:
                    if m["id"] == member_id:
                        found = m
            if not found:
                return self._json({"ok": False, "code": "bad_member", "message": "member 가 없습니다."}, 400)
            pct = body.get("usage_pct")
            found["usage_pct"] = None if pct is None else int(pct)
            found["status"] = "normal"
            found["note"] = ""
            found["updated_by"] = "manual"
            found["updated_at"] = "2026-12-18T06:12:00.000Z"
            found["stale"] = False
            found["level"] = "none" if pct is None else ("danger" if pct >= 95 else "warn" if pct >= 80 else "normal")
            return self._json({"ok": True, "member": copy.deepcopy(found), "pushed_to_secretary": None})
        if u.path == "/api/session":
            STATE["session_posts"].append({"key": self.headers.get("X-Room-Key", "")})
            if self.headers.get("X-Room-Key") == "right-key":
                return self._json({"ok": True})
            return self._json({"ok": False, "message": "비밀번호가 맞지 않습니다."}, 401)
        return self._json({"ok": False, "error": "not_found"}, 404)


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % srv.server_address[1]

    fails = []
    oks = []

    def note(cond, label, detail=""):
        (oks if cond else fails).append(label + ((" :: " + str(detail)) if (detail != "" and not cond) else ""))
        print(("  OK   " if cond else "  FAIL ") + label + ((" :: " + str(detail)) if (detail != "" and not cond) else ""))

    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=1, service_workers="block")
        ctx.add_init_script("try{sessionStorage.setItem('colab_unlocked','1');}catch(e){}")
        pg = ctx.new_page()
        page_errors = []
        pg.on("pageerror", lambda e: page_errors.append(str(e)))
        pg.goto(base + "/", wait_until="domcontentloaded")
        pg.wait_for_function("() => { const el=document.getElementById('connText'); return el && el.textContent.trim().length>0; }", timeout=10000)
        pg.wait_for_timeout(900)  # 로더 사라짐

        def metrics():
            return pg.evaluate("""() => {
              const r = (el) => { if (!el) return null; const b = el.getBoundingClientRect();
                return {left:b.left, right:b.right, top:b.top, bottom:b.bottom, width:b.width, height:b.height}; };
              const hintEl = document.querySelector('.hint');
              const hintVisible = !!(hintEl && getComputedStyle(hintEl).display !== 'none');
              return {
                intro: r(document.querySelector('.dock .intro-link')),
                presets: r(document.querySelector('.dock .presets')),
                usage: r(document.querySelector('.dock .usage-link')),
                dock: r(document.querySelector('.dock')),
                hint: hintVisible ? r(hintEl) : null,
                vw: window.innerWidth, vh: window.innerHeight,
                scrollW: document.documentElement.scrollWidth,
                scrollH: document.documentElement.scrollHeight
              };
            }""")

        # ── A. 배치 (넓은 화면) ─────────────────────────────────────────
        for w, h in ((1440, 900), (1280, 800), (1024, 768), (800, 900), (760, 900)):
            pg.set_viewport_size({"width": w, "height": h})
            pg.wait_for_timeout(180)
            m = metrics()
            ok = m["intro"] and m["presets"] and m["usage"]
            note(ok, "%dpx: 하단 세 요소 모두 있음" % w)
            if not ok:
                continue
            same_row = abs(m["intro"]["top"] - m["presets"]["top"]) < 70 and abs(m["presets"]["bottom"] - m["usage"]["bottom"]) < 40
            # 세로 중심 정렬 확인
            ci = (m["intro"]["top"] + m["intro"]["bottom"]) / 2
            cu = (m["usage"]["top"] + m["usage"]["bottom"]) / 2
            cp = (m["presets"]["top"] + m["presets"]["bottom"]) / 2
            aligned = abs(ci - cp) <= 1.5 and abs(cu - cp) <= 1.5
            note(same_row and aligned, "%dpx: [소개]-[프리셋]-[토큰 사용량] 한 줄 · 세로 중심 정렬" % w,
                 (m["intro"]["top"], m["presets"]["top"], m["usage"]["top"], round(ci, 1), round(cp, 1), round(cu, 1)))
            gapL = m["presets"]["left"] - m["intro"]["right"]
            gapR = m["usage"]["left"] - m["presets"]["right"]
            note(12 <= gapL <= 16 and 12 <= gapR <= 16, "%dpx: 좌우 간격 12~16px (%.1f / %.1f)" % (w, gapL, gapR), (gapL, gapR))
            d_center = (m["intro"]["left"] + m["usage"]["right"]) / 2
            note(abs(d_center - w / 2) <= 2, "%dpx: 세 버튼 묶음 가운데 정렬 (%.1f vs %.1f)" % (w, d_center, w / 2), d_center)
            note(m["scrollW"] <= w + 1, "%dpx: 가로 넘침 없음 (scrollWidth %d)" % (w, m["scrollW"]), m["scrollW"])
            if m["hint"]:
                note(m["hint"]["right"] + 8 <= m["intro"]["left"],
                     "%dpx: 왼쪽 .hint 와 겹침 없음 (hint.right %.1f < intro.left %.1f)" % (w, m["hint"]["right"], m["intro"]["left"]),
                     (m["hint"], m["intro"]))
            else:
                note(True, "%dpx: .hint 숨김(겹침 없음)" % w)

        # 1279px: hint 숨김 확인
        pg.set_viewport_size({"width": 1279, "height": 800})
        pg.wait_for_timeout(120)
        m = metrics()
        note(m["hint"] is None, "1279px: .hint 숨김(하단 독과 겹침 방지)")

        # ── A-2. 모바일 배치 ────────────────────────────────────────────
        for w, h in ((759, 900), (390, 844)):
            pg.set_viewport_size({"width": w, "height": h})
            pg.wait_for_timeout(180)
            m = metrics()
            note(abs(m["intro"]["left"] - 8) <= 1.5 and abs(m["usage"]["right"] - (w - 8)) <= 1.5,
                 "%dpx: 모바일 소개 왼쪽 8 · 토큰 사용량 오른쪽 8" % w,
                 (m["intro"]["left"], m["usage"]["right"], w))
            gap_i = m["presets"]["top"] - m["intro"]["bottom"]
            gap_u = m["presets"]["top"] - m["usage"]["bottom"]
            note(2 <= gap_i <= 14 and 2 <= gap_u <= 14, "%dpx: 프리셋 바 바로 위 (위 여백 %.1f / %.1f)" % (w, gap_i, gap_u), (gap_i, gap_u))
            note(m["intro"]["right"] < m["usage"]["left"] - 20, "%dpx: 소개와 토큰 사용량 사이 겹침 없음" % w,
                 (m["intro"]["right"], m["usage"]["left"]))
            note(m["scrollW"] <= w + 1, "%dpx: 가로 넘침 없음 (scrollWidth %d)" % (w, m["scrollW"]), m["scrollW"])
            note(m["presets"]["left"] >= 0 and m["presets"]["right"] <= w, "%dpx: 프리셋 바 화면 안에 있음" % w)

        pg.set_viewport_size({"width": 1280, "height": 800})
        pg.wait_for_timeout(200)
        pg.screenshot(path=os.path.join(SHOTS, "colab-dock-1280.png"))
        pg.set_viewport_size({"width": 390, "height": 844})
        pg.wait_for_timeout(200)
        pg.screenshot(path=os.path.join(SHOTS, "colab-dock-390.png"))

        # ── B. 팝업 열기 · 수동 조회 ────────────────────────────────────
        STATE["gets"] = 0
        pg.set_viewport_size({"width": 1280, "height": 800})
        pg.wait_for_timeout(150)
        pg.click("[data-usage-open]")
        pg.wait_for_selector("#usageBackdrop:not([hidden])")
        pg.wait_for_selector(".us-group[data-group='secretary']")
        pg.wait_for_timeout(300)
        note(STATE["gets"] == 1, "팝업 열 때 GET /api/token-usage 정확히 1회", STATE["gets"])
        note(pg.locator(".us-group").count() == 2, "묶음 2개(비서실 · 폴리코드팀)")
        note(pg.locator(".us-group[data-group='secretary'] .us-row").count() == 3, "비서실 3줄")
        note(pg.locator(".us-group[data-group='poly'] .us-row").count() == 4, "폴리코드팀 4줄")
        note(pg.locator(".us-group[data-group='secretary'] form[data-us-edit]").count() == 3, "비서실 3줄 모두 직접 입력 폼")
        note(pg.locator(".us-group[data-group='poly'] form").count() == 0, "폴리코드팀 줄에는 편집 폼 없음")

        pg.wait_for_timeout(2500)
        note(STATE["gets"] == 1, "열어 둔 2.5초 동안 추가 GET 없음(자동 폴링 없음)", STATE["gets"])

        txt = pg.inner_text("#usageBody")
        note("매일 09:00 · 17:00 팀원 보고 기준" in txt, "폴리코드팀 안내 문구: 매일 09:00 · 17:00 팀원 보고 기준")
        note("매일 04:00 KST 일일 리셋 기준" in txt, "비서실 안내 문구: 매일 04:00 KST 일일 리셋 기준")
        note("12.19 00:00 KST" in txt, "리셋 일시 표시 (12.19 00:00 KST)")
        note("12.18 14:51 KST" in txt, "마지막 갱신 시각 표시 (12.18 14:51 KST)")
        note("12.19 04:00 KST" in txt, "비서실 다음 리셋 표시 (12.19 04:00 KST)")

        rows = pg.evaluate("""() => {
          const out = {};
          document.querySelectorAll('.us-row').forEach(el => {
            const pctEl = el.querySelector('.us-pct');
            const bar = el.querySelector('.us-bar > span');
            out[el.getAttribute('data-member')] = {
              level: el.getAttribute('data-level'), status: el.getAttribute('data-status'),
              stale: el.getAttribute('data-stale'),
              pct: pctEl ? pctEl.textContent.trim() : null,
              barW: bar ? bar.style.width : null,
              barBg: bar ? getComputedStyle(bar).backgroundImage : null,
              barVisible: el.querySelector('.us-bar') ? getComputedStyle(el.querySelector('.us-bar')).display !== 'none' : false,
              badgeStale: !!el.querySelector('.us-badge.is-stale'),
              badgeHold: !!el.querySelector('.us-badge.is-hold'),
              badgeUnavail: !!el.querySelector('.us-badge.is-unavail'),
              text: el.textContent.replace(/\\s+/g, ' ').trim()
            };
          });
          return out;
        }""")
        note(rows["gomgomi"]["level"] == "normal" and rows["gomgomi"]["barW"] == "42%" and rows["gomgomi"]["pct"] == "42%",
             "곰곰이 42% · 기본색 바", rows["gomgomi"])
        note(rows["kkulreong"]["level"] == "warn" and rows["kkulreong"]["pct"] == "80%", "껄렁이 80% → warn(노랑)", rows["kkulreong"]["level"])
        note(rows["daengdaengi"]["level"] == "danger" and rows["daengdaengi"]["pct"] == "95%", "댕댕이 95% → danger(빨강)", rows["daengdaengi"]["level"])
        note("240, 169, 28" in (rows["kkulreong"]["barBg"] or ""), "80% 바 실제 색 노랑(#f0a91c 계열)", rows["kkulreong"]["barBg"])
        note("240, 54, 77" in (rows["daengdaengi"]["barBg"] or ""), "95% 바 실제 색 빨강(#f0364d 계열)", rows["daengdaengi"]["barBg"])
        note("52, 201, 139" in (rows["gomgomi"]["barBg"] or ""), "기본 바 초록 계열", rows["gomgomi"]["barBg"])
        note(rows["jaemin"]["status"] == "hold" and rows["jaemin"]["badgeHold"] and not rows["jaemin"]["barVisible"],
             "제민이 hold → 갱신 보류 배지 · 바 숨김", rows["jaemin"])
        note("100% 근접으로 이번 보고 생략" in rows["jaemin"]["text"], "제민이 note 표시")
        note(rows["kim"]["stale"] == "false" and rows["kim"]["pct"] == "51%" and not rows["kim"]["badgeStale"], "김실장 51% · 현재 주기")
        note(rows["ttoksoon"]["stale"] == "true" and rows["ttoksoon"]["badgeStale"] and "지난 주기" in rows["ttoksoon"]["text"],
             "똑순이 이전 주기 배지 · 지난 주기 안내", rows["ttoksoon"])

        # ── 팝업 스크린샷 (1280 · 첫 상태 그대로) ────────────────────
        pg.screenshot(path=os.path.join(SHOTS, "colab-token-usage-1280.png"))
        pg.evaluate("() => { const b=document.querySelector('.us-body'); b.scrollTop = b.scrollHeight; }")
        pg.wait_for_timeout(200)
        pg.screenshot(path=os.path.join(SHOTS, "colab-token-usage-1280-bottom.png"))
        pg.evaluate("() => { const b=document.querySelector('.us-body'); b.scrollTop = 0; }")
        pg.wait_for_timeout(120)

        # ── 새로고침 버튼 → 2회째 GET + 상태 변경 반영 ──────────────────
        STATE["usage"] = mk_usage({
            "daengdaengi": {"usage_pct": None, "level": "none", "status": "unavailable", "note": "조회 실패"},
            "jaemin": {"usage_pct": 12, "level": "normal", "status": "normal", "note": "", "updated_at": "2026-12-18T06:05:00.000Z"},
        })
        pg.click("#usageRefresh")
        pg.wait_for_function("() => { const el=document.querySelector('.us-row[data-member=\"jaemin\"] .us-pct'); return el && el.textContent.indexOf('12') >= 0; }", timeout=5000)
        pg.wait_for_timeout(200)
        note(STATE["gets"] == 2, "↻ 새로고침 버튼 → GET 2회째", STATE["gets"])
        rows = pg.evaluate("""() => {
          const out = {};
          document.querySelectorAll('.us-row').forEach(el => {
            out[el.getAttribute('data-member')] = {
              status: el.getAttribute('data-status'), text: el.textContent.replace(/\\s+/g, ' ').trim(),
              badgeUnavail: !!el.querySelector('.us-badge.is-unavail'),
              barVisible: el.querySelector('.us-bar') ? getComputedStyle(el.querySelector('.us-bar')).display !== 'none' : false
            };
          });
          return out;
        }""")
        note(rows["daengdaengi"]["status"] == "unavailable" and rows["daengdaengi"]["badgeUnavail"] and "확인 불가" in rows["daengdaengi"]["text"]
             and not rows["daengdaengi"]["barVisible"], "새로고침 뒤 댕댕이 unavailable(확인 불가) · 바 숨김", rows["daengdaengi"])
        note(rows["jaemin"]["status"] == "normal" and "12%" in rows["jaemin"]["text"], "새로고침 뒤 제민이 12% normal 표시", rows["jaemin"])

        # ── D. 비서실 저장 · 초기화 ────────────────────────────────────
        STATE["posts"].clear()
        gets_before = STATE["gets"]
        pg.fill("#us-num-kim", "63")
        pg.click(".us-row[data-member='kim'] [data-us-save]")
        pg.wait_for_function("() => { const el=document.querySelector('.us-row[data-member=\"kim\"] .us-pct'); return el && el.textContent.indexOf('63') >= 0; }", timeout=5000)
        pg.wait_for_timeout(200)
        note(STATE["posts"] == [{"member": "kim", "usage_pct": 63}], "김실장 저장 → POST {member:'kim', usage_pct:63}", STATE["posts"])
        note(STATE["gets"] == gets_before, "저장 뒤 추가 GET 없음(응답의 member 로 바로 갱신)", (STATE["gets"], gets_before))
        note("저장했습니다" in pg.inner_text(".us-row[data-member='kim'] .us-edit-msg"), "저장 확인 문구 표시")

        STATE["posts"].clear()
        pg.click(".us-row[data-member='kim'] [data-us-reset]")
        pg.wait_for_function("() => { const el=document.querySelector('.us-row[data-member=\"kim\"] .us-pct'); return el && el.textContent.indexOf('미확인') >= 0; }", timeout=5000)
        pg.wait_for_timeout(200)
        note(STATE["posts"] == [{"member": "kim", "usage_pct": None}], "초기화 → POST {member:'kim', usage_pct:null}", STATE["posts"])
        note(pg.locator(".us-row[data-member='kim'] [data-us-reset]").is_disabled(), "초기화 뒤 초기화 버튼 비활성")
        note(pg.input_value("#us-num-kim") == "", "초기화 뒤 입력칸 비움")

        STATE["posts"].clear()
        pg.fill("#us-num-kkobung", "150")
        pg.click(".us-row[data-member='kkobung'] [data-us-save]")
        pg.wait_for_timeout(250)
        note(STATE["posts"] == [], "150 입력 → POST 없음")
        note("0~100" in pg.inner_text(".us-row[data-member='kkobung'] .us-edit-msg"), "150 입력 → 오류 문구")
        pg.fill("#us-num-kkobung", "")
        pg.click(".us-row[data-member='kkobung'] [data-us-save]")
        pg.wait_for_timeout(250)
        note(STATE["posts"] == [], "빈 값 저장 → POST 없음")

        # ── G. 390px 팝업 ──────────────────────────────────────────────
        pg.set_viewport_size({"width": 390, "height": 844})
        pg.wait_for_timeout(300)
        box = pg.evaluate("""() => {
          const p = document.querySelector('.us-panel').getBoundingClientRect();
          const body = document.querySelector('.us-body');
          const over = [];
          document.querySelectorAll('.us-panel *').forEach(el => {
            const b = el.getBoundingClientRect();
            if (b.width > 0 && (b.right > window.innerWidth + 0.5 || b.left < -0.5)) over.push(el.className || el.tagName);
          });
          return {left:p.left, right:p.right, top:p.top, bottom:p.bottom, vw:innerWidth, vh:innerHeight,
                  bodyScrollW: body.scrollWidth, bodyClientW: body.clientWidth,
                  docScrollW: document.documentElement.scrollWidth, overflow: over.slice(0, 5)};
        }""")
        note(box["left"] >= 0 and box["right"] <= 390.5, "390px: 팝업이 화면 가로 안에 있음", box)
        note(box["top"] >= 0 and box["bottom"] <= 844.5, "390px: 팝업이 화면 세로 안에 있음", box)
        note(box["bodyScrollW"] <= box["bodyClientW"] + 1, "390px: 팝업 본문 가로 넘침 없음", box)
        note(not box["overflow"], "390px: 팝업 안 요소가 화면 밖으로 나가지 않음", box["overflow"])
        note(pg.locator(".us-row[data-member='kim'] .us-edit-ctl").is_visible(), "390px: 저장·초기화 조작칸 보임")
        pg.screenshot(path=os.path.join(SHOTS, "colab-token-usage-390.png"))
        # 팝업 내부 스크롤로 아래(폴리코드팀) 확인 후 두 번째 스크린샷
        pg.evaluate("() => { const b=document.querySelector('.us-body'); b.scrollTop = b.scrollHeight; }")
        pg.wait_for_timeout(200)
        pg.screenshot(path=os.path.join(SHOTS, "colab-token-usage-390-bottom.png"))

        # ── F. 닫기: ESC · 배경 클릭 · 닫기 버튼 ────────────────────────
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(150)
        note(pg.locator("#usageBackdrop").get_attribute("hidden") is not None, "ESC → 팝업 닫힘")
        note(pg.evaluate("() => document.documentElement.style.overflow") != "hidden", "닫기 뒤 페이지 스크롤 복원")

        pg.set_viewport_size({"width": 1280, "height": 800})
        pg.wait_for_timeout(150)
        pg.click("[data-usage-open]")
        pg.wait_for_timeout(250)
        pg.mouse.click(6, 6)
        pg.wait_for_timeout(150)
        note(pg.locator("#usageBackdrop").get_attribute("hidden") is not None, "배경 클릭 → 팝업 닫힘")

        gets_before = STATE["gets"]
        pg.click("[data-usage-open]")
        pg.wait_for_timeout(300)
        note(STATE["gets"] == gets_before + 1, "다시 열면 다시 GET (열 때마다 1회)", (STATE["gets"], gets_before))
        pg.click("#usageClose")
        pg.wait_for_timeout(150)
        note(pg.locator("#usageBackdrop").get_attribute("hidden") is not None, "× 버튼 → 팝업 닫힘")
        note(STATE["gets"] == gets_before + 1, "닫는 동안 추가 GET 없음", STATE["gets"])

        # ── E. 401 → 비밀번호 연결 → 다시 읽기 ─────────────────────────
        STATE["unauth"] = True
        pg.click("[data-usage-open]")
        pg.wait_for_selector("#usageConnect")
        pg.fill("#usageKey", "wrong-key")
        pg.click("#usageConnectBtn")
        pg.wait_for_timeout(350)
        note("맞지 않습니다" in pg.inner_text("#usageConnectErr"), "틀린 비밀번호 → 안내 문구")
        STATE["unauth"] = False
        pg.fill("#usageKey", "right-key")
        pg.click("#usageConnectBtn")
        pg.wait_for_selector(".us-group[data-group='poly']", timeout=5000)
        pg.wait_for_timeout(250)
        note(True, "비밀번호 연결 뒤 사용량 표시")
        note(pg.locator("#usageConnect").count() == 0, "연결 뒤 연결 폼 사라짐")
        note(any(s.get("key") == "right-key" for s in STATE["session_posts"]), "POST /api/session X-Room-Key 전달", STATE["session_posts"])
        pg.keyboard.press("Escape")

        # ── 390px: 갱신 보류(hold) 상태가 한눈에 보이는지 + 스크린샷 ──────
        STATE["usage"] = mk_usage()
        pg.set_viewport_size({"width": 390, "height": 844})
        pg.wait_for_timeout(150)
        pg.click("[data-usage-open]")
        pg.wait_for_selector(".us-row[data-member='jaemin'].us-row[data-status='hold']", timeout=5000)
        pg.wait_for_timeout(250)
        note(pg.locator(".us-row[data-member='jaemin'] .us-badge.is-hold").is_visible(), "390px: 제민이 갱신 보류 배지 보임")
        pg.evaluate("() => { const b=document.querySelector('.us-body'); b.scrollTop = 0; }")
        pg.wait_for_timeout(150)
        pg.screenshot(path=os.path.join(SHOTS, "colab-token-usage-390.png"))
        pg.evaluate("() => { const b=document.querySelector('.us-body'); b.scrollTop = b.scrollHeight; }")
        pg.wait_for_timeout(200)
        pg.screenshot(path=os.path.join(SHOTS, "colab-token-usage-390-hold.png"))
        pg.keyboard.press("Escape")

        note(not page_errors, "브라우저 JS 오류 없음", page_errors[:3])
        browser.close()

    print("── 토큰 사용량 팝업 · 하단 버튼 배치 — 로컬 브라우저 검사 ──")
    for o in oks:
        print("  OK   " + o)
    for f in fails:
        print("  FAIL " + f)
    print("\n통과 %d · 실패 %d" % (len(oks), len(fails)))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
