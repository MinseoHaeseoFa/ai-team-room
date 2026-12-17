#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
코랩스페이스 PIN 로그인 화면 — 사용자 입장 UI 실측 (2026-12-17)

    PLAYWRIGHT_BROWSERS_PATH=/workspace/.cache/ms-playwright python3 tests/login-page-ui-test.py

워커가 내보내는 로그인 화면 HTML 을 그대로 띄우고, /api/* 응답만 흉내 내어
390px 모바일에서 숫자 키패드·오류 문구·설정 안내·잠금 안내가 실제로 동작하는지 봅니다.
"""
import json
import os
import sys

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.environ.get("SHOT_DIR", os.path.join(ROOT, "..", "..", ".work", "pin-ui-shots"))
os.makedirs(OUT, exist_ok=True)

# 워커(_worker.js)의 LOGIN_PAGE_HTML 을 그대로 뽑아 씁니다 — 화면이 바뀌면 이 검사도 바로 따라갑니다.
def pad_html(lock=False, next_path="/", max_fails=5):
    src = open(os.path.join(ROOT, "_worker.js"), encoding="utf-8").read()
    key = "const LOGIN_PAGE_HTML = `"
    i = src.index(key) + len(key)
    j = src.index("`;", i)
    html = src[i:j]
    return (html.replace("__NEXT__", next_path)
                .replace("__MAX_FAILS__", str(max_fails))
                .replace("__LOCK__", "true" if lock else "false"))


HTML = pad_html()
LOCK_HTML = pad_html(lock=True, next_path="/room")

fails = []
oks = []


def check(cond, msg, detail=""):
    if cond:
        oks.append(msg)
    else:
        fails.append(msg + ((" — " + str(detail)) if detail else ""))


def settle(page):
    """location.replace() 로 새 문서가 열리는 중이면 끝날 때까지 기다립니다."""
    try:
        page.wait_for_load_state("load", timeout=4000)
    except Exception:  # noqa: BLE001
        pass
    page.wait_for_timeout(250)


def png(name):
    path = os.path.join(ROOT, "icons", name)
    with open(path, "rb") as f:
        return f.read()


ICON = png("icon-192.png")

state = {"status": {"ok": True, "configured": True, "authenticated": False, "locked": False, "retry_after": 0},
         "login": {"status": 200, "body": {"ok": True}},
         "docs": 0}


def handler(route):
    url = route.request.url
    path = "/" + url.split("://", 1)[1].split("/", 1)[1] if "://" in url else "/"
    path = path.split("?")[0]
    if path.startswith("/icons/"):
        route.fulfill(status=200, content_type="image/png", body=ICON)
        return
    if path == "/api/auth-status":
        route.fulfill(status=200, content_type="application/json", body=json.dumps(state["status"]))
        return
    if path == "/api/login":
        route.fulfill(status=state["login"]["status"], content_type="application/json",
                      body=json.dumps(state["login"]["body"], ensure_ascii=False))
        return
    if path == "/":
        state["docs"] += 1
        route.fulfill(status=401, content_type="text/html; charset=utf-8", body=HTML)
        return
    route.fulfill(status=404, body="")


with sync_playwright() as p:
    browser = p.chromium.launch()

    ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.route("**/*", handler)
    page.goto("http://colab.test/", wait_until="load")
    page.wait_for_timeout(400)

    # ── A. 기본 화면 ──
    check(page.locator("#pad").is_visible(), "기본: 숫자 키패드 보임")
    check(page.locator(".setup").is_hidden(), "기본: 설정 안내는 숨김")
    vw = page.evaluate("window.innerWidth")
    sw = page.evaluate("document.documentElement.scrollWidth")
    check(sw <= vw, "기본: 390px 가로 넘침 없음", f"{sw}>{vw}")
    page.screenshot(path=os.path.join(OUT, "login-390-default.png"))

    # 번호 키로 4자리 입력
    for d in "7319":
        page.click(f'#pad button[data-k="{d}"]')
    val = page.input_value("#pin")
    check(val == "7319", "키패드로 4자리 입력", val)
    check(page.evaluate("getComputedStyle(document.getElementById('pin')).webkitTextSecurity") in ("disc", "circle"),
          "PIN 입력값이 화면에 글자로 보이지 않음(마스킹)")

    # 지우기
    page.click('#pad button[data-k="del"]')
    check(page.input_value("#pin") == "731", "지우기 버튼", page.input_value("#pin"))

    # ── B. 맞는 PIN → 입장 (문서 두 번째 요청 = 다시 열림) ──
    state["login"] = {"status": 200, "body": {"ok": True}}
    before = state["docs"]
    page.click('#pad button[data-k="ok"]')
    page.wait_for_timeout(500)
    check(state["docs"] > before, "맞는 PIN → 입장 후 첫 화면으로 이동", state["docs"])
    settle(page)

    # ── C. 틀린 PIN ──
    page.goto("http://colab.test/", wait_until="load")
    page.wait_for_timeout(300)
    state["login"] = {"status": 401, "body": {"ok": False, "code": "pin_mismatch", "message": "PIN 이 맞지 않습니다."}}
    page.fill("#pin", "1111")
    page.click('#pad button[data-k="ok"]')
    page.wait_for_timeout(400)
    msg = page.inner_text("#msg")
    check("맞지 않습니다" in msg, "틀린 PIN: 안내 문구", msg)
    check(page.input_value("#pin") == "", "틀린 PIN: 입력값 자동 비움")
    page.click('#pad button[data-k="1"]')
    page.click('#pad button[data-k="2"]')
    page.click('#pad button[data-k="3"]')
    page.click('#pad button[data-k="4"]')
    page.click('#pad button[data-k="ok"]')
    page.wait_for_timeout(300)
    page.click('#pad button[data-k="1"]')
    page.click('#pad button[data-k="2"]')
    page.click('#pad button[data-k="3"]')
    page.click('#pad button[data-k="4"]')
    page.click('#pad button[data-k="ok"]')
    page.wait_for_timeout(300)
    msg = page.inner_text("#msg")
    check("(3/5)" in msg, "틀린 PIN 3회째: 남은 횟수 안내", msg)
    page.screenshot(path=os.path.join(OUT, "login-390-wrong.png"))

    # ── D. 잠금(429) ──
    state["login"] = {"status": 429,
                      "body": {"ok": False, "code": "rate_limited",
                               "message": "PIN 을 5회 틀렸습니다. 15분 뒤에 다시 시도해 주세요.", "retry_after": 900}}
    page.click('#pad button[data-k="5"]')
    page.click('#pad button[data-k="ok"]')
    page.wait_for_timeout(400)
    msg = page.inner_text("#msg")
    check("15분 뒤에" in msg, "잠금(429): 남은 시간 안내", msg)
    page.screenshot(path=os.path.join(OUT, "login-390-locked.png"))

    # ── E. 화면을 열 때 이미 잠겨 있음 ──
    state["status"] = {"ok": True, "configured": True, "authenticated": False, "locked": True, "retry_after": 720, "max_fails": 5}
    page.goto("http://colab.test/", wait_until="load")
    page.wait_for_timeout(400)
    msg = page.inner_text("#msg")
    check("12분" in msg or "분 뒤에" in msg, "처음부터 잠긴 경우 안내", msg)

    # ── F. PIN 미설정 → 설정 안내로 바뀜 ──
    state["status"] = {"ok": True, "configured": False, "authenticated": False, "locked": False, "retry_after": 0}
    page.goto("http://colab.test/", wait_until="load")
    page.wait_for_timeout(400)
    check(page.locator(".setup").is_visible(), "PIN 미설정: 설정 안내 표시")
    check(page.locator("#pad").is_hidden(), "PIN 미설정: 키패드 숨김")
    check("ROOM_PIN" in page.inner_text(".setup"), "PIN 미설정: ROOM_PIN 변수 이름 안내")
    check("ai-team-room-457" in page.inner_text(".setup"), "PIN 미설정: 프로젝트 이름 안내")
    page.screenshot(path=os.path.join(OUT, "login-390-setup.png"))

    # ── G. 이미 로그인됨 → 바로 들어감 ──
    state["status"] = {"ok": True, "configured": True, "authenticated": True, "locked": False, "retry_after": 0}
    before = state["docs"]
    page.goto("http://colab.test/", wait_until="load")
    page.wait_for_timeout(600)
    check(state["docs"] > before, "이미 로그인됨: 바로 첫 화면으로")
    settle(page)

    # ── H. 실제 키보드 입력 + Enter ──
    state["status"] = {"ok": True, "configured": True, "authenticated": False, "locked": False, "retry_after": 0}
    state["login"] = {"status": 200, "body": {"ok": True}}
    page.goto("http://colab.test/", wait_until="load")
    page.wait_for_timeout(300)
    before = state["docs"]
    page.fill("#pin", "7319")
    page.press("#pin", "Enter")
    page.wait_for_timeout(500)
    check(state["docs"] > before, "키보드 Enter 로도 입장")
    settle(page)

    check(not [e for e in errors if "ERR_FAILED" not in e and "Failed to load resource" not in e],
          "콘솔·페이지 오류 0건", errors[:3])

    # ── I. 창 잠금 화면(?lock=1) — 쿠키 세션이 살아 있어도 PIN 부터 ──
    ctx2 = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
    page2 = ctx2.new_page()
    errors2 = []
    page2.on("pageerror", lambda e: errors2.append(str(e)))
    lock_state = {"docs": 0}

    def lock_handler(route):
        url = route.request.url
        path = "/" + url.split("://", 1)[1].split("/", 1)[1] if "://" in url else "/"
        path = path.split("?")[0]
        if path.startswith("/icons/"):
            route.fulfill(status=200, content_type="image/png", body=ICON)
            return
        if path == "/api/auth-status":
            # 쿠키 세션은 살아 있음(authenticated=true) — 그래도 잠금 화면은 넘어가면 안 됩니다.
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps({"ok": True, "configured": True, "authenticated": True,
                                           "locked": False, "retry_after": 0}))
            return
        if path == "/api/login":
            route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True}))
            return
        if path == "/":
            lock_state["docs"] += 1
            route.fulfill(status=401, content_type="text/html; charset=utf-8", body=LOCK_HTML)
            return
        route.fulfill(status=404, body="")

    page2.route("**/*", lock_handler)
    page2.goto("http://colab.test/?lock=1&next=%2Froom", wait_until="load")
    page2.wait_for_timeout(800)
    check(page2.locator("#pad").is_visible(), "잠금 화면: 숫자 키패드 보임")
    line = page2.inner_text("#lockLine")
    check("창을 닫으면 다시 잠깁니다" in line, "잠금 화면: '창을 닫으면 다시 잠깁니다' 안내", line)
    check(lock_state["docs"] == 1, "잠금 화면: 로그인된 세션이어도 자동 통과 없음", lock_state["docs"])
    check("lock=1" in page2.url, "잠금 화면: 주소 유지(넘어가지 않음)", page2.url)
    page2.screenshot(path=os.path.join(OUT, "login-390-lock.png"))

    # PIN 을 넣으면 이 창을 '해제'로 표시하고 원래 가려던 곳(/room)으로 갑니다.
    page2.fill("#pin", "7319")
    page2.click('#pad button[data-k="ok"]')
    page2.wait_for_timeout(800)
    flag = page2.evaluate("() => { try { return sessionStorage.getItem('colab_unlocked'); } catch (e) { return 'ERR'; } }")
    check(flag == "1", "PIN 성공: 이 창에 colab_unlocked=1 표시", flag)
    check(page2.url.startswith("http://colab.test/room"), "PIN 성공: next(/room)로 이동", page2.url)
    check(not errors2, "잠금 화면: 콘솔·페이지 오류 0건", errors2[:3])
    ctx2.close()

    ctx.close()
    browser.close()

print("── 코랩스페이스 PIN 로그인 화면 · UI 실측 ──")
for o in oks:
    print("  OK   " + o)
for f in fails:
    print("  FAIL " + f)
print("\n스크린샷: " + os.path.abspath(OUT))
print("통과 %d · 실패 %d" % (len(oks), len(fails)))
sys.exit(1 if fails else 0)
