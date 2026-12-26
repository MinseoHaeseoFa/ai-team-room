#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""코랩스페이스 PIN 입장 vNext — 라이브 실측 (ai-team-room-457.pages.dev, 로그인 전 화면만)

    PLAYWRIGHT_BROWSERS_PATH=/workspace/.pw-browsers \\
    LD_LIBRARY_PATH=/workspace/.syslibs/root/usr/lib/x86_64-linux-gnu:/workspace/.syslibs/root_asound2/usr/lib/x86_64-linux-gnu \\
    python3 tests/live-login-vnext-check.py

ROOM_PIN 없이도 되는 범위만 봅니다 — 입장 화면 HTML·테마 전환·오버플로·콘솔.
틀린 PIN 실패 화면은 /api/login 응답만 브라우저에서 401 로 흉내 냅니다(서버 실패 횟수 미소모).
  · 스크린샷 → evidence-login-vnext-live/ · 결과 → evidence-login-vnext-live/audit.json
"""
import json
import os
import sys
import urllib.request

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SITE = "https://ai-team-room-457.pages.dev"
OUT = os.path.join(ROOT, "evidence-login-vnext-live")
os.makedirs(OUT, exist_ok=True)

PASS, FAIL, REPORT = [], [], {"checks": []}


def check(cond, msg, detail=""):
    (PASS if cond else FAIL).append(msg)
    REPORT["checks"].append({"name": msg, "ok": bool(cond), "detail": "" if cond else str(detail)})
    print(("  ok   " if cond else "  FAIL ") + msg + ((" · " + str(detail)) if detail and not cond else ""))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def get(path):
    req = urllib.request.Request(SITE + path, headers={"user-agent": "Mozilla/5.0 live-login-vnext-check"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


MEASURE = r"""() => {
  const de = document.documentElement;
  const card = document.getElementById('card');
  const ring = document.getElementById('ringWrap');
  return {
    vw: de.clientWidth,
    overflowX: de.scrollWidth - de.clientWidth,
    theme: de.getAttribute('data-theme'),
    state: card.getAttribute('data-state'),
    p: getComputedStyle(ring).getPropertyValue('--p').trim(),
    boxes: document.querySelectorAll('#boxes .pin-box').length,
    dots: document.querySelectorAll('#boxes .pin-dot').length,
    caret: document.querySelectorAll('#boxes .pin-box.caret').length,
    more: (document.querySelector('#boxes .pin-more') || {}).textContent || '',
    err: (document.getElementById('msg') || {}).textContent || '',
    iris: !!document.querySelector('.iris'),
    lockLine: (document.getElementById('lockLine') || {}).textContent || '',
    hasPin: !!document.getElementById('pin'),
    padVisible: !!document.getElementById('pad') && getComputedStyle(document.getElementById('pad')).display !== 'none',
    card: (() => { const r = card.getBoundingClientRect(); return {w: Math.round(r.width), h: Math.round(r.height)}; })(),
  };
}"""


def main():
    st, body = get("/")
    check(st == 401, "GET / (세션 없이) → 401", st)
    for tok in ('id="pin"', "ring-wrap", "pin-boxes", "themeSw", 'id="pad"', "pathLength", "theme-sw"):
        check(tok in body, "라이브 입장 HTML 에 %s 포함" % tok)
    check("#A0673A" in body and "#F4D9B6" in body and "#FFF6E8" in body and "#3E2A1F" in body, "Desert Sand 램프 HEX 4종 포함")
    check(("<script src=" not in body) and ("stylesheet" not in body) and ("http://" not in body) and ("https://" not in body), "외부 의존성 없음(외부 스크립트·스타일시트·http 링크 0)")
    check("var slots = Math.min(BOX_MAX, Math.max(BOX_MIN, n));" in body and "Math.max(BOX_MIN, n + 1)" not in body,
          "라이브 입장 HTML — PIN 박스 0~4자리 4칸 고정(4자리에서 5칸 없음)")
    st2, body2 = get("/api/auth-status")
    try:
        auth = json.loads(body2)
    except Exception:  # noqa: BLE001
        auth = {}
    check(st2 == 200 and auth.get("ok") is True and auth.get("configured") is True, "GET /api/auth-status configured=true", (st2, auth))

    with sync_playwright() as p:
        b = p.chromium.launch()
        for (w, h) in ((390, 844), (1280, 800)):
            tag = "%dx%d" % (w, h)
            ctx = b.new_context(viewport={"width": w, "height": h}, device_scale_factor=2,
                                locale="ko-KR", timezone_id="Asia/Seoul")
            pg = ctx.new_page()
            errs = []
            pg.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
            pg.on("console", lambda m: errs.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
            pg.goto(SITE + "/?lock=1", wait_until="load")
            pg.wait_for_timeout(900)
            m0 = pg.evaluate(MEASURE)
            print("[%s] 라이브 입장 · 카드 %s · 테마 %s" % (tag, m0["card"], m0["theme"]))
            check(m0["hasPin"] and m0["padVisible"] and m0["boxes"] == 4, "%s PIN 입력칸·키패드·박스 4칸" % tag, (m0["hasPin"], m0["padVisible"], m0["boxes"]))
            check("창을 닫으면 다시 잠깁니다" in m0["lockLine"], "%s ?lock=1 잠금 안내" % tag, m0["lockLine"])
            check(m0["overflowX"] <= 0, "%s 가로 넘침 0" % tag, m0["overflowX"])
            check(m0["theme"] == "light", "%s 기본 라이트" % tag, m0["theme"])
            pg.screenshot(path=os.path.join(OUT, "colab-live-light-%s.png" % tag))

            # 4자리 완료 — 정확히 4칸 · 5번째 빈 칸·캐럿 없음 · 링 꽉 참 (라이브 수정 확인)
            for k in ("7", "3", "1", "9"):
                pg.click('#pad button[data-k="%s"]' % k)
            pg.wait_for_timeout(320)
            m4d = pg.evaluate(MEASURE)
            check(m4d["dots"] == 4 and m4d["boxes"] == 4, "%s 라이브 4자리 → 점 4 · 박스 정확히 4칸" % tag, (m4d["dots"], m4d["boxes"]))
            check(m4d["caret"] == 0 and m4d["more"] == "", "%s 라이브 4자리 → 5번째 빈 칸 없음(캐럿 0)" % tag, (m4d["caret"], m4d["more"]))
            check(abs(float(m4d["p"]) - 1) < 0.01, "%s 라이브 4자리 → 링 꽉 참" % tag, m4d["p"])
            if w == 390:
                pg.screenshot(path=os.path.join(OUT, "fix_colab_4digits_390_live.png"))
            pg.click('#pad button[data-k="5"]')
            pg.wait_for_timeout(140)
            m5d = pg.evaluate(MEASURE)
            check(m5d["dots"] == 5 and m5d["boxes"] == 5, "%s 라이브 5번째 입력 → 박스 5칸" % tag, (m5d["dots"], m5d["boxes"]))
            for _ in range(5):
                pg.click('#pad button[data-k="del"]')
            pg.wait_for_timeout(160)
            mbd = pg.evaluate(MEASURE)
            check(mbd["dots"] == 0 and mbd["boxes"] == 4, "%s 라이브 지우기 5번 → 0자리 · 4칸" % tag, (mbd["dots"], mbd["boxes"]))

            pg.click("#themeSw")
            pg.wait_for_timeout(950)
            m1 = pg.evaluate(MEASURE)
            check(m1["theme"] == "dark", "%s 다크 전환" % tag, m1["theme"])
            pg.click('#pad button[data-k="7"]')
            pg.click('#pad button[data-k="3"]')
            pg.wait_for_timeout(350)
            m1b = pg.evaluate(MEASURE)
            check(m1b["dots"] == 2 and abs(float(m1b["p"]) - 0.5) < 0.01, "%s 2자리 → 점 2 · 링 0.5" % tag, (m1b["dots"], m1b["p"]))
            pg.screenshot(path=os.path.join(OUT, "colab-live-dark-%s.png" % tag))
            pg.click("#themeSw")
            pg.wait_for_timeout(900)

            # 실패 화면 — /api/login 만 401 로 흉내(서버 실패 횟수 미소모)
            def mock401(route):
                route.fulfill(status=401, content_type="application/json",
                              body=json.dumps({"ok": False, "code": "pin_mismatch", "message": "PIN 이 맞지 않습니다."}, ensure_ascii=False))
            pg.route("**/api/login", mock401)
            pg.fill("#pin", "1111")
            pg.click('#pad button[data-k="ok"]')
            pg.wait_for_timeout(180)
            me = pg.evaluate(MEASURE)
            anim = pg.evaluate("getComputedStyle(document.getElementById('card')).animationName")
            pg.screenshot(path=os.path.join(OUT, "colab-live-error-%s.png" % tag))
            check("is-err" in (me["state"] or "") or me["state"] == "err", "%s 실패(모의 401) → err 상태·문구" % tag, (me["state"], me["err"]))
            check("맞지 않습니다" in me["err"], "%s 실패 안내 문구" % tag, me["err"])
            check(anim == "cpShake", "%s 실패 흔들림" % tag, anim)
            pg.unroute("**/api/login")
            check(not errs, "%s 콘솔·페이지 오류 0" % tag, errs[:3])
            ctx.close()
        b.close()

    REPORT["pass"] = len(PASS)
    REPORT["fail"] = len(FAIL)
    with open(os.path.join(OUT, "audit.json"), "w", encoding="utf-8") as f:
        json.dump(REPORT, f, ensure_ascii=False, indent=1)
    print("\n결과: %d 통과 · %d 실패" % (len(PASS), len(FAIL)))
    for f in FAIL:
        print("  실패:", f)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
