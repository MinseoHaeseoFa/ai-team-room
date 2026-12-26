#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
코랩스페이스 PIN 입장 vNext 실측 + 대표 스크린샷 (2026-12-26)

    PLAYWRIGHT_BROWSERS_PATH=/workspace/.pw-browsers \\
    LD_LIBRARY_PATH=/workspace/.syslibs/root/usr/lib/x86_64-linux-gnu:/workspace/.syslibs/root_asound2/usr/lib/x86_64-linux-gnu \\
    python3 tests/login-page-vnext-shots.py

워커(_worker.js)의 LOGIN_PAGE_HTML 을 그대로 띄우고 /api/* 만 흉내 내어 확인합니다.
  · 라이트/다크(아이리스 와이프 · localStorage 유지) · 자리별 박스(0~4자리 4칸 고정 · 5자리부터 6칸까지) · 원형 진행 링
  · 실패 shake · 성공 체크 글로우 · 429/잠금 카운트다운 링(감소 → 해제) · prefers-reduced-motion
  · 390×844 · 1280×800 가로 넘침 0 · 콘솔 오류 0
  · 스크린샷 → work/dashboard-design-study/redesign-shots/colab-login-*.png
  · 결과 기록 → evidence-login-vnext/measure.json
"""
import json
import os
import sys

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "..", "dashboard-design-study", "redesign-shots")
os.makedirs(OUT, exist_ok=True)
EV = os.path.join(ROOT, "evidence-login-vnext")
os.makedirs(EV, exist_ok=True)

PASS, FAIL, REPORT = [], [], {"checks": []}


def check(cond, msg, detail=""):
    (PASS if cond else FAIL).append(msg)
    REPORT["checks"].append({"name": msg, "ok": bool(cond), "detail": "" if cond else str(detail)})
    print(("  ok   " if cond else "  FAIL ") + msg + ((" · " + str(detail)) if detail and not cond else ""))


def page_html(lock=False, next_path="/", max_fails=5):
    src = open(os.path.join(ROOT, "_worker.js"), encoding="utf-8").read()
    key = "const LOGIN_PAGE_HTML = `"
    i = src.index(key) + len(key)
    j = src.index("`;", i)
    html = src[i:j]
    return (html.replace("__NEXT__", next_path)
                .replace("__MAX_FAILS__", str(max_fails))
                .replace("__LOCK__", "true" if lock else "false"))


HTML = page_html()
ICON = open(os.path.join(ROOT, "icons", "icon-192.png"), "rb").read()

STATE = {
    "status": {"ok": True, "configured": True, "authenticated": False, "locked": False, "retry_after": 0},
    "login": {"status": 200, "body": {"ok": True}},
    "docs": 0,
}


def make_handler():
    def handler(route):
        url = route.request.url
        path = "/" + url.split("://", 1)[1].split("/", 1)[1] if "://" in url else "/"
        path = path.split("?")[0]
        if path.startswith("/icons/"):
            route.fulfill(status=200, content_type="image/png", body=ICON)
            return
        if path == "/api/auth-status":
            route.fulfill(status=200, content_type="application/json", body=json.dumps(STATE["status"]))
            return
        if path == "/api/login":
            route.fulfill(status=STATE["login"]["status"], content_type="application/json",
                          body=json.dumps(STATE["login"]["body"], ensure_ascii=False))
            return
        if path == "/":
            STATE["docs"] += 1
            route.fulfill(status=401, content_type="text/html; charset=utf-8", body=HTML)
            return
        route.fulfill(status=404, body="")
    return handler


MEASURE = r"""() => {
  const de = document.documentElement;
  const card = document.getElementById('card');
  const ring = document.getElementById('ringWrap');
  const boxes = [...document.querySelectorAll('#boxes .pin-box')];
  const lc = document.getElementById('lockCount');
  const sw = document.getElementById('themeSw');
  const r = sw.getBoundingClientRect();
  const c = card.getBoundingClientRect();
  const kb = document.getElementById('pin').getBoundingClientRect();
  return {
    vw: de.clientWidth, vh: de.clientHeight,
    overflowX: de.scrollWidth - de.clientWidth,
    docH: de.scrollHeight,
    theme: de.getAttribute('data-theme'),
    state: card.getAttribute('data-state'),
    cls: card.className,
    p: getComputedStyle(ring).getPropertyValue('--p').trim(),
    dots: document.querySelectorAll('#boxes .pin-dot').length,
    boxes: boxes.length,
    caret: document.querySelectorAll('#boxes .pin-box.caret').length,
    more: (document.querySelector('#boxes .pin-more') || {}).textContent || '',
    ph: (document.querySelector('#boxes .pin-ph') || {}).textContent || '',
    err: (document.getElementById('msg') || {}).textContent || '',
    errCls: (document.getElementById('msg') || {}).className || '',
    value: document.getElementById('pin').value,
    inputDisabled: document.getElementById('pin').disabled,
    padDisabled: document.querySelectorAll('#pad button:disabled').length,
    lockCount: lc.hidden ? '' : lc.textContent,
    lockHidden: lc.hidden,
    aria: sw.getAttribute('aria-checked'),
    iris: !!document.querySelector('.iris'),
    checkShown: (() => { const el = document.querySelector('.logo-box .ok-check'); return !!el && getComputedStyle(el).display !== 'none'; })(),
    logoShown: (() => { const el = document.querySelector('.logo-box .logo'); return !!el && getComputedStyle(el).display !== 'none'; })(),
    sw: {w: Math.round(r.width), h: Math.round(r.height)},
    card: {w: Math.round(c.width), h: Math.round(c.height), top: Math.round(c.top), bottom: Math.round(c.bottom)},
    pinField: {w: Math.round(kb.width), h: Math.round(kb.height)},
    tss: getComputedStyle(document.getElementById('pin')).webkitTextSecurity,
  };
}"""

HOLD_REPLACE = r"""
window.__hold = false;
(function () {
  var st = window.setTimeout;
  window.setTimeout = function (fn, ms) {
    if (window.__hold && ms === 280) return 0;
    return st.apply(window, arguments);
  };
})();
"""


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for (w, h) in ((390, 844), (1280, 800)):
            tag = "%dx%d" % (w, h)
            STATE["status"] = {"ok": True, "configured": True, "authenticated": False, "locked": False, "retry_after": 0}
            STATE["login"] = {"status": 200, "body": {"ok": True}}
            ctx = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2,
                                      locale="ko-KR", timezone_id="Asia/Seoul")
            pg = ctx.new_page()
            errs = []
            pg.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
            pg.on("console", lambda m: errs.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
            pg.route("**/*", make_handler())
            pg.goto("http://colab.test/", wait_until="load")
            pg.wait_for_timeout(400)

            m0 = pg.evaluate(MEASURE)
            print("[%s] 기본 · 카드 %s" % (tag, m0["card"]))
            check(m0["overflowX"] <= 0, "%s 가로 넘침 0" % tag, m0["overflowX"])
            check(m0["boxes"] == 4 and m0["ph"] == "PIN", "%s 첫 화면 자리 박스 4칸 + PIN 안내" % tag, (m0["boxes"], m0["ph"]))
            check(float(m0["p"] or 0) == 0, "%s 입력 전 링 0" % tag, m0["p"])
            check(m0["sw"]["h"] >= 44 and m0["sw"]["w"] >= 44, "%s 테마 스위치 터치 44px" % tag, m0["sw"])
            check(m0["tss"] in ("disc", "circle"), "%s PIN 마스킹(text-security)" % tag, m0["tss"])
            check(m0["theme"] == "light", "%s 기본 라이트" % tag, m0["theme"])
            pg.screenshot(path=os.path.join(OUT, "colab-login-light-%s.png" % tag))

            # 입력 중 — 3자리 → 점 3 · 링 0.75
            for d in "731":
                pg.click('#pad button[data-k="%s"]' % d)
            pg.wait_for_timeout(320)
            m1 = pg.evaluate(MEASURE)
            check(m1["dots"] == 3 and m1["boxes"] == 4, "%s 3자리 → 점 3 · 박스 4칸" % tag, (m1["dots"], m1["boxes"]))
            check(abs(float(m1["p"]) - 0.75) < 0.01, "%s 링 0.75" % tag, m1["p"])
            pg.screenshot(path=os.path.join(OUT, "colab-login-typing-%s.png" % tag))

            # 4자리 완료 — 정확히 4칸 · 5번째 빈 칸·캐럿 없음 · 링 꽉 참 (vNext 수정)
            pg.click('#pad button[data-k="3"]')
            pg.wait_for_timeout(320)
            m4d = pg.evaluate(MEASURE)
            check(m4d["dots"] == 4 and m4d["boxes"] == 4, "%s 4자리 → 점 4 · 박스 정확히 4칸" % tag, (m4d["dots"], m4d["boxes"]))
            check(m4d["caret"] == 0 and m4d["more"] == "", "%s 4자리 → 5번째 빈 칸 없음(캐럿 0)" % tag, (m4d["caret"], m4d["more"]))
            check(abs(float(m4d["p"]) - 1) < 0.01, "%s 4자리 → 링 꽉 참" % tag, m4d["p"])
            if w == 390:
                pg.screenshot(path=os.path.join(OUT, "fix_colab_4digits_390.png"))
            # 5번째부터는 실제 입력한 만큼만 확장 · 7자리부터 +N
            pg.click('#pad button[data-k="5"]')
            pg.wait_for_timeout(120)
            m5d = pg.evaluate(MEASURE)
            check(m5d["dots"] == 5 and m5d["boxes"] == 5, "%s 5번째 입력 → 박스 5칸" % tag, (m5d["dots"], m5d["boxes"]))
            pg.click('#pad button[data-k="7"]')
            pg.wait_for_timeout(120)
            m6d = pg.evaluate(MEASURE)
            check(m6d["dots"] == 6 and m6d["boxes"] == 6, "%s 6번째 입력 → 박스 6칸" % tag, (m6d["dots"], m6d["boxes"]))
            pg.click('#pad button[data-k="9"]')
            pg.wait_for_timeout(120)
            m7d = pg.evaluate(MEASURE)
            check(m7d["boxes"] == 6 and m7d["more"] == "+1", "%s 7번째 입력 → 6칸 + +1 배지" % tag, (m7d["boxes"], m7d["more"]))
            for _ in range(4):
                pg.click('#pad button[data-k="del"]')
            pg.wait_for_timeout(160)
            mbd = pg.evaluate(MEASURE)
            check(mbd["dots"] == 3 and mbd["boxes"] == 4, "%s 지우기 4번 → 다시 3자리 · 4칸" % tag, (mbd["dots"], mbd["boxes"]))

            # 다크 — 아이리스 와이프
            pg.click("#themeSw")
            pg.wait_for_timeout(120)
            mid = pg.evaluate(MEASURE)
            pg.wait_for_timeout(820)
            m2 = pg.evaluate(MEASURE)
            check(mid["iris"] or m2["iris"], "%s 토글 중 .iris 보임" % tag, mid["iris"])
            check(m2["theme"] == "dark" and m2["aria"] == "true", "%s 다크 전환" % tag, (m2["theme"], m2["aria"]))
            check(not m2["iris"], "%s 와이프 뒤 .iris 정리" % tag)
            # 새로고침해도 다크 유지(localStorage)
            pg.reload(wait_until="load")
            pg.wait_for_timeout(400)
            m2r = pg.evaluate(MEASURE)
            check(m2r["theme"] == "dark", "%s 다크 선택 새로고침 유지" % tag, m2r["theme"])
            for d in "739":
                pg.click('#pad button[data-k="%s"]' % d)
            pg.wait_for_timeout(320)
            pg.screenshot(path=os.path.join(OUT, "colab-login-dark-%s.png" % tag))
            check(pg.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth") <= 0,
                  "%s 다크 가로 넘침 0" % tag)

            # 라이트로 되돌림
            pg.click("#themeSw")
            pg.wait_for_timeout(900)
            check(pg.evaluate(MEASURE)["theme"] == "light", "%s 라이트 복귀" % tag)

            # 실패 — shake + 문구 + 자동 비움 + 1.1초 뒤 idle
            STATE["login"] = {"status": 401, "body": {"ok": False, "code": "pin_mismatch", "message": "PIN 이 맞지 않습니다."}}
            pg.fill("#pin", "1111")
            pg.click('#pad button[data-k="ok"]')
            pg.wait_for_timeout(140)
            me = pg.evaluate(MEASURE)
            anim = pg.evaluate("getComputedStyle(document.getElementById('card')).animationName")
            pg.screenshot(path=os.path.join(OUT, "colab-login-error-%s.png" % tag))
            check("is-err" in me["cls"] and me["value"] == "" and "맞지 않습니다" in me["err"],
                  "%s 실패 → is-err · 입력 비움 · 안내 문구" % tag, (me["cls"], me["err"]))
            check(anim == "cpShake", "%s 실패 → 흔들림 애니메이션" % tag, anim)
            check(abs(float(me["p"]) - 1) < 0.01, "%s 실패 → 링 꽉 참" % tag, me["p"])
            pg.wait_for_timeout(1250)
            mr = pg.evaluate(MEASURE)
            check(mr["state"] == "idle" and float(mr["p"] or 0) == 0, "%s 1.1초 뒤 idle 복귀" % tag, (mr["state"], mr["p"]))

            # 성공 — 체크 마크 + 글로우 (리다이렉트는 280ms 홀드로 붙잡고 촬영)
            pg.evaluate("window.__hold = true")
            pg.evaluate("window.__origSetTimeout = window.setTimeout; window.setTimeout = (function(st){ return function(fn, ms){ if (ms === 280) return 0; return st(fn, ms); }; })(window.setTimeout);")
            STATE["login"] = {"status": 200, "body": {"ok": True}}
            for d in "9191":
                pg.click('#pad button[data-k="%s"]' % d)
            pg.click('#pad button[data-k="ok"]')
            pg.wait_for_selector(".card.is-ok", timeout=2000)
            pg.wait_for_timeout(60)
            mo = pg.evaluate(MEASURE)
            pg.screenshot(path=os.path.join(OUT, "colab-login-ok-%s.png" % tag))
            check("is-ok" in mo["cls"] and mo["checkShown"] and not mo["logoShown"], "%s 성공 → 체크 마크 표시" % tag, (mo["cls"], mo["checkShown"]))
            check("들어가는 중" in mo["err"], "%s 성공 → 안내 문구" % tag, mo["err"])
            check(pg.evaluate("sessionStorage.getItem('colab_unlocked')") == "1", "%s 성공 → colab_unlocked=1" % tag)
            check(not errs, "%s 콘솔·페이지 오류 0" % tag, errs[:2])
            ctx.close()

            # ── 잠금 카운트다운 링 (429 · 3초) ──
            STATE["status"] = {"ok": True, "configured": True, "authenticated": False, "locked": False, "retry_after": 0}
            STATE["login"] = {"status": 429, "body": {"ok": False, "code": "rate_limited",
                                                      "message": "PIN 을 5회 틀렸습니다. 1분 뒤에 다시 시도해 주세요.", "retry_after": 3}}
            ctx2 = browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=2,
                                       locale="ko-KR", timezone_id="Asia/Seoul")
            pg2 = ctx2.new_page()
            errs2 = []
            pg2.on("pageerror", lambda e: errs2.append("pageerror: " + str(e)))
            pg2.on("console", lambda m: errs2.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
            pg2.route("**/*", make_handler())
            pg2.goto("http://colab.test/", wait_until="load")
            pg2.wait_for_timeout(350)
            pg2.fill("#pin", "1234")
            pg2.click('#pad button[data-k="ok"]')
            pg2.wait_for_timeout(420)
            ml = pg2.evaluate(MEASURE)
            pg2.screenshot(path=os.path.join(OUT, "colab-login-locked-%s.png" % tag))
            check("is-locked" in ml["cls"] and not ml["lockHidden"], "%s 429 → 잠금 카운트다운 링" % tag, ml["cls"])
            check(ml["lockCount"] in ("0:03", "0:02", "0:01") and ml["padDisabled"] == 12 and ml["inputDisabled"],
                  "%s 잠금 중 mm:ss · 패드 비활성" % tag, (ml["lockCount"], ml["padDisabled"]))
            check(0 < float(ml["p"]) <= 1.01, "%s 잠금 링 진행 값" % tag, ml["p"])
            p_first = float(ml["p"])
            pg2.wait_for_timeout(900)
            ml2 = pg2.evaluate(MEASURE)
            check(float(ml2["p"]) < p_first, "%s 카운트다운 링 감소" % tag, (p_first, ml2["p"]))
            pg2.wait_for_timeout(2300)
            mu = pg2.evaluate(MEASURE)
            check("is-locked" not in mu["cls"] and mu["padDisabled"] == 0 and not mu["inputDisabled"] and mu["lockHidden"],
                  "%s 카운트다운 끝 → 잠금 해제·입력 복구" % tag, (mu["cls"], mu["padDisabled"]))
            check("다시 시도" in mu["err"], "%s 해제 안내 문구" % tag, mu["err"])
            check(not errs2, "%s 잠금 흐름 콘솔 오류 0" % tag, errs2[:2])
            ctx2.close()

        # ── reduced-motion · 잠금 화면(?lock=1) · PC 1280 확인 ──
        ctx3 = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                                   locale="ko-KR", timezone_id="Asia/Seoul", reduced_motion="reduce")
        pg3 = ctx3.new_page()
        STATE["status"] = {"ok": True, "configured": True, "authenticated": False, "locked": False, "retry_after": 0}
        STATE["login"] = {"status": 401, "body": {"ok": False, "code": "pin_mismatch", "message": "PIN 이 맞지 않습니다."}}
        pg3.route("**/*", make_handler())
        pg3.goto("http://colab.test/", wait_until="load")
        pg3.wait_for_timeout(350)
        pg3.click("#themeSw")
        pg3.wait_for_timeout(60)
        rm = pg3.evaluate(MEASURE)
        check(rm["theme"] == "dark" and not rm["iris"], "reduced-motion: 와이프 없이 즉시 다크", (rm["theme"], rm["iris"]))
        pg3.fill("#pin", "1111")
        pg3.click('#pad button[data-k="ok"]')
        pg3.wait_for_timeout(120)
        anim = pg3.evaluate("getComputedStyle(document.getElementById('card')).animationName")
        check(anim == "none", "reduced-motion: shake 꺼짐", anim)
        ctx3.close()

        # ?lock=1 — 창 닫으면 다시 잠김 안내
        lock_html = page_html(lock=True, next_path="/room")
        ctx4 = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
        pg4 = ctx4.new_page()
        def lock_route(route):
            url = route.request.url
            path = "/" + url.split("://", 1)[1].split("/", 1)[1] if "://" in url else "/"
            path = path.split("?")[0]
            if path.startswith("/icons/"):
                route.fulfill(status=200, content_type="image/png", body=ICON)
                return
            if path == "/api/auth-status":
                route.fulfill(status=200, content_type="application/json",
                              body=json.dumps({"ok": True, "configured": True, "authenticated": True, "locked": False, "retry_after": 0}))
                return
            route.fulfill(status=401, content_type="text/html; charset=utf-8", body=lock_html)
        pg4.route("**/*", lock_route)
        pg4.goto("http://colab.test/?lock=1&next=%2Froom", wait_until="load")
        pg4.wait_for_timeout(500)
        check("창을 닫으면 다시 잠깁니다" in pg4.inner_text("#lockLine"), "?lock=1 → '창을 닫으면 다시 잠깁니다' 안내")
        ctx4.close()
        browser.close()

    REPORT["pass"] = len(PASS)
    REPORT["fail"] = len(FAIL)
    with open(os.path.join(EV, "measure.json"), "w", encoding="utf-8") as f:
        json.dump(REPORT, f, ensure_ascii=False, indent=1)

    print("\n결과: %d 통과 · %d 실패" % (len(PASS), len(FAIL)))
    for f in FAIL:
        print("  실패:", f)
    print("스크린샷:", os.path.abspath(OUT))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
