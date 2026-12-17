#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
코랩스페이스 PWA + PIN 잠금 — 라이브 실측 (2026-12-17)

    ROOM_KEY=<입장 키> python3 tests/live-pin-check.py

검사 항목 (쓰기 없음 — 운영 데이터는 건드리지 않습니다)
  1. 잠금 전 필요한 자산: /manifest.webmanifest · /sw.js · 아이콘 — 200 과 올바른 Content-Type
  2. 세션 없이: '/' → 401 PIN 화면, /api/* → 401
  3. /api/auth-status — configured / authenticated / locked
  4. POST /api/login — PIN 이 설정되지 않았으면 500 not_configured (설정 뒤에는 401 pin_mismatch)
  5. 입장 키로 POST /api/session → 세션 쿠키, 그 쿠키로 '/' · '/room' · '/api/rooms' 200
  6. 잠금 자산의 캐시 헤더(private/no-store · Vary: Cookie)
  7. 아이콘 바이트가 저장소 파일과 같은지(SHA-256)
"""
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request

BASE = os.environ.get("ROOM_BASE", "https://ai-team-room-457.pages.dev")
KEY = os.environ.get("ROOM_KEY", "")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
UA = "ai-team-room-agent/1.0"

fails = []
oks = []


def ok(m):
    oks.append(m)


def bad(m):
    fails.append(m)


def check(cond, msg, detail=""):
    (ok if cond else bad)(msg + ("" if cond else (" — " + str(detail) if detail else "")))


def req(path, method="GET", headers=None, data=None, redirect=True):
    h = {"User-Agent": UA, "Accept": "*/*"}
    h.update(headers or {})
    r = urllib.request.Request(BASE + path, method=method, data=data, headers=h)
    opener = urllib.request.build_opener()
    if not redirect:
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None
        opener = urllib.request.build_opener(NoRedirect)
    def lower(headers):
        return {k.lower(): v for k, v in dict(headers).items()}

    try:
        with opener.open(r, timeout=30) as res:
            return res.status, lower(res.headers), res.read()
    except urllib.error.HTTPError as e:
        return e.code, lower(e.headers), e.read()


# ── 1. PWA 자산 ──────────────────────────────────────────────────────────
for path, want in (("/manifest.webmanifest", "application/manifest+json"),
                   ("/sw.js", "application/javascript")):
    st, hd, body = req(path)
    ctype = (hd.get("content-type") or "").split(";")[0].strip().lower()
    check(st == 200, f"{path} → 200", st)
    check(ctype == want, f"{path} Content-Type = {want}", ctype)

st, hd, body = req("/manifest.webmanifest")
try:
    man = json.loads(body.decode("utf-8"))
except Exception as e:  # noqa: BLE001
    man = None
    bad(f"manifest JSON 파싱 실패: {e}")
if man:
    ok("manifest JSON 파싱 OK")
    for k, v in (("name", "코랩스페이스"), ("short_name", "코랩스페이스"), ("start_url", "/"),
                 ("scope", "/"), ("display", "standalone"), ("theme_color", "#e8d5ba"), ("lang", "ko")):
        check(man.get(k) == v, f"manifest.{k} = {v!r}", man.get(k))
    sizes = {(i.get("sizes"), i.get("purpose", "any")) for i in man.get("icons", [])}
    for need in (("192x192", "any"), ("512x512", "any"), ("192x192", "maskable"), ("512x512", "maskable")):
        check(need in sizes, f"manifest 아이콘 {need[0]} · {need[1]}")

for rel, want, w, h in (("/icons/icon-192.png", "image/png", 192, 192),
                        ("/icons/icon-512.png", "image/png", 512, 512),
                        ("/icons/icon-maskable-192.png", "image/png", 192, 192),
                        ("/icons/icon-maskable-512.png", "image/png", 512, 512),
                        ("/icons/apple-touch-icon-180.png", "image/png", 180, 180)):
    st, hd, body = req(rel)
    ctype = (hd.get("content-type") or "").split(";")[0].strip().lower()
    check(st == 200 and ctype == want, f"{rel} → 200 · {want}", f"{st} {ctype}")
    local = os.path.join(ROOT, rel.lstrip("/"))
    if st == 200 and os.path.exists(local):
        same = hashlib.sha256(body).hexdigest() == hashlib.sha256(open(local, "rb").read()).hexdigest()
        check(same, f"{rel} 라이브 바이트 = 저장소 파일")
    if len(body) > 24 and body[:8] == b"\x89PNG\r\n\x1a\n":
        import struct
        dim = struct.unpack(">II", body[16:24])
        check(dim == (w, h), f"{rel} 실제 크기 {w}x{h}", dim)

# ── 2. 세션 없이 ─────────────────────────────────────────────────────────
st, hd, body = req("/")
text = body.decode("utf-8", "replace")
check(st == 401, "세션 없이 / → 401 (PIN 화면)", st)
check('id="pin"' in text, "세션 없이 / → 숫자 키패드(PIN 입력) 화면")
check("office-sylvanian" not in text and "Co-Lab Space" not in text, "세션 없이 / → 첫 화면 내용이 새지 않음")
check((hd.get("cache-control") or "") == "no-store", "PIN 화면 Cache-Control: no-store", hd.get("cache-control"))
check("noindex" in (hd.get("x-robots-tag") or ""), "PIN 화면 X-Robots-Tag: noindex", hd.get("x-robots-tag"))

for path in ("/room", "/intro", "/office.js", "/office-sylvanian.webp"):
    st, hd, body = req(path)
    check(st == 401, f"세션 없이 {path} → 401", st)
for path in ("/api/rooms", "/api/tasks", "/api/health", "/api/agents"):
    st, hd, body = req(path)
    check(st == 401, f"세션 없이 {path} → 401", st)

st, hd, body = req("/api/auth-status")
d = json.loads(body.decode("utf-8")) if st == 200 else {}
check(st == 200 and d.get("ok") is True, "/api/auth-status → 200", st)
check(d.get("authenticated") is False, "auth-status authenticated=false", d.get("authenticated"))
configured = d.get("configured")
print(f"[정보] ROOM_PIN 설정 여부(configured) = {configured}")

# ── 3. 로그인 경로 ───────────────────────────────────────────────────────
# 틀린 PIN 을 일부러 보내면 그 IP 의 실패 횟수가 1 늘어납니다(5회면 15분 잠금).
#   운영 잠금을 건드리지 않도록 기본은 "보내지 않음" — 확인하려면 ROOM_LIVE_BAD_PIN=1.
if os.environ.get("ROOM_LIVE_BAD_PIN") != "1":
    print("[정보] 틀린 PIN 시험은 건너뜁니다(ROOM_LIVE_BAD_PIN=1 이면 실행 — 실패 횟수 1회 사용)")
else:
    st, hd, body = req("/api/login", "POST", {"Content-Type": "application/json"},
                       json.dumps({"pin": "0000"}).encode())
    d = json.loads(body.decode("utf-8")) if body else {}
    if configured:
        check(st in (401, 429), "PIN 미설정 아님: 틀린 PIN → 401/429", st)
        check(d.get("code") in ("pin_mismatch", "rate_limited"), "틀린 PIN 응답 code", d.get("code"))
    else:
        check(st == 500 and d.get("code") == "not_configured", "ROOM_PIN 미설정: 로그인 500 not_configured", f"{st} {d.get('code')}")

# ── 4. API 키로 세션 쿠키 → 통과 ────────────────────────────────────────
if not KEY:
    bad("ROOM_KEY 환경변수가 없어 세션 경로를 확인하지 못했습니다")
else:
    st, hd, body = req("/api/session", "POST", {"Authorization": "Bearer " + KEY, "Content-Type": "application/json"}, b"{}")
    set_cookie = hd.get("set-cookie") or ""
    check(st == 200 and "room_session=" in set_cookie, "/api/session(키) → 세션 쿠키", st)
    check("Max-Age" not in set_cookie and "Expires" not in set_cookie,
          "세션 쿠키에 Max-Age·Expires 없음(브라우저 세션 쿠키)", set_cookie)
    cookie = ("room_session=" + set_cookie.split("room_session=", 1)[1].split(";", 1)[0]) if "room_session=" in set_cookie else ""
    for flags in ("HttpOnly", "Secure", "SameSite=Strict"):
        check(flags in set_cookie, f"세션 쿠키 {flags}", set_cookie)

    if cookie:
        st, hd, body = req("/", headers={"Cookie": cookie})
        text = body.decode("utf-8", "replace")
        check(st == 200 and "Co-Lab Space" in text, "세션 쿠키로 / → 200 첫 화면", st)
        check("colab_unlocked" in text and "/?lock=1&next=" in text, "첫 화면 HTML: 창 잠금 스크립트 포함")
        check("private" in (hd.get("cache-control") or "") and "no-store" in (hd.get("cache-control") or ""),
              "잠금 첫 화면 Cache-Control: private, no-store", hd.get("cache-control"))
        check("Cookie" in (hd.get("vary") or ""), "잠금 첫 화면 Vary: Cookie", hd.get("vary"))
        st, hd, body = req("/room", headers={"Cookie": cookie})
        check(st == 200 and "코랩스페이스 회의실" in body.decode("utf-8", "replace"), "세션 쿠키로 /room → 200", st)
        st, hd, body = req("/api/rooms", headers={"Cookie": cookie})
        check(st == 200 and b'"ok":true' in body, "세션 쿠키로 /api/rooms → 200", st)
        st, hd, body = req("/api/tasks", headers={"Cookie": cookie})
        check(st == 200 and b'"ok":true' in body, "세션 쿠키로 /api/tasks → 200", st)
        st, hd, body = req("/manifest.webmanifest", headers={"Cookie": cookie})
        check(st == 200, "세션 쿠키로 /manifest.webmanifest → 200")

        # ── 4-2. 창 잠금 통일 — 새 창은 쿠키가 살아 있어도 PIN 부터 ──────────
        st, hd, body = req("/?lock=1&next=%2Froom", headers={"Cookie": cookie})
        text = body.decode("utf-8", "replace")
        check(st == 401 and 'id="pin"' in text, "쿠키가 살아 있어도 /?lock=1 → 401 PIN 화면", st)
        check("office-sylvanian" not in text and "Co-Lab Space" not in text, "/?lock=1 → 첫 화면 내용이 새지 않음")
        check("var LOCK = true" in text, "/?lock=1 → LOCK=true(자동 통과 없음)")
        check("창을 닫으면 다시 잠깁니다" in text, "/?lock=1 → '창을 닫으면 다시 잠깁니다' 안내")
        check("var NEXT = '/room'" in text, "/?lock=1&next=/room → PIN 뒤 회의실로")
        st, hd, body = req("/room?lock=1", headers={"Cookie": cookie})
        check(st == 401 and 'id="pin"' in body.decode("utf-8", "replace"), "/room?lock=1 → 401 PIN 화면", st)
    st, hd, body = req("/api/rooms", headers={"Authorization": "Bearer " + KEY})
    check(st == 200, "API 키(Bearer)로 /api/rooms → 200 (자동화 경로 유지)", st)

# ── 5. 기존 경로 리다이렉트 ─────────────────────────────────────────────
st, hd, body = req("/office", redirect=False)
check(st in (301, 302, 307, 308), "/office → 리다이렉트 유지", st)

print("── 코랩스페이스 PWA + PIN 잠금 · 라이브 실측 ──")
print(f"base = {BASE}")
for o in oks:
    print("  OK   " + o)
for f in fails:
    print("  FAIL " + f)
print("\n통과 %d · 실패 %d" % (len(oks), len(fails)))
sys.exit(1 if fails else 0)
