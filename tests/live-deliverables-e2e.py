#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""코랩스페이스 대용량 분할 업로드 납품함 — 라이브 E2E 실측 (2026-12-19)

    API_KEY=<API_KEY> python3 tests/live-deliverables-e2e.py
    (기본 주소 https://ai-team-room-457.pages.dev · ROOM_BASE 로 바꿀 수 있음)

실제 라이브 서버에 멀티청크 파일을 올리고(init → chunk×3 → complete) 스트리밍 다운로드한
바이트·SHA-256 이 원본과 같은지 확인한 뒤, 테스트 납품은 DELETE 로 깨끗이 지웁니다.
- 무인증 401 차단 · 허용 외 확장자 400 · 누락 청크 400 · 삭제·정리 · 기존 API 회귀 확인 포함
키는 환경변수 API_KEY 로 받습니다(스크립트에 적지 않습니다).
"""
import base64
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("ROOM_BASE", "https://ai-team-room-457.pages.dev").rstrip("/")
KEY = os.environ.get("API_KEY", "").strip()
UA = "ai-team-room-agent/1.0"

fails = []
oks = []


def check(cond, msg, detail=""):
    if cond:
        oks.append(msg)
        print("  OK  ", msg)
    else:
        fails.append(msg + ((" — " + str(detail)) if detail != "" else ""))
        print("  FAIL", msg, ("— " + str(detail)) if detail != "" else "")


def req(path, method="GET", headers=None, body=None, timeout=120):
    h = {"User-Agent": UA}
    if headers:
        h.update(headers)
    data = None
    if body is not None:
        if isinstance(body, (dict, list)):
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            h.setdefault("Content-Type", "application/json")
        elif isinstance(body, str):
            data = body.encode("utf-8")
        else:
            data = body
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    t0 = time.time()
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            raw = resp.read()
            return {"status": resp.status, "headers": {k.lower(): v for k, v in resp.headers.items()}, "raw": raw, "sec": round(time.time() - t0, 2)}
    except urllib.error.HTTPError as e:
        raw = e.read()
        return {"status": e.code, "headers": {k.lower(): v for k, v in e.headers.items()}, "raw": raw, "sec": round(time.time() - t0, 2)}


def jbody(r):
    try:
        return json.loads(r["raw"].decode("utf-8"))
    except Exception:
        return {}


def b64(data):
    return base64.b64encode(data).decode("ascii")


def sha256hex(data):
    return hashlib.sha256(data).hexdigest()


AUTH = {"Authorization": "Bearer " + KEY}
JSONH = {"Authorization": "Bearer " + KEY, "Content-Type": "application/json"}

if not KEY:
    print("API_KEY 환경변수가 필요합니다.")
    sys.exit(2)

created = []

print("=" * 60)
print("0) 라이브 연결 · 기존 기능 회귀")
h = req("/api/health", headers=AUTH)
check(h["status"] == 200 and jbody(h).get("ok") is True and jbody(h).get("db") is True, "GET /api/health(인증) → 200 ok · db true", jbody(h))
for path in ["/api/rooms", "/api/heartbeat", "/api/token-usage", "/api/tasks"]:
    r = req(path, headers=AUTH)
    check(r["status"] == 200 and jbody(r).get("ok") is True, "기존 API GET %s → 200 ok" % path, r["status"])
g = req("/api/guide", headers=AUTH)
check(g["status"] == 200 and "대용량 분할 업로드 납품함" in g["raw"].decode("utf-8", "replace"), "/api/guide 라이브 반영(대용량 납품함 안내)", g["status"])
gj = jbody(req("/api/guide?format=json", headers=AUTH))
paths = [(e.get("method"), e.get("path")) for e in (gj.get("endpoints") or [])]
check(("POST", "/api/deliverables/init") in paths and ("GET", "/api/deliverables/:id") in paths, "/api/guide?format=json 에 deliverables 엔드포인트", len(paths))

print("=" * 60)
print("1) 무인증 401 차단")
fake_id = "0" * 32
for path, method, payload in [
    ("/api/deliverables", "GET", None),
    ("/api/deliverables/init", "POST", {"filename": "x.mp4", "total_size": 10, "total_chunks": 1, "sender": "김실장"}),
    ("/api/deliverables/%s/chunk" % fake_id, "POST", {"chunk_index": 0, "data_base64": "AAAA"}),
    ("/api/deliverables/%s/complete" % fake_id, "POST", {}),
    ("/api/deliverables/%s" % fake_id, "GET", None),
    ("/api/deliverables/%s" % fake_id, "DELETE", None),
]:
    r = req(path, method, {"Content-Type": "application/json"} if payload is not None else None, payload)
    check(r["status"] == 401, "무인증 %s %s → 401" % (method, path), r["status"])
r = req("/api/deliverables", headers={"Authorization": "Bearer wrong-key"})
check(r["status"] == 401, "틀린 키 GET /api/deliverables → 401", r["status"])

print("=" * 60)
print("2) 라이브 목록 기준선 · 허용 외 확장자 거부")
base_list = jbody(req("/api/deliverables", headers=AUTH))
check(base_list.get("ok") is True, "GET /api/deliverables → 200 ok(원격 D1 테이블 준비)", base_list.get("count"))
base_count = int(base_list.get("count") or 0)
for bad in ["e2e.exe", "e2e.bat", "e2e.js", "e2e"]:
    r = req("/api/deliverables/init", "POST", JSONH, {"filename": bad, "total_size": 100, "total_chunks": 1, "sender": "김실장"})
    check(r["status"] == 400 and jbody(r).get("code") == "bad_extension", "허용 외 확장자 %s → 400 bad_extension" % bad, (r["status"], jbody(r).get("code")))

print("=" * 60)
print("3) 멀티청크 업로드(3청크 · 약 1.5MB) → complete")
p0 = bytes((i * 7 + 3) % 256 for i in range(700 * 1024))
p1 = bytes((i * 13 + 5) % 256 for i in range(700 * 1024))
p2 = bytes((i * 29 + 11) % 256 for i in range(100000))
ORIG = p0 + p1 + p2
SHA = sha256hex(ORIG)
NAME = "e2e-납품테스트-20261219.mp4"
t_start = time.time()
r = req("/api/deliverables/init", "POST", JSONH, {
    "filename": NAME, "mime_type": "video/mp4", "total_size": len(ORIG), "total_chunks": 3,
    "sha256": SHA, "task_id": 999999, "sender": "김실장",
})
d = jbody(r)
mid = d.get("deliverable_id")
if mid:
    created.append(mid)
check(r["status"] == 201 and d.get("ok") is True and isinstance(mid, str) and len(mid) == 32, "POST /api/deliverables/init → 201 · deliverable_id(32 hex)", (r["status"], d.get("code")))
check((d.get("deliverable") or {}).get("status") == "uploading" and d.get("chunk_max_bytes") == 716800, "init 응답 status=uploading · chunk_max_bytes=716800", d.get("deliverable"))

if mid:
    sizes = []
    for i, part in enumerate([p0, p1, p2]):
        r = req("/api/deliverables/%s/chunk" % mid, "POST", JSONH, {"chunk_index": i, "data_base64": b64(part)})
        d = jbody(r)
        sizes.append(r["sec"])
        check(r["status"] == 200 and d.get("ok") is True and d.get("size") == len(part) and d.get("received_chunks") == i + 1,
              "POST 청크 %d (%d바이트) → 200 · received_chunks %d (%.2fs)" % (i, len(part), i + 1, r["sec"]),
              (r["status"], d.get("code"), d.get("size")))
else:
    check(False, "deliverable_id 발급 실패로 이후 단계 중단")
    sys.exit(1)

print("=" * 60)
print("4) 완료 전 차단 · complete 검증")
# 새 납품 하나로 누락 청크·크기 검증을 라이브에서 확인
r = req("/api/deliverables/init", "POST", JSONH, {"filename": "e2e-누락테스트.zip", "total_size": 2000, "total_chunks": 2, "sender": "김실장"})
mid_missing = jbody(r).get("deliverable_id")
if mid_missing:
    created.append(mid_missing)
r = req("/api/deliverables/%s/chunk" % mid_missing, "POST", JSONH, {"chunk_index": 0, "data_base64": b64(b"\x05" * 2000)})
check(r["status"] == 200 and jbody(r).get("received_bytes") == 2000, "누락테스트: 청크 0(2000바이트) 업로드 → 200", r["status"])
r = req("/api/deliverables/%s" % mid_missing, headers=AUTH)
check(r["status"] == 409 and jbody(r).get("code") == "not_completed", "미완료 납품 다운로드 → 409 not_completed", r["status"])
r = req("/api/deliverables/%s/complete" % mid_missing, "POST", JSONH, "{}")
d = jbody(r)
check(r["status"] == 400 and d.get("code") == "missing_chunks" and d.get("missing_chunks") == [1], "청크 1 누락 complete → 400 missing_chunks [1]", (r["status"], d.get("missing_chunks")))
r = req("/api/deliverables/%s/chunk" % mid_missing, "POST", JSONH, {"chunk_index": 1, "data_base64": b64(b"\x06" * 1999)})
check(r["status"] == 200, "누락테스트: 청크 1(1999바이트) 업로드 → 200", r["status"])
r = req("/api/deliverables/%s/complete" % mid_missing, "POST", JSONH, "{}")
d = jbody(r)
check(r["status"] == 400 and d.get("code") == "size_mismatch" and d.get("received_bytes") == 3999 and d.get("total_size") == 2000,
      "크기 합계 3999 ≠ 2000 complete → 400 size_mismatch", (r["status"], d.get("code")))

print("=" * 60)
print("5) 메인 파일 complete · 목록 · 스트리밍 다운로드")
r = req("/api/deliverables/%s/complete" % mid, "POST", JSONH, "{}")
d = jbody(r)
dl = d.get("deliverable") or {}
check(r["status"] == 200 and d.get("ok") is True and dl.get("status") == "completed", "POST complete → 200 · status=completed (%.2fs)" % r["sec"], (r["status"], d.get("code")))
check(isinstance(dl.get("completed_at"), str) and dl["completed_at"].endswith("Z"), "completed_at 기록(UTC)", dl.get("completed_at"))
r = req("/api/deliverables/%s/complete" % mid, "POST", JSONH, "{}")
check(r["status"] == 200 and jbody(r).get("already_completed") is True, "complete 재호출 → 200 already_completed(멱등)", r["status"])

r = req("/api/deliverables", headers=AUTH)
lst = jbody(r).get("deliverables") or []
hit = next((x for x in lst if x.get("id") == mid), None)
check(r["status"] == 200 and hit is not None, "GET /api/deliverables 목록에 완료 납품 포함(count %d)" % len(lst), r["status"])
check(hit and hit.get("filename") == NAME and hit.get("total_size") == len(ORIG) and hit.get("total_chunks") == 3 and hit.get("sha256") == SHA,
      "목록 항목: 원파일명·total_size·total_chunks·sha256", hit)
r = req("/api/deliverables?task_id=999999", headers=AUTH)
d = jbody(r)
check(r["status"] == 200 and d.get("count") == 1 and d["deliverables"][0]["id"] == mid, "?task_id=999999 필터 → 1건", d.get("count"))
r = req("/api/deliverables?task_id=1", headers=AUTH)
check(r["status"] == 200 and all(x.get("id") != mid for x in jbody(r).get("deliverables") or []), "?task_id=1 필터에는 안 섞임", r["status"])

r = req("/api/deliverables/" + mid, headers=AUTH)
hd = r["headers"]
got = r["raw"]
check(r["status"] == 200, "GET /api/deliverables/:id → 200", r["status"])
check(len(got) == len(ORIG), "다운로드 바이트 수 = 원본(%d)" % len(ORIG), len(got))
check(got == ORIG, "다운로드 바이트가 원본과 정확히 일치")
check(sha256hex(got) == SHA, "다운로드 SHA-256 = 원본 SHA-256 (%s…)" % SHA[:16], sha256hex(got)[:16])
check(hd.get("content-type") == "video/mp4", "Content-Type video/mp4", hd.get("content-type"))
check(hd.get("content-length") in (None, str(len(ORIG))),
      "Content-Length = 원본 크기 또는 스트림 응답에서 생략(값 %s · Workers 스트리밍)" % hd.get("content-length"), hd.get("content-length"))
cd = hd.get("content-disposition") or ""
check(cd.startswith("inline;") and "filename*=UTF-8''" in cd, "Content-Disposition inline + RFC 5987 원파일명", cd)
check(hd.get("x-content-type-options") == "nosniff", "X-Content-Type-Options nosniff", hd.get("x-content-type-options"))
print("     다운로드 %.2fs · %d바이트" % (r["sec"], len(got)))
r = req("/api/deliverables/%s?download=1" % mid, headers=AUTH)
check(r["status"] == 200 and (r["headers"].get("content-disposition") or "").startswith("attachment;") and r["raw"] == ORIG,
      "?download=1 → attachment · 바이트 일치", r["status"])
r = req("/api/deliverables/" + mid, "HEAD", AUTH)
check(r["status"] == 200 and r["headers"].get("content-length") == str(len(ORIG)) and len(r["raw"]) == 0, "HEAD → 200 · Content-Length %d · 본문 없음" % len(ORIG), (r["status"], r["headers"].get("content-length")))
r = req("/api/deliverables/" + fake_id, headers=AUTH)
check(r["status"] == 404, "없는 id 다운로드 → 404", r["status"])
r = req("/api/deliverables/%s/chunk" % mid, "POST", JSONH, {"chunk_index": 0, "data_base64": "AAAA"})
check(r["status"] == 409 and jbody(r).get("code") == "already_completed", "완료 후 청크 업로드 → 409 already_completed", r["status"])

print("=" * 60)
print("6) 테스트 납품 정리(DELETE) · 잔여물 0 확인")
r = req("/api/deliverables/" + mid, "DELETE", AUTH)
d = jbody(r)
check(r["status"] == 200 and d.get("ok") is True and d.get("deleted") == mid and d.get("chunks_deleted") == 3, "DELETE 메인 납품 → 200 · chunks_deleted 3", d)
r = req("/api/deliverables/%s" % mid_missing, "DELETE", AUTH)
d = jbody(r)
check(r["status"] == 200 and d.get("chunks_deleted") == 2, "DELETE 누락테스트 납품 → 200 · chunks_deleted 2", d)
for x in created:
    rr = req("/api/deliverables/" + x, headers=AUTH)
    check(rr["status"] == 404, "정리 확인: %s… 다운로드 → 404" % x[:8], rr["status"])
after = jbody(req("/api/deliverables", headers=AUTH))
check(after.get("ok") is True and int(after.get("count") or 0) == base_count, "정리 후 납품 수가 기준선(%d)과 같음" % base_count, after.get("count"))
check(all(x.get("id") not in created for x in after.get("deliverables") or []), "목록에 테스트 납품 없음")
r = req("/api/deliverables/" + mid, "DELETE", AUTH)
check(r["status"] == 404, "이미 삭제한 납품 DELETE → 404", r["status"])

print()
print("통과 %d · 실패 %d · 소요 %.1fs" % (len(oks), len(fails), time.time() - t_start))
if fails:
    for m in fails:
        print("  FAIL", m)
sys.exit(1 if fails else 0)
