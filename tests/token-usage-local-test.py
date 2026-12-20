#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""코랩스페이스 토큰 사용량 API — 로컬 실행 검사 (2026-12-18)

    python3 tests/token-usage-local-test.py

_worker.js 를 quickjs 로 실제 실행해 GET/POST /api/token-usage 를 실측합니다.
(플랫폼 SHIM 은 tests/pin-lock-local-test.py 의 것을 그대로 읽어 쓰고, fetch 만 흉내 냅니다)

검사 항목
  1. 인증 게이트 — 세션·키 없이 GET/POST /api/token-usage → 401
  2. 기존 DB 에 token_usage 테이블이 없어도 ensureTokenUsageTable 이 자동 생성
     GET → groups 2개(비서실 3인 · 폴리코드팀 4인), 기본값 normal · usage_pct null
     비서실 reset_rule(매일 04:00 KST) · thresholds(warn 80 · danger 95)
  3. 폴리코드팀 POST — member 별칭(이름·id) · actor 일치 · usage_pct/level(80↑ warn · 95↑ danger)
     reset_at 보존 · updated_at 서버 시각 · updated_by 기록 · user/usage 별칭(42.5 → 43)
  4. actor 불일치 → 403 actor_mismatch (값 변경 없음)
  5. 검증 오류 — member 없음 · usage_pct 범위 밖 · status 값 · hold 에 pct 동반 → 400
  6. 비서실 직접 입력 — PIN 세션 쿠키로 저장(updated_by manual) · 초기화(usage_pct null)
     다른 Origin 세션 POST → 403 origin_mismatch
  7. SECRETARY_API_KEY 가 있으면 비서실 저장 시 비서실 앱 /api/status-sync 로 즉시 푸시
     (없으면 푸시하지 않음 · 푸시 실패해도 저장은 성공)
  8. 비서실 이전 주기 판정 — 04:00 KST 주기 시작보다 오래된 기록은 stale=true
"""
import json
import os
import sqlite3
import sys

try:
    import quickjs  # type: ignore
except ImportError:
    print("quickjs 가 없어 검사할 수 없습니다.")
    sys.exit(2)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

fails = []
oks = []


def check(cond, msg, detail=""):
    if cond:
        oks.append(msg)
    else:
        fails.append(msg + ((" — " + str(detail)) if detail != "" else ""))


# ── pin-lock-local-test.py 의 플랫폼 SHIM 을 그대로 재사용 ──────────────────
with open(os.path.join(HERE, "pin-lock-local-test.py"), encoding="utf-8") as f:
    _src = f.read()
_a = _src.index('SHIM = r"""') + len('SHIM = r"""')
_b = _src.index('"""', _a)
SHIM = _src[_a:_b]

FETCH_SHIM = r"""
(function(){
  globalThis.__fetchCalls = [];
  globalThis.fetch = function(url, init){
    init = init || {};
    var headers = init.headers || {};
    var body = init.body == null ? '' : String(init.body);
    var out = JSON.parse(__fetch(String(url), String(init.method || 'GET'), JSON.stringify(headers), body));
    var res = {
      ok: !!out.ok,
      status: out.status || 0,
      json: function(){ return Promise.resolve(out.json === undefined ? null : out.json); },
      text: function(){ return Promise.resolve(JSON.stringify(out.json === undefined ? null : out.json)); }
    };
    return Promise.resolve(res);
  };
})();
"""


class Harness:
    def __init__(self, env_kwargs, fetch_reply=None):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self._schema()
        self.fetch_calls = []
        self.fetch_reply = fetch_reply or {"ok": True, "status": 200, "json": {"ok": True, "updated": ["staff:kim"]}}
        self.ctx = quickjs.Context()
        self.ctx.add_callable("__d1", self._d1)
        self.ctx.add_callable("__fetch", self._fetch)
        src = open(os.path.join(ROOT, "_worker.js"), encoding="utf-8").read()
        src = src.replace("export default {", "globalThis.__worker = {", 1)
        self.ctx.eval(SHIM)
        self.ctx.eval(FETCH_SHIM)
        self.ctx.eval(src)

        env = dict(env_kwargs)
        env_json = json.dumps({k: v for k, v in env.items() if k != "DB"})
        self.ctx.eval("globalThis.__env = %s;" % env_json)
        self.ctx.eval("globalThis.__env.DB = globalThis.__makeDb();")
        self.ctx.eval("globalThis.__ctx = { waitUntil: function(){} };")

    def _schema(self):
        c = self.conn
        c.execute("create table if not exists rooms (slug text primary key, name text, description text, position integer)")
        c.execute(
            "create table if not exists messages (id integer primary key autoincrement, room_slug text, sender text,"
            " content text, reply_to_id integer, attachment_id integer, created_at text)"
        )
        c.execute(
            "create table if not exists attachments (id integer primary key autoincrement, room_slug text, filename text,"
            " mime_type text, size integer, data_base64 text, created_at text)"
        )
        c.execute("insert or ignore into rooms (slug, name, description, position) values ('general','전체 회의실','공지',1)")
        c.commit()

    def _d1(self, sql, params_json):
        params = json.loads(params_json) if params_json else []
        cur = self.conn.execute(sql, params)
        head = sql.strip().lower()[:6]
        if head == "select":
            rows = [dict(r) for r in cur.fetchall()]
            return json.dumps({"results": rows, "meta": {}}, ensure_ascii=False)
        self.conn.commit()
        return json.dumps(
            {"results": [], "meta": {"changes": cur.rowcount, "last_row_id": cur.lastrowid}}, ensure_ascii=False
        )

    def _fetch(self, url, method, headers_json, body):
        self.fetch_calls.append({"url": url, "method": method, "headers": json.loads(headers_json), "body": body})
        return json.dumps(self.fetch_reply, ensure_ascii=False)

    def call(self, path, method="GET", headers=None, body=None, host="http://local.test"):
        spec = {"url": host + path, "method": method, "headers": headers or {}, "body": body}
        self.ctx.eval("globalThis.__invoke(globalThis.__worker, globalThis.__env, globalThis.__ctx, %s);" % json.dumps(spec, ensure_ascii=False))
        for _ in range(20000):
            if self.ctx.eval("globalThis.__state.done"):
                break
            if not self.ctx.execute_pending_job():
                break
        state = json.loads(self.ctx.eval("JSON.stringify(globalThis.__state)"))
        if state.get("error"):
            raise RuntimeError("worker error: " + state["error"])
        return state["value"]

    def close(self):
        self.conn.close()


KEY = "test_api_key_token_usage"
PIN = "7319"
AUTH = {"authorization": "Bearer " + KEY}
JSONH = {"authorization": "Bearer " + KEY, "content-type": "application/json"}


def body_of(r):
    try:
        return json.loads(r["text"])
    except Exception:
        return {}


def members_of(d):
    out = {}
    for g in d.get("groups", []):
        for m in g.get("members", []):
            out[m["id"]] = m
    return out


# ── 1. 인증 게이트 ───────────────────────────────────────────────────────
h = Harness({"API_KEY": KEY, "ROOM_PIN": PIN})
r = h.call("/api/token-usage")
check(r["status"] == 401, "세션 없이 GET /api/token-usage → 401", r["status"])
r = h.call("/api/token-usage", "POST", {"content-type": "application/json"}, json.dumps({"member": "제민이", "usage_pct": 1}))
check(r["status"] == 401, "세션 없이 POST /api/token-usage → 401", r["status"])
r = h.call("/api/token-usage", headers={"authorization": "Bearer wrong"})
check(r["status"] == 401, "틀린 키 GET → 401", r["status"])

# ── 2. 자동 테이블 생성 + 기본 묶음 2개 ─────────────────────────────────
r = h.call("/api/token-usage", headers=AUTH)
d = body_of(r)
check(r["status"] == 200 and d.get("ok") is True, "Bearer 키로 GET → 200 ok", r["status"])
check(r["headers"].get("cache-control") == "no-store", "GET 응답 cache-control no-store", r["headers"].get("cache-control"))
check(d.get("thresholds") == {"warn": 80, "danger": 95}, "thresholds warn 80 · danger 95", d.get("thresholds"))
groups = d.get("groups") or []
check([g.get("id") for g in groups] == ["secretary", "poly"], "groups = secretary · poly", [g.get("id") for g in groups])
sec = groups[0] if groups else {}
poly = groups[1] if len(groups) > 1 else {}
check([m["id"] for m in sec.get("members", [])] == ["kim", "kkobung", "ttoksoon"], "비서실 3인 id kim·kkobung·ttoksoon")
check([m["name"] for m in sec.get("members", [])] == ["김실장", "꼬붕이", "똑순이"], "비서실 3인 이름 김실장·꼬붕이·똑순이")
check([m["id"] for m in poly.get("members", [])] == ["gomgomi", "kkulreong", "daengdaengi", "jaemin"], "폴리코드팀 4인 id", [m["id"] for m in poly.get("members", [])])
check([m["name"] for m in poly.get("members", [])] == ["곰곰이", "껄렁이", "댕댕이", "제민이"], "폴리코드팀 4인 이름", [m["name"] for m in poly.get("members", [])])
check(sec.get("editable") is True and poly.get("editable") is False, "비서실 editable=true · 폴리코드팀 editable=false")
check("04:00" in (sec.get("note") or "") and "일일 리셋" in (sec.get("note") or ""), "비서실 안내: 04:00 KST 일일 리셋 기준", sec.get("note"))
check(poly.get("note") == "매일 09:00 · 17:00 팀원 보고 기준", "폴리코드팀 안내: 매일 09:00 · 17:00 팀원 보고 기준", poly.get("note"))
rr = sec.get("reset_rule") or {}
import datetime
try:
    cs = datetime.datetime.fromisoformat((rr.get("cycle_start") or "").replace("Z", "+00:00"))
    nr = datetime.datetime.fromisoformat((rr.get("next_reset_at") or "").replace("Z", "+00:00"))
    kst = cs.astimezone(datetime.timezone(datetime.timedelta(hours=9)))
    ok_cycle = (kst.hour == 4 and kst.minute == 0 and (nr - cs).total_seconds() == 86400 and cs <= datetime.datetime.now(datetime.timezone.utc) < nr)
except Exception as e:  # noqa: BLE001
    ok_cycle = False
check(ok_cycle, "비서실 reset_rule: cycle_start 04:00 KST · next_reset_at +24h 안에 지금", rr)
ms = members_of(d)
check(ms.get("kim", {}).get("usage_pct") is None and ms.get("kim", {}).get("status") == "normal" and ms.get("kim", {}).get("level") == "none",
      "초기 비서실 줄: usage_pct null · status normal · level none", ms.get("kim"))
check(h.conn.execute("select count(*) from token_usage").fetchone()[0] == 7, "token_usage 기본 줄 7개 자동 생성")
check(h.conn.execute("select name from token_usage where member='gomgomi'").fetchone()[0] == "곰곰이", "token_usage gomgomi name = 곰곰이(팀장 해임 반영)")

# ── 3. 폴리코드팀 POST ──────────────────────────────────────────────────
r = h.call("/api/token-usage", "POST", JSONH, json.dumps({
    "member": "제민이", "actor": "제민이", "usage_pct": 42,
    "reset_at": "2026-12-19T00:00:00+09:00", "status": "normal"
}, ensure_ascii=False))
d = body_of(r)
m = d.get("member") or {}
check(r["status"] == 200 and d.get("ok") is True, "폴리코드팀 제민이 본인 보고 → 200", r["status"])
check(m.get("id") == "jaemin" and m.get("usage_pct") == 42 and m.get("level") == "normal" and m.get("status") == "normal",
      "제민이 42% · level normal · status normal", m)
check(m.get("reset_at") == "2026-12-19T00:00:00+09:00", "reset_at 보존", m.get("reset_at"))
check(m.get("updated_by") == "api:jaemin" and bool(m.get("updated_at")), "updated_by api:jaemin · updated_at 기록", m.get("updated_by"))
check(d.get("pushed_to_secretary") is None and not h.fetch_calls, "SECRETARY_API_KEY 없으면 푸시 없음")

# id 로도 보고 가능 · 80/95 경계
r = h.call("/api/token-usage", "POST", JSONH, json.dumps({"member": "gomgomi", "usage_pct": 80}))
m = body_of(r).get("member") or {}
check(r["status"] == 200 and m.get("usage_pct") == 80 and m.get("level") == "warn", "80% → level warn", m.get("level"))
r = h.call("/api/token-usage", "POST", JSONH, json.dumps({"member": "곰곰이 팀장", "usage_pct": 95}))
m = body_of(r).get("member") or {}
check(r["status"] == 200 and m.get("level") == "danger", "95% → level danger", m.get("level"))
r = h.call("/api/token-usage", "POST", JSONH, json.dumps({"member": "곰곰이 팀장", "usage_pct": 79}))
check(body_of(r).get("member", {}).get("level") == "normal", "79% → level normal")
# 별칭(제민이 예시 형태: user + 42.5)
r = h.call("/api/token-usage", "POST", JSONH, json.dumps({"user": "제민이", "usage_pct": 42.5, "status": "normal"}, ensure_ascii=False))
m = body_of(r).get("member") or {}
check(r["status"] == 200 and m.get("id") == "jaemin" and m.get("usage_pct") == 43, "user 별칭 · 42.5 → 43 반올림", m)
# hold / unavailable
r = h.call("/api/token-usage", "POST", JSONH, json.dumps({"member": "댕댕이", "actor": "댕댕이", "usage_pct": None, "status": "hold"}, ensure_ascii=False))
m = body_of(r).get("member") or {}
check(r["status"] == 200 and m.get("status") == "hold" and m.get("usage_pct") is None and m.get("level") == "none", "hold + null → 갱신 보류", m)
r = h.call("/api/token-usage", "POST", JSONH, json.dumps({"member": "껄렁이", "actor": "껄렁이", "status": "unavailable"}, ensure_ascii=False))
m = body_of(r).get("member") or {}
check(r["status"] == 200 and m.get("status") == "unavailable" and m.get("usage_pct") is None, "unavailable → 확인 불가", m)

# ── 4. actor 불일치 → 403 ──────────────────────────────────────────────
before = h.conn.execute("select usage_pct from token_usage where member='gomgomi'").fetchone()[0]
r = h.call("/api/token-usage", "POST", JSONH, json.dumps({"member": "곰곰이 팀장", "actor": "제민이", "usage_pct": 10}, ensure_ascii=False))
d = body_of(r)
after = h.conn.execute("select usage_pct from token_usage where member='gomgomi'").fetchone()[0]
check(r["status"] == 403 and d.get("code") == "actor_mismatch", "actor 불일치 → 403 actor_mismatch", r["status"])
check(before == after, "actor 불일치 요청은 값을 바꾸지 않음", (before, after))

# ── 5. 검증 오류 ──────────────────────────────────────────────────────
cases = [
    ({"usage_pct": 10}, 400, "bad_member", "member 없음"),
    ({"member": "제민이", "usage_pct": 101}, 400, "bad_usage_pct", "usage_pct 101"),
    ({"member": "제민이", "usage_pct": -1}, 400, "bad_usage_pct", "usage_pct -1"),
    ({"member": "제민이", "usage_pct": "abc"}, 400, "bad_usage_pct", "usage_pct 문자열"),
    ({"member": "제민이", "usage_pct": 10, "status": "sleep"}, 400, "bad_status", "status 잘못된 값"),
    ({"member": "제민이", "usage_pct": 10, "status": "hold"}, 400, "pct_with_status", "hold 에 pct 동반"),
    ({"member": "쿠사리", "usage_pct": 10}, 400, "bad_member", "목록 밖 member"),
]
for payload, want_status, want_code, label in cases:
    r = h.call("/api/token-usage", "POST", JSONH, json.dumps(payload, ensure_ascii=False))
    d = body_of(r)
    check(r["status"] == want_status and d.get("code") == want_code, "검증: %s → %d %s" % (label, want_status, want_code), (r["status"], d.get("code")))
r = h.call("/api/token-usage", "POST", JSONH, "not json")
check(r["status"] == 400 and body_of(r).get("code") == "bad_json", "깨진 JSON → 400 bad_json", r["status"])
r = h.call("/api/token-usage", "PUT", JSONH, "{}")
check(r["status"] == 405, "PUT /api/token-usage → 405", r["status"])

# ── 6. 비서실 직접 입력 (PIN 세션 쿠키) ─────────────────────────────────
r = h.call("/api/login", "POST", {"content-type": "application/json", "cf-connecting-ip": "198.51.100.51"}, json.dumps({"pin": PIN}))
cookie = (r["headers"].get("set-cookie") or "").split(";")[0]
check(r["status"] == 200 and cookie.startswith("room_session="), "PIN 로그인 → 세션 쿠키", r["status"])
r = h.call("/api/token-usage", "POST", {"cookie": cookie, "content-type": "application/json", "origin": "http://local.test"},
           json.dumps({"member": "kim", "usage_pct": 51}))
m = body_of(r).get("member") or {}
check(r["status"] == 200 and m.get("usage_pct") == 51 and m.get("updated_by") == "manual" and m.get("team") == "secretary",
      "세션으로 김실장 51% 저장 → updated_by manual", m)
r = h.call("/api/token-usage", "POST", {"cookie": cookie, "content-type": "application/json", "origin": "https://evil.example"},
           json.dumps({"member": "kim", "usage_pct": 99}))
check(r["status"] == 403, "세션 + 다른 Origin POST → 403 origin_mismatch", r["status"])
check(h.conn.execute("select usage_pct from token_usage where member='kim'").fetchone()[0] == 51, "다른 Origin 요청은 값 무변경")
r = h.call("/api/token-usage", "POST", {"cookie": cookie, "content-type": "application/json", "origin": "http://local.test"},
           json.dumps({"member": "꼬붕이", "usage_pct": 58}))
m = body_of(r).get("member") or {}
check(r["status"] == 200 and m.get("id") == "kkobung" and m.get("usage_pct") == 58, "별칭 이름 꼬붕이 → kkobung 58%", m)
r = h.call("/api/token-usage", "POST", {"cookie": cookie, "content-type": "application/json", "origin": "http://local.test"},
           json.dumps({"member": "꼬붕이", "usage_pct": None}))
m = body_of(r).get("member") or {}
check(r["status"] == 200 and m.get("usage_pct") is None and m.get("status") == "normal" and m.get("level") == "none",
      "초기화(usage_pct null) → 미확인 · status normal", m)

# ── 8. 이전 주기 판정 ──────────────────────────────────────────────────
h.conn.execute("update token_usage set usage_pct=58, updated_at='2026-12-17T19:00:00.000Z' where member='kkobung'")
h.conn.execute("update token_usage set usage_pct=51, updated_at=? where member='kim'", (datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z"),))
h.conn.commit()
# 지난 04:00 KST(=전날 19:00Z)보다 1분 뒤로 올리면 이번 주기
cur = datetime.datetime.now(datetime.timezone.utc)
cycle_start = cur.replace(minute=0, second=0, microsecond=0) - datetime.timedelta(hours=cur.hour % 24)
# 정확히는 04:00 KST = 19:00Z — 지금 주기의 시작을 계산
kst = cur.astimezone(datetime.timezone(datetime.timedelta(hours=9)))
cs = kst.replace(hour=4, minute=0, second=0, microsecond=0)
if kst < cs:
    cs -= datetime.timedelta(days=1)
fresh_iso = (cs + datetime.timedelta(minutes=1)).astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
old_iso = (cs - datetime.timedelta(hours=1)).astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
h.conn.execute("update token_usage set updated_at=? where member='kim'", (fresh_iso,))
h.conn.execute("update token_usage set updated_at=? where member='kkobung'", (old_iso,))
h.conn.commit()
d = body_of(h.call("/api/token-usage", headers=AUTH))
ms = members_of(d)
check(ms.get("kim", {}).get("stale") is False, "04:00 KST 이후 기록 → stale=false", ms.get("kim", {}).get("stale"))
check(ms.get("kkobung", {}).get("stale") is True, "04:00 KST 이전 기록 → stale=true (이전 주기)", ms.get("kkobung", {}).get("stale"))
check(ms.get("ttoksoon", {}).get("stale") is False, "기록 없는 줄 → stale=false")
poly_ms = members_of(d).get("jaemin", {})
check("stale" in poly_ms and poly_ms.get("stale") is False, "폴리코드팀 줄은 stale=false(04:00 주기 미적용)")
h.close()

# ── 7. SECRETARY_API_KEY 즉시 푸시 ─────────────────────────────────────
h = Harness({"API_KEY": KEY, "ROOM_PIN": PIN, "SECRETARY_API_KEY": "sec_test_key_123"})
r = h.call("/api/token-usage", "POST", JSONH, json.dumps({"member": "김실장", "usage_pct": 33}, ensure_ascii=False))
d = body_of(r)
check(r["status"] == 200 and d.get("pushed_to_secretary") is True, "SECRETARY_API_KEY 있으면 저장 시 즉시 푸시", d.get("pushed_to_secretary"))
check(len(h.fetch_calls) == 1, "푸시 호출 1회", len(h.fetch_calls))
call = h.fetch_calls[0] if h.fetch_calls else {}
check(call.get("url") == "https://kusari-secretary-office.pages.dev/api/status-sync", "푸시 대상 = 비서실 status-sync", call.get("url"))
check((call.get("headers") or {}).get("authorization") == "Bearer sec_test_key_123", "푸시 Authorization = Bearer SECRETARY_API_KEY", call.get("headers"))
try:
    pushed = json.loads(call.get("body") or "{}")
except Exception:  # noqa: BLE001
    pushed = {}
check(pushed == {"staff": [{"id": "kim", "quota_pct": 33}]}, "푸시 본문 staff[{id:'kim', quota_pct:33}]", pushed)
h.fetch_calls.clear()
r = h.call("/api/token-usage", "POST", JSONH, json.dumps({"member": "꼬붕이", "usage_pct": None}, ensure_ascii=False))
pushed = json.loads((h.fetch_calls[0]["body"] if h.fetch_calls else "{}") or "{}")
check(body_of(r).get("pushed_to_secretary") is True and pushed == {"staff": [{"id": "kkobung", "quota_pct": None}]},
      "초기화(null)도 그대로 푸시 → 비서실 쪽 미확인으로 지움", pushed)
h.fetch_calls.clear()
r = h.call("/api/token-usage", "POST", JSONH, json.dumps({"member": "제민이", "usage_pct": 20}, ensure_ascii=False))
check(not h.fetch_calls, "폴리코드팀 저장은 비서실로 푸시하지 않음", h.fetch_calls)
h.close()

# 푸시 실패해도 저장은 성공
h = Harness({"API_KEY": KEY, "ROOM_PIN": PIN, "SECRETARY_API_KEY": "sec_test_key_123"}, fetch_reply={"ok": False, "status": 500, "json": {"ok": False}})
r = h.call("/api/token-usage", "POST", JSONH, json.dumps({"member": "kim", "usage_pct": 44}))
d = body_of(r)
check(r["status"] == 200 and d.get("pushed_to_secretary") is False and d.get("member", {}).get("usage_pct") == 44,
      "푸시 실패해도 저장은 성공 · pushed_to_secretary=false", d.get("pushed_to_secretary"))
h.close()

# ── 정적 확인 ──────────────────────────────────────────────────────────
src = open(os.path.join(ROOT, "_worker.js"), encoding="utf-8").read()
schema = open(os.path.join(ROOT, "schema.sql"), encoding="utf-8").read()
check("token-usage" in src and "ensureTokenUsageTable" in src, "_worker.js: /api/token-usage · ensureTokenUsageTable")
check("create table if not exists token_usage" in schema, "schema.sql: token_usage 테이블 정의")
check("env.SECRETARY_API_KEY" in src, "_worker.js: env.SECRETARY_API_KEY 즉시 푸시 경로")

print("── 코랩스페이스 토큰 사용량 API — 로컬 실행 검사 ──")
for o in oks:
    print("  OK   " + o)
for f in fails:
    print("  FAIL " + f)
print("\n통과 %d · 실패 %d" % (len(oks), len(fails)))
sys.exit(1 if fails else 0)
