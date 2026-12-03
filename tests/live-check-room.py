#!/usr/bin/env python3
"""코랩스페이스 · 회의실 라이브 실측 (2026-12-03 방 재편)

    PLAYWRIGHT_BROWSERS_PATH=/workspace/.cache/ms-playwright python3 tests/live-check-room.py

- 첫 화면 '/' : 제목·HUD 부제 확인, 1280×800 / 390×844
- 회의실 '/room' : 게이트 문구, 방 3개, 사이드바 타이틀, 1280×800 / 390×844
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
    req = urllib.request.Request(
        BASE + "/api/rooms",
        headers={"Authorization": "Bearer " + KEY, "User-Agent": "ai-team-room-agent/1.0"},
    )
    return json.load(urllib.request.urlopen(req, timeout=20))["rooms"]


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

    # 1) 첫 화면 — 데스크톱 / 모바일
    for label, w, h in (("desktop", 1280, 800), ("mobile", 390, 844)):
        ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2)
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

    # 2) 회의실 — 게이트(비밀번호 없이)
    ctx = browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=2)
    page = ctx.new_page()
    errors = []
    page.on("console", lambda m: errors.append("console:" + m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append("pageerror:" + str(e)))
    page.goto(BASE + "/room", wait_until="networkidle")
    page.wait_for_timeout(1200)
    m = measure(page)
    m["errors"] = errors
    m["shot"] = shot(page, "room-gate-1280x800.png")
    m["target"] = "room-gate"
    results.append(m)
    ctx.close()

    # 3) 회의실 — 입장 후
    for label, w, h in (("desktop", 1280, 800), ("mobile", 390, 844)):
        ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2)
        page = ctx.new_page()
        errors = []
        page.on("console", lambda m: errors.append("console:" + m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append("pageerror:" + str(e)))
        page.goto(BASE + "/room?room=general", wait_until="domcontentloaded")
        # 게이트에 키 입력 (화면에 값이 남지 않도록 입력 후 바로 입장)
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
