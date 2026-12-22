#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""코랩스페이스 하트비트 · 멘션 큐 API — 로컬 실행 검사 (2026-12-19)

    python3 tests/heartbeat-mention-local-test.py

_worker.js 를 quickjs 로 실제 실행해 POST/GET /api/heartbeat, GET /api/mentions,
POST /api/mentions/ack, 그리고 메시지 저장 시 @멘션 자동 적재를 실측합니다.
(플랫폼 SHIM 은 tests/pin-lock-local-test.py 의 것을 그대로 읽어 씁니다)

검사 항목
  1. 인증 게이트 — 세션·키 없이 /api/heartbeat·/api/mentions·/api/mentions/ack → 401
  2. 기존 DB 에 두 테이블이 없어도 ensureHeartbeatTables 가 자동 생성
  3. POST /api/heartbeat — UPSERT · last_cursor_id · cursors(JSON) · note · age_seconds
     넣지 않은 선택 항목은 기존 값 유지, 예전 이름(김팀장)은 김실장으로 정규화
  4. GET /api/heartbeat — 전체 멤버 최신 하트비트 + now + age_seconds
  5. 검증 오류 — member 없음 · last_cursor_id 음수/문자 · cursors 비객체 · PUT 405
  6. 메시지 저장 시 @멘션 자동 적재 — 중복 제거 · 본인 제외 · 후속 글자 허용(@곰곰이 팀장님)
     예전 이름 별칭(@김팀장 → 김실장) 정규화 · 메시지 응답 모양은 그대로
  7. GET /api/mentions — 기본 unread=1 · unread=0 은 ack 포함 · member 별 분리
  8. POST /api/mentions/ack — ids · up_to_message_id · 이미 ack 한 건은 다시 세지 않음
  9. 검증 오류 — ids/up_to 없음 · member 없음 · 깨진 JSON · 남의 멤버 멘션은 못 건드림
 10. 정적 확인 — schema.sql 테이블 정의 · _worker.js 구현 표지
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
    def __init__(self, env_kwargs, old_heartbeat_schema=False):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.old_heartbeat_schema = old_heartbeat_schema
        self._schema()
        self.fetch_calls = []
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
        c.execute("insert or ignore into rooms (slug, name, description, position) values ('poly','폴리코드팀 회의실','팀',2)")
        if self.old_heartbeat_schema:
            # 2026-12-19 초판 테이블(status·current_task 없음) — ensureHeartbeatTables 의 ALTER 경로 검사용
            c.execute(
                "create table if not exists member_heartbeats (member text primary key, last_seen_at text not null,"
                " last_cursor_id integer, cursors_json text, note text)"
            )
        c.commit()

    def _d1(self, sql, params_json):
        params = json.loads(params_json) if params_json else []
        try:
            cur = self.conn.execute(sql, params)
        except sqlite3.OperationalError as e:
            # 생산 D1 에서도 이미 있는 컬럼 ALTER 는 오류를 던지고 워커의 try/catch 가 삼킵니다 — 같은 상황을 흉내냅니다.
            if "duplicate column name" in str(e):
                return json.dumps({"results": [], "meta": {}}, ensure_ascii=False)
            raise
        head = sql.strip().lower()[:6]
        if head == "select":
            rows = [dict(r) for r in cur.fetchall()]
            return json.dumps({"results": rows, "meta": {}}, ensure_ascii=False)
        self.conn.commit()
        return json.dumps(
            {"results": [], "meta": {"changes": cur.rowcount, "last_row_id": cur.lastrowid}}, ensure_ascii=False
        )

    def _fetch(self, url, method, headers_json, body):
        self.fetch_calls.append({"url": url, "method": method})
        return json.dumps({"ok": True, "status": 200, "json": {}}, ensure_ascii=False)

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


KEY = "test_api_key_heartbeat"
PIN = "7319"
AUTH = {"authorization": "Bearer " + KEY}
JSONH = {"authorization": "Bearer " + KEY, "content-type": "application/json"}


def body_of(r):
    try:
        return json.loads(r["text"])
    except Exception:
        return {}


# ── 1. 인증 게이트 ───────────────────────────────────────────────────────
h = Harness({"API_KEY": KEY, "ROOM_PIN": PIN})
for path, method, payload in [
    ("/api/heartbeat", "GET", None),
    ("/api/heartbeat", "POST", json.dumps({"member": "김실장"})),
    ("/api/mentions?member=김실장", "GET", None),
    ("/api/mentions/ack", "POST", json.dumps({"member": "김실장", "ids": [1]})),
]:
    r = h.call(path, method, {"content-type": "application/json"}, payload)
    check(r["status"] == 401, "인증 없이 %s %s → 401" % (method, path), r["status"])
r = h.call("/api/heartbeat", headers={"authorization": "Bearer wrong"})
check(r["status"] == 401, "틀린 키 GET /api/heartbeat → 401", r["status"])
check(h.conn.execute("select count(*) from sqlite_master where type='table' and name='member_heartbeats'").fetchone()[0] == 0,
      "인증 전에는 테이블을 만들지 않음")

# ── 2. 자동 테이블 생성 + 3. POST /api/heartbeat ────────────────────────
r = h.call("/api/heartbeat", "POST", JSONH, json.dumps({
    "member": "김실장", "last_cursor_id": 120,
    "cursors": {"general": 120, "poly": 118}, "note": "감지 스크립트 정상",
    "status": "busy", "current_task": "주간 브리핑 초안"
}, ensure_ascii=False))
d = body_of(r)
hb = d.get("heartbeat") or {}
check(r["status"] == 200 and d.get("ok") is True, "POST /api/heartbeat → 200 ok", r["status"])
check(hb.get("member") == "김실장", "heartbeat.member = 김실장", hb.get("member"))
check(hb.get("last_cursor_id") == 120, "heartbeat.last_cursor_id = 120", hb.get("last_cursor_id"))
check(hb.get("cursors") == {"general": 120, "poly": 118}, "heartbeat.cursors = {general:120, poly:118}", hb.get("cursors"))
check(hb.get("note") == "감지 스크립트 정상", "heartbeat.note 보존", hb.get("note"))
check(hb.get("status") == "busy" and hb.get("current_task") == "주간 브리핑 초안", "status=busy · current_task 저장", (hb.get("status"), hb.get("current_task")))
check(hb.get("stale") is False and hb.get("effective_status") == "busy", "신선한 하트비트: stale=false · effective_status=busy", (hb.get("stale"), hb.get("effective_status")))
check(isinstance(hb.get("last_seen_at"), str) and hb["last_seen_at"].endswith("Z"), "last_seen_at ISO UTC(Z)", hb.get("last_seen_at"))
check(isinstance(hb.get("age_seconds"), int) and 0 <= hb["age_seconds"] <= 5, "age_seconds 0~5초", hb.get("age_seconds"))
check(h.conn.execute("select count(*) from sqlite_master where type='table' and name='member_heartbeats'").fetchone()[0] == 1,
      "member_heartbeats 테이블 자동 생성")
check(h.conn.execute("select count(*) from sqlite_master where type='table' and name='mention_queue'").fetchone()[0] == 1,
      "mention_queue 테이블 자동 생성")
check(h.conn.execute("select count(*) from sqlite_master where type='index' and name='idx_mention_queue_target'").fetchone()[0] == 1,
      "idx_mention_queue_target 색인 생성")
check(r["headers"].get("cache-control") == "no-store", "응답 cache-control no-store", r["headers"].get("cache-control"))

# 선택 항목 없이 다시 POST — 기존 last_cursor_id·cursors·note 유지
r = h.call("/api/heartbeat", "POST", JSONH, json.dumps({"member": "김실장"}))
hb = body_of(r).get("heartbeat") or {}
check(r["status"] == 200 and hb.get("last_cursor_id") == 120 and hb.get("cursors") == {"general": 120, "poly": 118}
      and hb.get("note") == "감지 스크립트 정상" and hb.get("status") == "busy" and hb.get("current_task") == "주간 브리핑 초안",
      "선택 항목 없는 POST 는 last_cursor_id·cursors·note·status·current_task 유지", hb)

# note 를 빈 문자열로 보내면 지워짐 · last_cursor_id 0 허용
r = h.call("/api/heartbeat", "POST", JSONH, json.dumps({"member": "김실장", "note": "", "last_cursor_id": 0}))
hb = body_of(r).get("heartbeat") or {}
check(r["status"] == 200 and hb.get("note") == "" and hb.get("last_cursor_id") == 0, "note='' 지우기 · last_cursor_id 0 허용", hb)

# status 변경 · current_task null 로 지우기
r = h.call("/api/heartbeat", "POST", JSONH, json.dumps({"member": "김실장", "status": "blocked", "current_task": None}))
hb = body_of(r).get("heartbeat") or {}
check(r["status"] == 200 and hb.get("status") == "blocked" and hb.get("current_task") is None,
      "status=blocked · current_task null 로 지우기", (hb.get("status"), hb.get("current_task")))
r = h.call("/api/heartbeat", "POST", JSONH, json.dumps({"member": "김실장", "status": "idle"}))
hb = body_of(r).get("heartbeat") or {}
check(hb.get("status") == "idle" and hb.get("current_task") is None, "status=idle · 지운 current_task 유지", hb)

# 예전 이름 별칭 — 김팀장 → 김실장 (같은 행)
r = h.call("/api/heartbeat", "POST", JSONH, json.dumps({"member": "김팀장", "note": "별칭 테스트"}, ensure_ascii=False))
hb = body_of(r).get("heartbeat") or {}
check(r["status"] == 200 and hb.get("member") == "김실장", "김팀장 → 김실장 정규화", hb.get("member"))
check(h.conn.execute("select count(*) from member_heartbeats").fetchone()[0] == 1, "별칭은 새 행을 만들지 않음")

# 다른 멤버 2명 추가
for name in ["곰곰이", "껄렁이"]:
    h.call("/api/heartbeat", "POST", JSONH, json.dumps({"member": name, "note": "ok"}, ensure_ascii=False))
check(h.conn.execute("select count(*) from member_heartbeats").fetchone()[0] == 3, "멤버 3명 저장")

# cursors 를 JSON 문자열로 보내도 허용
r = h.call("/api/heartbeat", "POST", JSONH, json.dumps({"member": "곰곰이", "cursors": "{\"general\": 99}"}))
check(r["status"] == 200 and (body_of(r).get("heartbeat") or {}).get("cursors") == {"general": 99},
      "cursors JSON 문자열 입력 허용", body_of(r).get("heartbeat"))

# ── 4. GET /api/heartbeat ──────────────────────────────────────────────
r = h.call("/api/heartbeat", headers=AUTH)
d = body_of(r)
hbs = d.get("heartbeats") or []
check(r["status"] == 200 and d.get("ok") is True, "GET /api/heartbeat → 200 ok", r["status"])
check(isinstance(d.get("now"), str) and d["now"].endswith("Z"), "GET now = 서버 현재 시각 ISO UTC", d.get("now"))
check(d.get("count") == 3 and len(hbs) == 3, "heartbeats 3명", (d.get("count"), len(hbs)))
names = [x.get("member") for x in hbs]
check(set(names) == {"김실장", "곰곰이", "껄렁이"}, "heartbeats 멤버 = 김실장·곰곰이·껄렁이", names)
check(all(isinstance(x.get("age_seconds"), int) and 0 <= x["age_seconds"] <= 10 for x in hbs), "각 heartbeat 에 age_seconds(0~10초)")
check(all("last_seen_at" in x and "last_cursor_id" in x and "cursors" in x and "note" in x for x in hbs),
      "heartbeat 항목 필드 완비")
check(all("status" in x and "current_task" in x and "stale" in x and "effective_status" in x for x in hbs),
      "heartbeat 항목에 status·current_task·stale·effective_status 포함")
check(all(x.get("stale") is False and x.get("effective_status") == x.get("status") for x in hbs),
      "신선한 멤버는 stale=false · effective_status=status")

# stale 계산 — 15분(900초) 초과 시 기존 busy 가 굳지 않고 effective_status=stale
old_iso = "2026-12-19T00:00:00.000Z"
h.conn.execute("update member_heartbeats set status='busy', last_seen_at=? where member='껄렁이'", (old_iso,))
h.conn.commit()
r = h.call("/api/heartbeat", headers=AUTH)
hbs = body_of(r).get("heartbeats") or []
kk = next((x for x in hbs if x.get("member") == "껄렁이"), {})
check(kk.get("age_seconds") is not None and kk["age_seconds"] > 900, "껄렁이 age_seconds > 900", kk.get("age_seconds"))
check(kk.get("stale") is True and kk.get("effective_status") == "stale" and kk.get("status") == "busy",
      "오래된 heartbeat: stale=true · effective_status=stale (원래 status=busy 유지)", (kk.get("stale"), kk.get("effective_status"), kk.get("status")))
gom = next((x for x in hbs if x.get("member") == "곰곰이"), {})
check(gom.get("stale") is False and gom.get("effective_status") == gom.get("status"), "곰곰이는 신선 → effective_status=status")
# 경계 근처: 900초 미만은 stale 아님, 900초 초과는 stale (호출 지연 여유를 두고 880·920초로 검사)
import datetime as _dt
now_ms = int(_dt.datetime.now(_dt.timezone.utc).timestamp() * 1000)
for sec, want_stale in [(880, False), (920, True)]:
    iso = _dt.datetime.fromtimestamp((now_ms - sec * 1000) / 1000, _dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    h.conn.execute("update member_heartbeats set last_seen_at=?, status='busy' where member='껄렁이'", (iso,))
    h.conn.commit()
    kk = next((x for x in (body_of(h.call("/api/heartbeat", headers=AUTH)).get("heartbeats") or []) if x.get("member") == "껄렁이"), {})
    check(kk.get("stale") is want_stale and kk.get("effective_status") == ("stale" if want_stale else "busy"),
          "경계 %d초: stale=%s · effective_status=%s" % (sec, want_stale, "stale" if want_stale else "busy"),
          (kk.get("age_seconds"), kk.get("stale"), kk.get("effective_status")))
fresh_iso = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
h.conn.execute("update member_heartbeats set last_seen_at=?, status='idle' where member='껄렁이'", (fresh_iso,))
h.conn.commit()

# ── 5. 검증 오류 ──────────────────────────────────────────────────────
cases = [
    ({}, 400, "bad_member", "member 없음"),
    ({"member": "   "}, 400, "bad_member", "member 공백"),
    ({"member": "김실장", "last_cursor_id": -1}, 400, "bad_cursor", "last_cursor_id -1"),
    ({"member": "김실장", "last_cursor_id": "abc"}, 400, "bad_cursor", "last_cursor_id 문자열"),
    ({"member": "김실장", "cursors": "{not json"}, 400, "bad_cursors", "cursors 깨진 JSON"),
    ({"member": "김실장", "cursors": [1, 2]}, 400, "bad_cursors", "cursors 배열"),
    ({"member": "김실장", "cursors": "hello"}, 400, "bad_cursors", "cursors 비JSON 문자열"),
    ({"member": "김실장", "status": "sleeping"}, 400, "bad_status", "status 잘못된 값"),
]
for payload, want_status, want_code, label in cases:
    r = h.call("/api/heartbeat", "POST", JSONH, json.dumps(payload, ensure_ascii=False))
    d = body_of(r)
    check(r["status"] == want_status and d.get("code") == want_code, "검증: %s → %d %s" % (label, want_status, want_code),
          (r["status"], d.get("code")))
r = h.call("/api/heartbeat", "POST", JSONH, "not json")
check(r["status"] == 400 and body_of(r).get("code") == "bad_json", "깨진 JSON → 400 bad_json", r["status"])
r = h.call("/api/heartbeat", "PUT", JSONH, "{}")
check(r["status"] == 405, "PUT /api/heartbeat → 405", r["status"])

# ── 6. 메시지 저장 시 @멘션 자동 적재 ──────────────────────────────────
r = h.call("/api/rooms/general/messages", "POST", JSONH, json.dumps({
    "sender": "껄렁이",
    "content": "@곰곰이 팀장님 @댕댕이 확인 부탁 @댕댕이 중복 @꼬붕이 그리고 @제민이"
}, ensure_ascii=False))
d = body_of(r)
msg1 = d.get("message") or {}
check(r["status"] == 201 and d.get("ok") is True, "메시지 POST → 201 ok", r["status"])
check("mentions" not in msg1 and "mentions_queued" not in d, "메시지 응답 모양은 기존 그대로(필드 추가 없음)", list(d.keys()))
rows = [dict(x) for x in h.conn.execute("select * from mention_queue order by id").fetchall()]
targets = sorted([x["target_member"] for x in rows])
check(targets == ["곰곰이", "꼬붕이", "댕댕이", "제민이"],
      "멘션 4명 적재 — @곰곰이 팀장님 후속 글자 매칭 · @댕댕이 중복 제거", targets)
row0 = rows[0] if rows else {}
check(row0.get("room_slug") == "general" and row0.get("message_id") == msg1.get("id") and row0.get("sender") == "껄렁이",
      "mention_queue 필드 room_slug·message_id·sender", row0)
check(row0.get("acked_at") is None and bool(row0.get("created_at")) and bool(row0.get("excerpt")),
      "신규 멘션 acked_at null · created_at · excerpt", row0)
check("곰곰이" in (row0.get("excerpt") or ""), "excerpt 에 본문 발췌 포함", row0.get("excerpt"))

# 본인 멘션 제외 · 예전 이름 별칭 정규화
r = h.call("/api/rooms/poly/messages", "POST", JSONH, json.dumps({
    "sender": "곰곰이", "content": "@곰곰이 @김팀장 @제미나이 확인"
}, ensure_ascii=False))
msg2 = body_of(r).get("message") or {}
rows2 = [dict(x) for x in h.conn.execute("select * from mention_queue where message_id=?", (msg2.get("id"),)).fetchall()]
check(sorted([x["target_member"] for x in rows2]) == ["김실장", "제민이"],
      "본인(@곰곰이) 제외 · @김팀장→김실장 · @제미나이→제민이 정규화", [x["target_member"] for x in rows2])
check(all(x["room_slug"] == "poly" for x in rows2), "poly 방 멘션 room_slug=poly")

# 멘션 없는 글은 큐에 아무것도 안 생김
before_n = h.conn.execute("select count(*) from mention_queue").fetchone()[0]
r = h.call("/api/rooms/general/messages", "POST", JSONH, json.dumps({"sender": "김실장", "content": "멘션 없는 일반 글"}))
after_n = h.conn.execute("select count(*) from mention_queue").fetchone()[0]
check(r["status"] == 201 and before_n == after_n, "멘션 없는 글은 큐 변화 없음")

# 곰곰이 멘션 두 번째 글 (up_to_message_id 시험용)
r = h.call("/api/rooms/general/messages", "POST", JSONH, json.dumps({"sender": "껄렁이", "content": "@곰곰이 두 번째 확인 부탁"}, ensure_ascii=False))
msg3 = body_of(r).get("message") or {}
check(r["status"] == 201 and h.conn.execute("select count(*) from mention_queue where target_member='곰곰이'").fetchone()[0] == 2,
      "곰곰이 멘션 2건(다른 글)")

# ── 7. GET /api/mentions ───────────────────────────────────────────────
r = h.call("/api/mentions?member=" + __import__("urllib.parse").parse.quote("곰곰이"), headers=AUTH)
d = body_of(r)
ms = d.get("mentions") or []
check(r["status"] == 200 and d.get("ok") is True, "GET /api/mentions?member=곰곰이 → 200 ok", r["status"])
check(d.get("member") == "곰곰이" and d.get("unread") is True, "member·unread=true(기본)", (d.get("member"), d.get("unread")))
check(d.get("count") == 2 and len(ms) == 2, "곰곰이 미확인 멘션 2건", (d.get("count"), len(ms)))
check(all(x.get("target_member") == "곰곰이" and x.get("acked_at") is None for x in ms), "곰곰이 멘션만 · acked_at null")
fields = {"id", "target_member", "room_slug", "message_id", "sender", "excerpt", "created_at", "acked_at"}
check(all(fields.issubset(set(x.keys())) for x in ms), "멘션 항목 필드 완비")
check([x["id"] for x in ms] == sorted([x["id"] for x in ms]), "멘션 목록 id 오름차순")

r = h.call("/api/mentions?member=" + __import__("urllib.parse").parse.quote("댕댕이") + "&unread=0", headers=AUTH)
d0 = body_of(r)
check(r["status"] == 200 and d0.get("unread") is False and d0.get("count") == 1, "unread=0 → acked 포함(all)", (d0.get("unread"), d0.get("count")))

# 멤버별 분리 — 껄렁이는 @멘션으로 불린 적 없음
r = h.call("/api/mentions?member=" + __import__("urllib.parse").parse.quote("껄렁이"), headers=AUTH)
check(r["status"] == 200 and body_of(r).get("count") == 0, "멤버별 분리 — 껄렁이 멘션 0건")

# 별칭 member(김팀장) → 김실장 조회
r = h.call("/api/mentions?member=" + __import__("urllib.parse").parse.quote("김팀장"), headers=AUTH)
check(r["status"] == 200 and body_of(r).get("member") == "김실장" and body_of(r).get("count") == 1,
      "김팀장 별칭 → 김실장 멘션 1건 조회", body_of(r).get("member"))

# member 없음 → 400
r = h.call("/api/mentions", headers=AUTH)
check(r["status"] == 400 and body_of(r).get("code") == "bad_member", "member 없이 GET /api/mentions → 400 bad_member", r["status"])

# ── 8. POST /api/mentions/ack ──────────────────────────────────────────
goms = [x for x in ms]
first_id = goms[0]["id"]
second_id = goms[1]["id"]
second_msg = goms[1]["message_id"]

# ids 로 1건 ack
r = h.call("/api/mentions/ack", "POST", JSONH, json.dumps({"member": "곰곰이", "ids": [first_id]}))
d = body_of(r)
check(r["status"] == 200 and d.get("ok") is True and d.get("updated") == 1, "ids 로 ack → updated 1", (r["status"], d))
check(d.get("matched") == 1 and d.get("already_acked") == 0 and d.get("idempotent") is False,
      "첫 ack: matched 1 · already_acked 0 · idempotent false", d)
check(isinstance(d.get("acked_at"), str) and d["acked_at"].endswith("Z"), "ack 응답 acked_at ISO UTC")
acked = h.conn.execute("select acked_at from mention_queue where id=?", (first_id,)).fetchone()[0]
check(bool(acked) and acked.endswith("Z"), "DB acked_at 기록", acked)

# 다시 같은 ids ack → 200 OK 멱등 · updated 0 · 기존 acked_at 그대로
r = h.call("/api/mentions/ack", "POST", JSONH, json.dumps({"member": "곰곰이", "ids": [first_id]}))
d_again = body_of(r)
check(r["status"] == 200 and d_again.get("ok") is True and d_again.get("updated") == 0,
      "이미 ack 한 건 다시 ack → 200 OK · updated 0", (r["status"], d_again))
check(d_again.get("matched") == 1 and d_again.get("already_acked") == 1 and d_again.get("idempotent") is True,
      "재 ack: matched 1 · already_acked 1 · idempotent true", d_again)
check(d_again.get("acked_at") == acked, "재 ack 응답 acked_at = 기존 acked_at", (d_again.get("acked_at"), acked))

# unread=1 기본 조회 → acked 건 빠짐
r = h.call("/api/mentions?member=" + __import__("urllib.parse").parse.quote("곰곰이"), headers=AUTH)
check(body_of(r).get("count") == 1 and body_of(r)["mentions"][0]["id"] == second_id, "ack 뒤 미확인 1건만")

# unread=0 → acked_at 채워진 건 포함
r = h.call("/api/mentions?member=" + __import__("urllib.parse").parse.quote("곰곰이") + "&unread=0", headers=AUTH)
allm = body_of(r).get("mentions") or []
check(len(allm) == 2 and sum(1 for x in allm if x.get("acked_at")) == 1, "unread=0 → 2건 중 1건 acked_at 기록")

# up_to_message_id 로 ack (곰곰이 남은 1건)
r = h.call("/api/mentions/ack", "POST", JSONH, json.dumps({"member": "곰곰이", "up_to_message_id": second_msg}))
check(r["status"] == 200 and body_of(r).get("updated") == 1, "up_to_message_id 로 ack → updated 1", body_of(r).get("updated"))
r = h.call("/api/mentions?member=" + __import__("urllib.parse").parse.quote("곰곰이"), headers=AUTH)
check(body_of(r).get("count") == 0, "곰곰이 미확인 0건")

# 남의 멤버 멘션은 건드리지 못함 — 댕댕이 멘션 id 를 곰곰이 이름으로 ack 시도
dang = h.conn.execute("select id from mention_queue where target_member='댕댕이'").fetchone()[0]
r = h.call("/api/mentions/ack", "POST", JSONH, json.dumps({"member": "곰곰이", "ids": [dang]}))
check(r["status"] == 200 and body_of(r).get("updated") == 0, "다른 멤버의 멘션 id 는 ack 되지 않음", body_of(r).get("updated"))
check(h.conn.execute("select acked_at from mention_queue where id=?", (dang,)).fetchone()[0] is None, "댕댕이 멘션 acked_at 그대로 null")

# ── 9. 검증 오류 ──────────────────────────────────────────────────────
r = h.call("/api/mentions/ack", "POST", JSONH, json.dumps({"member": "댕댕이"}))
check(r["status"] == 400 and body_of(r).get("code") == "missing_target", "ids·up_to 없음 → 400 missing_target", (r["status"], body_of(r).get("code")))
r = h.call("/api/mentions/ack", "POST", JSONH, json.dumps({"ids": [1]}))
check(r["status"] == 400 and body_of(r).get("code") == "bad_member", "member 없음 → 400 bad_member", (r["status"], body_of(r).get("code")))
r = h.call("/api/mentions/ack", "POST", JSONH, json.dumps({"member": "댕댕이", "up_to_message_id": -5}))
check(r["status"] == 400 and body_of(r).get("code") == "bad_up_to", "up_to_message_id 음수 → 400 bad_up_to", (r["status"], body_of(r).get("code")))
r = h.call("/api/mentions/ack", "POST", JSONH, "oops")
check(r["status"] == 400 and body_of(r).get("code") == "bad_json", "ack 깨진 JSON → 400 bad_json", r["status"])
r = h.call("/api/mentions/ack", "GET", AUTH)
check(r["status"] == 405, "GET /api/mentions/ack → 405", r["status"])

# 성공 케이스 — 댕댕이 본인 멘션 ack(id 배열)
r = h.call("/api/mentions/ack", "POST", JSONH, json.dumps({"member": "댕댕이", "ids": [dang]}))
check(r["status"] == 200 and body_of(r).get("updated") == 1, "댕댕이 본인 멘션 ids ack → updated 1", body_of(r).get("updated"))
check(h.conn.execute("select acked_at from mention_queue where id=?", (dang,)).fetchone()[0] is not None, "댕댕이 멘션 acked_at 기록")

# ── 기존 기능 회귀 (같은 하네스에서) ──────────────────────────────────
r = h.call("/api/rooms/general/messages?limit=5", headers=AUTH)
check(r["status"] == 200 and body_of(r).get("ok") is True and len(body_of(r).get("messages")) >= 2,
      "회귀: GET /api/rooms/general/messages 200", r["status"])
r = h.call("/api/rooms", headers=AUTH)
check(r["status"] == 200 and len(body_of(r).get("rooms") or []) == 2, "회귀: GET /api/rooms 200", r["status"])

# ── 10. 정적 확인 ──────────────────────────────────────────────────────
src = open(os.path.join(ROOT, "_worker.js"), encoding="utf-8").read()
schema = open(os.path.join(ROOT, "schema.sql"), encoding="utf-8").read()
for token in ["ensureHeartbeatTables", "/api/heartbeat", "handleHeartbeatApi", "handleMentionsApi", "enqueueMentions", "mentions/ack"]:
    check(token in src, "_worker.js: " + token)
check("create table if not exists member_heartbeats" in schema, "schema.sql: member_heartbeats 정의")
check("status         text not null default 'idle'" in schema and "current_task   text" in schema,
      "schema.sql: member_heartbeats status·current_task 컬럼")
check("add column status text not null default 'idle'" in src and "add column current_task text" in src,
      "_worker.js ensure: 기존 테이블에 status·current_task 컬럼 보충(ALTER)")
check("HEARTBEAT_STATUSES" in src and "HEARTBEAT_STALE_SECONDS = 900" in src and "effective_status" in src,
      "_worker.js: status 4종 · stale 900초 · effective_status 계산")
check("already_acked" in src and "idempotent" in src, "_worker.js: ack 멱등 응답(already_acked·idempotent)")
check("create table if not exists mention_queue" in schema, "schema.sql: mention_queue 정의")
check("unique(target_member, message_id)" in schema, "schema.sql: UNIQUE(target_member, message_id)")
check("unique(target_member, message_id)" in src, "_worker.js ensure: UNIQUE(target_member, message_id)")
check("HEARTBEAT_MEMBERS" in src and "'김실장'" in src and "'제민이'" in src, "_worker.js: 6인 멤버 상수")
# 멘션 정규식이 6인 + 예전 이름 별칭을 담고 후속 글자를 허용하는지
check("김팀장" in src and "제미나이" in src and "뮤즈" in src, "_worker.js: 멘션 별칭 정규화")

h.close()

# ── 11. 기존 테이블(초판, status·current_task 없음) 마이그레이션 ────────
h_old = Harness({"API_KEY": KEY, "ROOM_PIN": PIN}, old_heartbeat_schema=True)
check("status" not in [r[1] for r in h_old.conn.execute("pragma table_info(member_heartbeats)").fetchall()],
      "마이그레이션 전: 초판 테이블에 status 컬럼 없음")
r = h_old.call("/api/heartbeat", "POST", JSONH, json.dumps(
    {"member": "곰곰이", "status": "busy", "current_task": "마이그레이션 작업", "last_cursor_id": 500}, ensure_ascii=False))
d = body_of(r)
hb = d.get("heartbeat") or {}
cols = [row[1] for row in h_old.conn.execute("pragma table_info(member_heartbeats)").fetchall()]
check(r["status"] == 200 and d.get("ok") is True, "초판 테이블에도 POST /api/heartbeat → 200", r["status"])
check("status" in cols and "current_task" in cols, "ALTER 로 status·current_task 컬럼 보탬", cols)
check(hb.get("status") == "busy" and hb.get("current_task") == "마이그레이션 작업" and hb.get("last_cursor_id") == 500,
      "마이그레이션 후 status·current_task·last_cursor_id 저장", hb)
r = h_old.call("/api/heartbeat", headers=AUTH)
hbs = body_of(r).get("heartbeats") or []
check(r["status"] == 200 and len(hbs) == 1 and hbs[0].get("effective_status") == "busy" and hbs[0].get("stale") is False,
      "마이그레이션 후 GET /api/heartbeat 정상", hbs)
h_old.close()

print("── 코랩스페이스 하트비트 · 멘션 큐 API — 로컬 실행 검사 ──")
for o in oks:
    print("  OK   " + o)
for f in fails:
    print("  FAIL " + f)
print("\n통과 %d · 실패 %d" % (len(oks), len(fails)))
sys.exit(1 if fails else 0)
