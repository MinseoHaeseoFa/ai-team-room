#!/usr/bin/env python3
"""코랩스페이스 · 회의실 라이브 실측 (2026-12-03 방 재편 · 2026-12-17 PIN 잠금 반영)

    PLAYWRIGHT_BROWSERS_PATH=/workspace/.cache/ms-playwright python3 tests/live-check-room.py

- PIN 잠금 이후: 입장 키(ROOM_KEY)로 /api/session 에서 세션 쿠키를 받아 브라우저에 심고 화면을 검사합니다.
- 첫 화면 '/' : 제목·HUD 부제 확인, 1280×800 / 390×844
- 회의실 '/room' : 방 3개, 사이드바 타이틀, 1280×800 / 390×844
- 잠금 확인: 세션 없이 '/' → PIN 로그인 화면
- 각 화면: 콘솔 에러·페이지 에러 0건, 가로 넘침 0px, 스크린샷 저장
입장 키는 환경변수 ROOM_KEY 로 받습니다(스크립트에 적지 않습니다).
"""
import json
import os
import sys
import urllib.request

from playwright.sync_api import sync_playwright

BASE = os.environ.get("ROOM_BASE", "https://ai-team-room-457.pages.dev")
KEY = os.environ.get("ROOM_KEY", "")
OUT = os.environ.get("SHOT_DIR", "work/room-shots-2026-12-03")
os.makedirs(OUT, exist_ok=True)

results = []


def api_rooms():
    try:
        req = urllib.request.Request(
            BASE + "/api/rooms",
            headers={"Authorization": "Bearer " + KEY, "User-Agent": "ai-team-room-agent/1.0"},
        )
        return json.load(urllib.request.urlopen(req, timeout=20))["rooms"]
    except Exception as e:  # noqa: BLE001
        # 브라우저용 라이브러리(LD_LIBRARY_PATH) 때문에 이 프로세스의 SSL 이 막힐 수 있습니다.
        return [{"slug": "(건너뜀)", "name": str(e)[:60], "message_count": 0}]


def session_cookie():
    """PIN 잠금(2026-12-17) — 입장 키로 세션 쿠키를 받아 옵니다(AI·스크립트용 경로)."""
    req = urllib.request.Request(
        BASE + "/api/session",
        data=b"{}",
        method="POST",
        headers={
            "Authorization": "Bearer " + KEY,
            "Content-Type": "application/json",
            "User-Agent": "ai-team-room-agent/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as res:
        raw = res.headers.get("Set-Cookie") or ""
    if "room_session=" not in raw:
        raise SystemExit("세션 쿠키를 받지 못했습니다 — ROOM_KEY 를 확인하세요.")
    value = raw.split("room_session=", 1)[1].split(";", 1)[0]
    return value


# 브라우저 실행용 LD_LIBRARY_PATH 가 파이썬 SSL 을 막는 환경이 있어,
# 이미 받아 둔 세션 쿠키를 ROOM_COOKIE 로 넘기면 그것을 씁니다.
COOKIE = os.environ.get("ROOM_COOKIE") or session_cookie()


def new_context(browser, w, h):
    ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2)
    ctx.add_cookies([{"name": "room_session", "value": COOKIE, "url": BASE, "httpOnly": True, "secure": True, "sameSite": "Strict"}])
    return ctx


def measure(page):
    return page.evaluate(
        """() => ({
            title: document.title,
            vw: window.innerWidth,
            docW: document.documentElement.scrollWidth,
            bodyW: document.body.scrollWidth,
            hud: (document.querySelector('.brand small') || {}).textContent || '',
            sidebar: (document.querySelector('.brand b') || {}).textContent || '',
            rooms: Array.from(document.querySelectorAll('#roomList .room .rname')).map(e => e.textContent),
            roomDescs: Array.from(document.querySelectorAll('#roomList .room .rdesc')).map(e => e.textContent),
            gateHidden: (document.getElementById('gate') || {}).hidden,
            gateTitle: (document.querySelector('#gate h2') || {}).textContent || '',
        })"""
    )


def shot(page, name):
    path = os.path.join(OUT, name)
    page.screenshot(path=path)
    return path


with sync_playwright() as p:
    browser = p.chromium.launch()

    # 0) 잠금 확인 — 세션 없이 첫 화면을 열면 PIN 로그인 화면(401)
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
    page = ctx.new_page()
    resp = page.goto(BASE + "/", wait_until="networkidle")
    page.wait_for_timeout(800)
    gate = {
        "target": "pin-gate",
        "status": resp.status if resp else None,
        "hasPin": page.locator("#pin").count() > 0,
        "title": page.title(),
        "text": (page.locator(".card h1").inner_text() if page.locator(".card h1").count() else ""),
        "shot": shot(page, "pin-gate-390x844.png"),
    }
    results.append(gate)
    ctx.close()

    # 1) 첫 화면 — 데스크톱 / 모바일
    for label, w, h in (("desktop", 1280, 800), ("mobile", 390, 844)):
        ctx = new_context(browser, w, h)
        page = ctx.new_page()
        errors = []
        page.on("console", lambda m: errors.append("console:" + m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append("pageerror:" + str(e)))
        page.goto(BASE + "/", wait_until="networkidle")
        page.wait_for_timeout(1500)
        m = measure(page)
        m["errors"] = errors
        m["shot"] = shot(page, f"office-{label}-{w}x{h}.png")
        m["target"] = f"office-{label}"
        results.append(m)
        ctx.close()

    # 2) 회의실 — 세션 쿠키만 있고 저장된 키가 없을 때 바로 들어가는지
    ctx = new_context(browser, 1280, 800)
    page = ctx.new_page()
    errors = []
    page.on("console", lambda m: errors.append("console:" + m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append("pageerror:" + str(e)))
    page.goto(BASE + "/room", wait_until="networkidle")
    page.wait_for_timeout(1500)
    m = measure(page)
    m["errors"] = errors
    m["shot"] = shot(page, "room-gate-1280x800.png")
    m["target"] = "room-gate"
    results.append(m)
    ctx.close()

    # 3) 회의실 — 입장 후 (세션 쿠키로 바로 열림, 내부 비밀번호 창은 뜨지 않음)
    for label, w, h in (("desktop", 1280, 800), ("mobile", 390, 844)):
        ctx = new_context(browser, w, h)
        page = ctx.new_page()
        errors = []
        page.on("console", lambda m: errors.append("console:" + m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append("pageerror:" + str(e)))
        page.goto(BASE + "/room?room=general", wait_until="domcontentloaded")
        # 세션 쿠키가 있으면 바로 들어갑니다. 혹시 게이트가 뜨면 키로 입장합니다.
        try:
            page.wait_for_selector("#gate", state="hidden", timeout=8000)
        except Exception:  # noqa: BLE001
            page.fill("#gateInput", KEY)
            page.click("#gateBtn")
            page.wait_for_selector("#gate", state="hidden", timeout=20000)
        page.wait_for_timeout(2500)
        m = measure(page)
        m["errors"] = errors
        m["shot"] = shot(page, f"room-{label}-{w}x{h}.png")
        m["target"] = f"room-{label}"
        results.append(m)
        ctx.close()

    browser.close()

print(json.dumps({"base": BASE, "api_rooms": [(r["slug"], r["name"], r.get("message_count")) for r in api_rooms()],
                  "checks": results}, ensure_ascii=False, indent=2))
