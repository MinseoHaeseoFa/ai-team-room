#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
코랩스페이스 홈 화면 앱(PWA) — 라이브 브라우저 실측 (2026-12-17)

    ROOM_COOKIE=<세션 쿠키> python3 tests/pwa-live-browser-check.py

세션 쿠키를 심은 실제 크롬에서
  · manifest 링크·파싱 결과(start_url·display·아이콘)와 아이콘 실제 로딩
  · 서비스 워커 등록·활성화·scope
  · 네트워크 우선 캐시에 /api/* 가 들어가지 않는지
  · 안드로이드 크롬의 설치 후보 이벤트(beforeinstallprompt) 발생 여부(정보)
를 확인합니다.
"""
import json
import os
import sys

from playwright.sync_api import sync_playwright

BASE = os.environ.get("ROOM_BASE", "https://ai-team-room-457.pages.dev")
COOKIE = os.environ.get("ROOM_COOKIE", "")
OUT = os.environ.get("SHOT_DIR", "/workspace/.work/pwa-shots")
os.makedirs(OUT, exist_ok=True)

fails = []
oks = []


def check(cond, msg, detail=""):
    (oks if cond else fails).append(msg + ("" if cond else (" — " + str(detail) if detail else "")))


if not COOKIE:
    print("ROOM_COOKIE 가 필요합니다(세션 쿠키).")
    sys.exit(2)

with sync_playwright() as p:
    browser = p.chromium.launch()
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
    ctx.add_cookies([{"name": "room_session", "value": COOKIE, "url": BASE, "httpOnly": True,
                      "secure": True, "sameSite": "Strict"}])
    # 2026-12-17 창 잠금 통일: 새 창은 sessionStorage 표시가 없으면 `?lock=1` 로 PIN 화면을 다시 띄웁니다.
    # 이 검사는 "PIN 을 마친 창"을 흉내 내려고 표시를 먼저 심습니다(화면 자체를 보는 검사).
    ctx.add_init_script("try { sessionStorage.setItem('colab_unlocked', '1'); } catch (e) {}")
    page = ctx.new_page()
    page.add_init_script("window.__bip = false; window.addEventListener('beforeinstallprompt', function(){ window.__bip = true; });")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    resp = page.goto(BASE + "/", wait_until="load")
    check(resp is not None and resp.status == 200, "세션으로 첫 화면 200", resp.status if resp else None)
    page.wait_for_timeout(1200)

    # manifest 링크·파싱
    man = page.evaluate(
        """async () => {
            const link = document.querySelector('link[rel="manifest"]');
            if (!link) return { found: false };
            const res = await fetch(link.href, { cache: 'no-store' });
            const text = await res.text();
            let json = null;
            try { json = JSON.parse(text); } catch (e) {}
            return { found: true, href: link.href, status: res.status,
                     contentType: res.headers.get('content-type'), json: json };
        }"""
    )
    check(man.get("found") is True, "첫 화면에 <link rel=manifest> 있음", man)
    check(man.get("status") == 200, "manifest 응답 200", man.get("status"))
    check((man.get("contentType") or "").startswith("application/manifest+json"),
          "manifest Content-Type", man.get("contentType"))
    m = man.get("json") or {}
    check(m.get("name") == "코랩스페이스" and m.get("short_name") == "코랩스페이스", "manifest 이름", m.get("name"))
    check(m.get("start_url") == "/" and m.get("scope") == "/" and m.get("display") == "standalone",
          "manifest start_url·scope·display", [m.get("start_url"), m.get("scope"), m.get("display")])
    sizes = {(i.get("sizes"), i.get("purpose", "any")) for i in m.get("icons", [])}
    check(("192x192", "any") in sizes and ("512x512", "any") in sizes and ("512x512", "maskable") in sizes,
          "manifest 아이콘 192/512 any+maskable", sorted(sizes))

    # 아이콘이 실제로 그려지는지
    icons = page.evaluate(
        """async (list) => {
            const out = [];
            for (const src of list) {
                const img = new Image();
                const done = new Promise((r) => { img.onload = () => r(true); img.onerror = () => r(false); });
                img.src = src;
                const ok = await done;
                out.push({ src: src, ok: ok, w: img.naturalWidth, h: img.naturalHeight });
            }
            return out;
        }""",
        [i.get("src") for i in m.get("icons", [])] + ["/icons/apple-touch-icon-180.png"],
    )
    bad_icons = [i for i in icons if not i["ok"] or i["w"] == 0]
    check(not bad_icons, "아이콘 파일이 브라우저에서 실제로 열림", bad_icons)

    # 서비스 워커
    sw = page.evaluate(
        """async () => {
            if (!('serviceWorker' in navigator)) return { supported: false };
            const reg = await navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch((e) => e);
            if (reg instanceof Error) return { supported: true, error: String(reg) };
            await navigator.serviceWorker.ready;
            const r = await navigator.serviceWorker.getRegistration();
            const keys = await caches.keys();
            const cache = keys.length ? await caches.open(keys[0]) : null;
            const reqs = cache ? (await cache.keys()).map((q) => new URL(q.url).pathname) : [];
            return {
                supported: true,
                scope: r ? r.scope : '',
                active: !!(r && r.active),
                controller: !!navigator.serviceWorker.controller,
                caches: keys,
                cachedPaths: reqs.slice(0, 30),
                apiCached: reqs.filter((x) => x.indexOf('/api') === 0),
            };
        }"""
    )
    check(sw.get("supported") is True and not sw.get("error"), "서비스 워커 지원·등록", sw.get("error"))
    check(sw.get("active") is True, "서비스 워커 활성화")
    check((sw.get("scope") or "").endswith("/") and "ai-team-room" in (sw.get("scope") or ""), "서비스 워커 scope", sw.get("scope"))
    check(sw.get("controller") is True, "서비스 워커가 화면을 제어")
    check(not sw.get("apiCached"), "캐시에 /api/* 없음", sw.get("apiCached"))
    check(len(sw.get("caches") or []) > 0, "캐시 저장소 생성", sw.get("caches"))

    # 새로 고침 후에도 화면이 그대로(캐시·세션 공존)
    page.reload(wait_until="load")
    page.wait_for_timeout(1200)
    check(page.title().startswith("🐻 코랩스페이스"), "새로 고침 후에도 첫 화면 유지", page.title())
    check(not errors, "페이지 오류 0건", errors[:3])

    # 크롬 설치 가능성 — CDP 로 크롬 자신의 판정을 받습니다(빈 배열 = 설치 가능)
    cdp = ctx.new_cdp_session(page)
    try:
        inst = cdp.send("Page.getInstallabilityErrors")
        errors_inst = inst.get("installabilityErrors") or []
        check(len(errors_inst) == 0, "크롬 설치 가능 판정(Page.getInstallabilityErrors 비어 있음)", errors_inst)
    except Exception as e:  # noqa: BLE001
        check(False, "크롬 설치 가능성 확인 실패", str(e)[:120])
    try:
        appm = cdp.send("Page.getAppManifest")
        check(not appm.get("errors"), "크롬이 읽은 manifest 오류 0건", appm.get("errors"))
    except Exception as e:  # noqa: BLE001
        check(False, "manifest 크롬 파싱 확인 실패", str(e)[:120])

    # 설치 후보 이벤트(정보 — headless 환경에 따라 발생하지 않을 수 있음)
    bip = page.evaluate("window.__bip")
    page.screenshot(path=os.path.join(OUT, "office-390-with-sw.png"))

    # 390px 가로 넘침 없음
    vw = page.evaluate("window.innerWidth")
    swid = page.evaluate("document.documentElement.scrollWidth")
    check(swid <= vw, "390px 가로 넘침 없음", "%s>%s" % (swid, vw))

    ctx.close()
    browser.close()

print("── 코랩스페이스 PWA · 라이브 브라우저 실측 ──")
for o in oks:
    print("  OK   " + o)
for f in fails:
    print("  FAIL " + f)
print("\n[정보] beforeinstallprompt 발생 = %s (headless 특성상 미발생일 수 있음)" % bip)
print("통과 %d · 실패 %d" % (len(oks), len(fails)))
sys.exit(1 if fails else 0)
