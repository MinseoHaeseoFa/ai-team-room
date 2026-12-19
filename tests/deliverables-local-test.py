#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""코랩스페이스 대용량 분할 업로드 납품함 API — 로컬 실행 검사 (2026-12-19)

    python3 tests/deliverables-local-test.py

_worker.js 를 quickjs 로 실제 실행해 /api/deliverables/* 를 실측합니다.
(플랫폼 SHIM 은 tests/pin-lock-local-test.py 의 것을 읽고, ReadableStream 응답 스트림을
 받아낼 수 있게 Response·__invoke 만 덧입힙니다)

검사 항목
  1. 인증 게이트 — 세션·키 없이 init·chunk·complete·목록·다운로드·삭제 → 401, 인증 전에는 테이블도 만들지 않음
  2. 기존 DB 에 테이블이 없어도 ensureDeliverableTables 가 deliverables·deliverable_chunks·색인 자동 생성
  3. 허용 확장자 19종(영상·오디오·문서·이미지·압축·한글 포함) init 201 · 허용 외 확장자(.exe·.bat·.sh·.js·확장자 없음) 400 bad_extension
  4. init 검증 — filename·total_size·total_chunks(최소 청크 수 포함)·sha256·task_id·sender · 50MB 초과 413 · GET 405
  5. 멀티청크 업로드 → complete → 목록 → 스트리밍 다운로드(바이트·SHA-256 일치, pull 2개씩 묶음 확인)
     · Content-Disposition 원파일명(한글 RFC 5987) · ?download=1 강제 첨부 · HEAD · Content-Length
  6. 누락 청크 400 missing_chunks(목록 포함) · 크기 합계 불일치 400 size_mismatch · 미완료 다운로드 409
  7. 청크 멱등·덮어쓰기(같은 인덱스 다시 올리면 교체) · 공백·줄바꿈 섞인 base64 정규화 · 완료 후 청크 409
  8. 청크 검증 — 범위 밖 인덱스 · 잘못된 base64 · 빈 청크 · 700KB 경계(716800 통과 / 716801 → 413) · 없는 납품 404
  9. DELETE — 납품+청크 삭제(chunks_deleted) · 목록·다운로드에서 사라짐 · 다시 DELETE 404 · 잘못된 id 404
 10. task_id 필터 목록 · sender 별칭(김팀장 → 김실장) 정규화 · 완료 전 납품은 목록에 없음
 11. 세션 쿠키 인증(목록·다운로드) · 다른 Origin 세션 POST 403 origin_mismatch
 12. /api/guide · /api/docs · /api/guide?format=json 에 대용량 납품함 사용법(init→chunk→complete) 포함
 13. 기존 messages/attachments 동작 회귀 없음 · schema.sql 테이블 정의 · _worker.js 스트리밍 구현 표지
"""
import base64
import hashlib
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

# ReadableStream + 스트림 본문을 그대로 받는 Response·__invoke 로 덧입힙니다.
STREAM_SHIM = r"""
(function(){
  function ReadableStream(source){
    source = source || {};
    this.__source = source;
    this.__st = { closed: false, error: null, chunks: [] };
    var st = this.__st;
    this.__controller = {
      enqueue: function(chunk){ st.chunks.push(chunk); },
      close: function(){ st.closed = true; },
      error: function(e){ st.error = e; st.closed = true; }
    };
  }
  ReadableStream.prototype.__collect = function(){
    var self = this, st = this.__st, pulls = 0;
    function step(){
      if (st.closed) return Promise.resolve();
      if (pulls > 5000) { st.error = new Error('stream_too_many_pulls'); st.closed = true; return Promise.resolve(); }
      pulls++;
      var p;
      try { p = self.__source.pull ? self.__source.pull(self.__controller) : null; }
      catch (e) { st.error = e; st.closed = true; return Promise.resolve(); }
      return Promise.resolve(p).then(step, function(e){ st.error = e; st.closed = true; });
    }
    return step().then(function(){
      if (st.error) throw st.error;
      var parts = [], total = 0, i, j;
      for (i = 0; i < st.chunks.length; i++){
        var c = st.chunks[i];
        total += c.length;
        for (j = 0; j < c.length; j += 4096){
          var piece = c.subarray ? c.subarray(j, j + 4096) : Array.prototype.slice.call(c, j, j + 4096);
          parts.push(String.fromCharCode.apply(null, piece));
        }
      }
      var bin = parts.join('');
      return { bytes_b64: globalThis.btoa(bin), bytes_len: total, pulls: pulls };
    });
  };
  globalThis.ReadableStream = ReadableStream;

  // Response — body 를 문자열로 강제 변환하지 않고 그대로 둡니다(ReadableStream 보존).
  function Response2(body, init){
    init = init || {};
    this.status = init.status === undefined ? 200 : init.status;
    this.headers = init.headers instanceof Headers ? init.headers : new Headers(init.headers || {});
    this.body = body == null ? '' : body;
    this.ok = this.status >= 200 && this.status < 300;
    this.type = 'basic';
  }
  Response2.prototype.text = function(){ return Promise.resolve(String(this.body)); };
  Response2.prototype.json = function(){
    try { return Promise.resolve(JSON.parse(this.body)); }
    catch (e) { return Promise.reject(e); }
  };
  Response2.prototype.clone = function(){
    return new Response2(this.body, { status: this.status, headers: this.headers });
  };
  globalThis.Response = Response2;

  globalThis.__invoke = function(worker, env, ctx, spec){
    globalThis.__state = { done: false, value: null, error: null };
    try {
      var req = new Request(spec.url, { method: spec.method || 'GET', headers: spec.headers || {}, body: spec.body || null });
      Promise.resolve(worker.fetch(req, env, ctx)).then(
        function(res){
          var headers = {};
          var entries = res.headers && res.headers.entries ? res.headers.entries() : [];
          for (var i = 0; i < entries.length; i++) headers[entries[i][0]] = entries[i][1];
          var body = res.body;
          if (body && typeof body === 'object' && typeof body.__collect === 'function') {
            body.__collect().then(
              function(out){
                globalThis.__state.done = true;
                globalThis.__state.value = {
                  status: res.status, headers: headers, text: '',
                  bytes_b64: out.bytes_b64, bytes_len: out.bytes_len, stream_pulls: out.pulls
                };
              },
              function(err){
                globalThis.__state.done = true;
                globalThis.__state.error = 'stream: ' + String((err && err.message) || err);
              }
            );
            return;
          }
          globalThis.__state.done = true;
          globalThis.__state.value = {
            status: res.status, headers: headers,
            text: typeof body === 'string' ? body : (body == null ? '' : String(body))
          };
        },
        function(err){
          globalThis.__state.done = true;
          globalThis.__state.error = String((err && err.stack) || err);
        }
      );
    } catch (e) {
      globalThis.__state.done = true;
      globalThis.__state.error = String((e && e.stack) || e);
    }
  };
})();
"""


class Harness:
    def __init__(self, env_kwargs):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self._schema()
        self.ctx = quickjs.Context()
        self.ctx.add_callable("__d1", self._d1)
        src = open(os.path.join(ROOT, "_worker.js"), encoding="utf-8").read()
        src = src.replace("export default {", "globalThis.__worker = {", 1)
        self.ctx.eval(SHIM)
        self.ctx.eval(STREAM_SHIM)
        self.ctx.eval(src)

        env = dict(env_kwargs)
        env_json = json.dumps({k: v for k, v in env.items() if k != "DB"})
        self.ctx.eval("globalThis.__env = %s;" % env_json)
        self.ctx.eval("globalThis.__env.DB = globalThis.__makeDb();")
        self.ctx.eval("globalThis.__ctx = { waitUntil: function(){} };")

    def _schema(self):
        c = self.conn
        # 2026-12-19 이전부터 쓰던 DB — deliverables 테이블은 아직 없습니다.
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

    def call(self, path, method="GET", headers=None, body=None, host="http://local.test"):
        spec = {"url": host + path, "method": method, "headers": headers or {}, "body": body}
        self.ctx.eval("globalThis.__invoke(globalThis.__worker, globalThis.__env, globalThis.__ctx, %s);" % json.dumps(spec, ensure_ascii=False))
        for _ in range(200000):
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


KEY = "test_api_key_deliverables"
PIN = "7319"
AUTH = {"authorization": "Bearer " + KEY}
JSONH = {"authorization": "Bearer " + KEY, "content-type": "application/json"}
HEX32 = "a" * 32


def body_of(r):
    try:
        return json.loads(r["text"])
    except Exception:
        return {}


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def sha256hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def table_exists(h, name):
    return h.conn.execute("select count(*) from sqlite_master where type='table' and name=?", (name,)).fetchone()[0] == 1


def index_exists(h, name):
    return h.conn.execute("select count(*) from sqlite_master where type='index' and name=?", (name,)).fetchone()[0] == 1


# ── 1. 인증 게이트 ───────────────────────────────────────────────────────
h = Harness({"API_KEY": KEY, "ROOM_PIN": PIN})
for path, method, payload in [
    ("/api/deliverables/init", "POST", json.dumps({"filename": "a.mp4", "total_size": 10, "total_chunks": 1, "sender": "김실장"})),
    ("/api/deliverables/%s/chunk" % HEX32, "POST", json.dumps({"chunk_index": 0, "data_base64": "AAAA"})),
    ("/api/deliverables/%s/complete" % HEX32, "POST", None),
    ("/api/deliverables", "GET", None),
    ("/api/deliverables/%s" % HEX32, "GET", None),
    ("/api/deliverables/%s" % HEX32, "DELETE", None),
]:
    r = h.call(path, method, {"content-type": "application/json"}, payload)
    check(r["status"] == 401, "인증 없이 %s %s → 401" % (method, path), r["status"])
r = h.call("/api/deliverables", headers={"authorization": "Bearer wrong"})
check(r["status"] == 401, "틀린 키 GET /api/deliverables → 401", r["status"])
check(not table_exists(h, "deliverables") and not table_exists(h, "deliverable_chunks"),
      "인증 전에는 납품함 테이블을 만들지 않음")

# ── 2. 자동 테이블 생성 ─────────────────────────────────────────────────
r = h.call("/api/deliverables", headers=AUTH)
d = body_of(r)
check(r["status"] == 200 and d.get("ok") is True, "GET /api/deliverables → 200 ok", r["status"])
check(d.get("count") == 0 and d.get("deliverables") == [], "빈 목록: count 0 · deliverables []", d)
check(table_exists(h, "deliverables"), "deliverables 테이블 자동 생성")
check(table_exists(h, "deliverable_chunks"), "deliverable_chunks 테이블 자동 생성")
check(index_exists(h, "idx_deliverables_status"), "idx_deliverables_status 색인 생성")
check(index_exists(h, "idx_deliverables_task"), "idx_deliverables_task 색인 생성")
check(r["headers"].get("cache-control") == "no-store", "응답 cache-control no-store", r["headers"].get("cache-control"))
cols = [x["name"] for x in h.conn.execute("pragma table_info(deliverables)").fetchall()]
check(cols == ["id", "task_id", "sender", "filename", "mime_type", "total_size", "total_chunks", "sha256", "status", "created_at", "completed_at"],
      "deliverables 컬럼 구성이 명세와 일치", cols)
ccols = [x["name"] for x in h.conn.execute("pragma table_info(deliverable_chunks)").fetchall()]
check(ccols == ["deliverable_id", "chunk_index", "data_base64", "size"], "deliverable_chunks 컬럼 구성", ccols)
pk = [x["name"] for x in sorted(h.conn.execute("pragma table_info(deliverable_chunks)").fetchall(), key=lambda c: c["pk"]) if x["pk"]]
check(pk == ["deliverable_id", "chunk_index"], "deliverable_chunks PK = (deliverable_id, chunk_index)", pk)

# ── 3. 허용 확장자 19종 ─────────────────────────────────────────────────
EXPECT_MIME = {
    "mp4": "video/mp4", "mov": "video/quicktime", "webm": "video/webm",
    "mp3": "audio/mpeg", "wav": "audio/wav", "m4a": "audio/mp4",
    "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp",
    "gif": "image/gif", "svg": "image/svg+xml", "html": "text/html; charset=utf-8",
    "md": "text/markdown; charset=utf-8", "json": "application/json; charset=utf-8",
    "zip": "application/zip", "hwpx": "application/hwp+zip", "hwp": "application/x-hwp", "pdf": "application/pdf",
}
for ext, want_mime in EXPECT_MIME.items():
    r = h.call("/api/deliverables/init", "POST", JSONH, json.dumps({
        "filename": "테스트." + ext, "mime_type": "application/octet-stream", "total_size": 100, "total_chunks": 1, "sender": "김실장"
    }, ensure_ascii=False))
    d = body_of(r)
    dl = d.get("deliverable") or {}
    ok = (r["status"] == 201 and d.get("ok") is True and dl.get("mime_type") == want_mime
          and dl.get("status") == "uploading" and dl.get("filename") == "테스트." + ext
          and isinstance(d.get("deliverable_id"), str) and len(d["deliverable_id"]) == 32)
    check(ok, "허용 확장자 .%s → 201 · mime %s" % (ext, want_mime), (r["status"], dl.get("mime_type"), d.get("code")))
    if ext == "mp4":
        check(d.get("chunk_max_bytes") == 700 * 1024, "init 응답 chunk_max_bytes = 716800", d.get("chunk_max_bytes"))
        check(d.get("upload_url") == "/api/deliverables/%s/chunk" % d["deliverable_id"], "init 응답 upload_url", d.get("upload_url"))
        check(d.get("complete_url") == "/api/deliverables/%s/complete" % d["deliverable_id"], "init 응답 complete_url", d.get("complete_url"))

for bad_name in ["virus.exe", "run.bat", "script.sh", "app.js", "index.php", "noext", "trailingdot."]:
    r = h.call("/api/deliverables/init", "POST", JSONH, json.dumps({
        "filename": bad_name, "total_size": 100, "total_chunks": 1, "sender": "김실장"
    }, ensure_ascii=False))
    d = body_of(r)
    check(r["status"] == 400 and d.get("code") == "bad_extension", "허용 외 확장자 %s → 400 bad_extension" % bad_name,
          (r["status"], d.get("code")))
check(h.conn.execute("select count(*) from deliverables").fetchone()[0] == len(EXPECT_MIME),
      "허용 19종만 deliverables 행 생성(%d)" % len(EXPECT_MIME))

# ── 4. init 검증 ─────────────────────────────────────────────────────────
base = {"filename": "ok.mp4", "total_size": 1000, "total_chunks": 1, "sender": "김실장"}


def init_with(**kw):
    payload = dict(base)
    payload.update(kw)
    for k in [k for k, v in payload.items() if v is _DROP]:
        payload.pop(k)
    return h.call("/api/deliverables/init", "POST", JSONH, json.dumps(payload, ensure_ascii=False))


_DROP = object()
cases = [
    (init_with(filename=_DROP), 400, "bad_filename", "filename 없음"),
    (init_with(filename="   "), 400, "bad_filename", "filename 공백"),
    (init_with(total_size=0), 400, "bad_total_size", "total_size 0"),
    (init_with(total_size=-5), 400, "bad_total_size", "total_size 음수"),
    (init_with(total_size="abc"), 400, "bad_total_size", "total_size 문자열"),
    (init_with(total_size=1000, total_chunks=0), 400, "bad_total_chunks", "total_chunks 0"),
    (init_with(total_size=1000, total_chunks=2000), 400, "bad_total_chunks", "total_chunks 2000(상한 초과)"),
    (init_with(total_size=1000, total_chunks=1.5), 400, "bad_total_chunks", "total_chunks 소수"),
    (init_with(total_size=800 * 1024, total_chunks=1), 400, "bad_total_chunks", "total_chunks 너무 적음(800KB 에 1청크)"),
    (init_with(sha256="xyz"), 400, "bad_sha256", "sha256 형식 오류"),
    (init_with(task_id=0), 400, "bad_task_id", "task_id 0"),
    (init_with(task_id="abc"), 400, "bad_task_id", "task_id 문자열"),
    (init_with(sender=_DROP), 400, "bad_sender", "sender 없음"),
    (init_with(sender="가" * 30), 400, "bad_sender", "sender 24자 초과"),
]
for r, want_status, want_code, label in cases:
    d = body_of(r)
    check(r["status"] == want_status and d.get("code") == want_code, "init 검증: %s → %d %s" % (label, want_status, want_code),
          (r["status"], d.get("code")))
r = h.call("/api/deliverables/init", "POST", JSONH, json.dumps({
    "filename": "big.mp4", "total_size": 50 * 1024 * 1024 + 1, "total_chunks": 80, "sender": "김실장"
}))
d = body_of(r)
check(r["status"] == 413 and d.get("code") == "too_large", "50MB 초과 init → 413 too_large", (r["status"], d.get("code")))
r = h.call("/api/deliverables/init", "POST", JSONH, json.dumps({
    "filename": "exact.mp4", "total_size": 50 * 1024 * 1024, "total_chunks": 76, "sender": "김실장"
}))
check(r["status"] == 201, "정확히 50MB(76청크) init → 201 허용", r["status"])
r = h.call("/api/deliverables/init", "GET", AUTH)
check(r["status"] == 405, "GET /api/deliverables/init → 405", r["status"])
r = h.call("/api/deliverables/init", "POST", JSONH, "not json")
check(r["status"] == 400 and body_of(r).get("code") == "bad_json", "init 깨진 JSON → 400 bad_json", r["status"])
r = h.call("/api/deliverables/init", "POST", JSONH, "[]")
check(r["status"] == 400 and body_of(r).get("code") == "bad_json", "init JSON 배열 → 400 bad_json", r["status"])

# ── 5. 멀티청크 업로드 → complete → 목록 → 다운로드 ───────────────────────
A = bytes((i * 7 + 3) % 256 for i in range(200000))          # 청크 0
B = bytes((i * 13 + 5) % 256 for i in range(150000))         # 청크 1
C = bytes((i * 29 + 11) % 256 for i in range(4321))          # 청크 2 (마지막 · 작음)
ORIG = A + B + C
SHA = sha256hex(ORIG)
r = h.call("/api/deliverables/init", "POST", JSONH, json.dumps({
    "filename": "브리핑 영상 최종.mp4", "mime_type": "application/octet-stream", "total_size": len(ORIG),
    "total_chunks": 3, "sha256": SHA.upper(), "task_id": 7, "sender": "댕댕이"
}, ensure_ascii=False))
d = body_of(r)
mid = d.get("deliverable_id")
dl = d.get("deliverable") or {}
check(r["status"] == 201 and d.get("ok") is True and isinstance(mid, str) and len(mid) == 32,
      "멀티청크 init → 201 deliverable_id(32 hex)", (r["status"], mid))
check(dl.get("status") == "uploading" and dl.get("completed_at") is None, "init 직후 status=uploading · completed_at null", dl)
check(dl.get("sender") == "댕댕이" and dl.get("task_id") == 7, "init 응답 sender·task_id 보존", (dl.get("sender"), dl.get("task_id")))
check(dl.get("sha256") == SHA.lower(), "sha256 소문자 정규화 저장", dl.get("sha256"))
check(dl.get("mime_type") == "video/mp4", "mime_type 은 확장자 기준(video/mp4)", dl.get("mime_type"))
check(dl.get("download_url") == "/api/deliverables/" + mid, "download_url 제공", dl.get("download_url"))
check(dl.get("total_size") == len(ORIG) and dl.get("total_chunks") == 3, "total_size·total_chunks 보존", (dl.get("total_size"), dl.get("total_chunks")))

# 완료 전: 목록에 없음 · 다운로드 409 · complete 400 missing [0,1,2]
d = body_of(h.call("/api/deliverables", headers=AUTH))
check(mid not in [x.get("id") for x in d.get("deliverables", [])], "업로드 중 납품은 완료 목록에 없음")
r = h.call("/api/deliverables/" + mid, headers=AUTH)
check(r["status"] == 409 and body_of(r).get("code") == "not_completed", "미완료 납품 다운로드 → 409 not_completed", r["status"])
r = h.call("/api/deliverables/" + mid + "/complete", "POST", JSONH, "{}")
d = body_of(r)
check(r["status"] == 400 and d.get("code") == "missing_chunks" and d.get("missing_chunks") == [0, 1, 2],
      "청크 0개 complete → 400 missing_chunks [0,1,2]", (r["status"], d.get("missing_chunks")))

# 청크 0, 1 업로드
r = h.call("/api/deliverables/" + mid + "/chunk", "POST", JSONH, json.dumps({"chunk_index": 0, "data_base64": b64(A)}))
d = body_of(r)
check(r["status"] == 200 and d.get("ok") is True and d.get("chunk_index") == 0 and d.get("size") == len(A),
      "청크 0 업로드 → 200 · size 200000", (r["status"], d.get("size")))
check(d.get("received_chunks") == 1 and d.get("received_bytes") == len(A) and d.get("total_chunks") == 3 and d.get("total_size") == len(ORIG),
      "청크 0 응답 진행률 필드", d)
r = h.call("/api/deliverables/" + mid + "/chunk", "POST", JSONH, json.dumps({"chunk_index": 1, "data_base64": b64(B)}))
d = body_of(r)
check(r["status"] == 200 and d.get("received_chunks") == 2 and d.get("received_bytes") == len(A) + len(B),
      "청크 1 업로드 → received_chunks 2", d)
r = h.call("/api/deliverables/" + mid + "/complete", "POST", JSONH, "{}")
d = body_of(r)
check(r["status"] == 400 and d.get("code") == "missing_chunks" and d.get("missing_chunks") == [2]
      and d.get("received_chunks") == 2 and d.get("total_chunks") == 3,
      "청크 2 누락 complete → 400 missing_chunks [2]", (r["status"], d.get("missing_chunks")))

# 청크 1 다시 올리기(멱등 · 덮어쓰기) — 행이 늘지 않음
r = h.call("/api/deliverables/" + mid + "/chunk", "POST", JSONH, json.dumps({"chunk_index": 1, "data_base64": b64(B)}))
d = body_of(r)
check(r["status"] == 200 and d.get("received_chunks") == 2, "같은 청크 1 재업로드 멱등(received_chunks 2 유지)", d)
check(h.conn.execute("select count(*) from deliverable_chunks where deliverable_id=?", (mid,)).fetchone()[0] == 2,
      "청크 재업로드로 행이 늘지 않음(2)")

# 청크 2 — 줄바꿈 섞인 base64 도 정규화해 받음
wrapped = "\n".join(b64(C)[i:i + 76] for i in range(0, len(b64(C)), 76))
r = h.call("/api/deliverables/" + mid + "/chunk", "POST", JSONH, json.dumps({"chunk_index": 2, "data_base64": wrapped}))
d = body_of(r)
check(r["status"] == 200 and d.get("size") == len(C) and d.get("received_chunks") == 3 and d.get("received_bytes") == len(ORIG),
      "청크 2(줄바꿈 base64) → 200 · size 4321 · received_bytes 합계 일치", (r["status"], d.get("size"), d.get("received_bytes")))
stored = h.conn.execute("select data_base64, size from deliverable_chunks where deliverable_id=? and chunk_index=2", (mid,)).fetchone()
check(stored["data_base64"] == b64(C) and stored["size"] == len(C), "청크 2 저장 시 공백·줄바꿈 제거 · size=4321", stored["size"])

# complete
r = h.call("/api/deliverables/" + mid + "/complete", "POST", JSONH, "{}")
d = body_of(r)
dl = d.get("deliverable") or {}
check(r["status"] == 200 and d.get("ok") is True and dl.get("status") == "completed", "complete → 200 · status=completed", (r["status"], dl.get("status")))
check(isinstance(dl.get("completed_at"), str) and dl["completed_at"].endswith("Z"), "completed_at ISO UTC(Z)", dl.get("completed_at"))
row = h.conn.execute("select status, completed_at from deliverables where id=?", (mid,)).fetchone()
check(row["status"] == "completed" and row["completed_at"], "DB status='completed' · completed_at 기록", dict(row))
r = h.call("/api/deliverables/" + mid + "/complete", "POST", JSONH, "{}")
d = body_of(r)
check(r["status"] == 200 and d.get("already_completed") is True, "완료 후 complete 재호출 → 200 already_completed(멱등)", (r["status"], d.get("already_completed")))
# 완료 후 청크 변경 409
r = h.call("/api/deliverables/" + mid + "/chunk", "POST", JSONH, json.dumps({"chunk_index": 0, "data_base64": b64(b"x")}))
d = body_of(r)
check(r["status"] == 409 and d.get("code") == "already_completed", "완료 후 청크 업로드 → 409 already_completed", (r["status"], d.get("code")))
check(h.conn.execute("select data_base64 from deliverable_chunks where deliverable_id=? and chunk_index=0", (mid,)).fetchone()[0] == b64(A),
      "완료 후 거부된 청크로 기존 데이터가 바뀌지 않음")

# 목록
r = h.call("/api/deliverables", headers=AUTH)
d = body_of(r)
items = d.get("deliverables") or []
hit = next((x for x in items if x.get("id") == mid), None)
check(r["status"] == 200 and d.get("count") == len(items) and hit is not None, "GET 목록에 완료 납품 포함", d.get("count"))
want_keys = {"id", "task_id", "sender", "filename", "mime_type", "total_size", "total_chunks", "sha256", "status", "created_at", "completed_at", "download_url"}
check(hit is not None and want_keys.issubset(set(hit.keys())), "목록 항목 필드 완비", sorted(hit.keys()) if hit else None)
check(hit and hit.get("filename") == "브리핑 영상 최종.mp4" and hit.get("task_id") == 7 and hit.get("sha256") == SHA,
      "목록 항목 값(파일명·task_id·sha256)", hit)
check(hit and hit.get("status") == "completed" and hit.get("download_url") == "/api/deliverables/" + mid, "목록 항목 status·download_url")

# task_id 필터
r = h.call("/api/deliverables?task_id=7", headers=AUTH)
d = body_of(r)
check(r["status"] == 200 and d.get("count") == 1 and d["deliverables"][0]["id"] == mid, "?task_id=7 필터 → 해당 납품 1건", d.get("count"))
r = h.call("/api/deliverables?task_id=999", headers=AUTH)
check(r["status"] == 200 and body_of(r).get("count") == 0, "?task_id=999 필터 → 0건")
r = h.call("/api/deliverables?task_id=abc", headers=AUTH)
check(r["status"] == 400 and body_of(r).get("code") == "bad_task_id", "?task_id=abc → 400 bad_task_id", r["status"])

# 다운로드 — 스트리밍
r = h.call("/api/deliverables/" + mid, headers=AUTH)
hd = r["headers"]
got = base64.b64decode(r.get("bytes_b64") or "")
check(r["status"] == 200, "다운로드 → 200", r["status"])
check(got == ORIG, "다운로드 바이트가 원본과 정확히 일치(%d 바이트)" % len(ORIG), (len(got), len(ORIG)))
check(sha256hex(got) == SHA, "다운로드 바이트 SHA-256 일치", sha256hex(got))
check(r.get("bytes_len") == len(ORIG), "스트림 총 바이트 = total_size", r.get("bytes_len"))
check(hd.get("content-type") == "video/mp4", "다운로드 Content-Type video/mp4", hd.get("content-type"))
check(hd.get("content-length") == str(len(ORIG)), "다운로드 Content-Length = total_size", hd.get("content-length"))
cd = hd.get("content-disposition") or ""
check(cd.startswith("inline;") and "filename*=UTF-8''" in cd and "%EB%B8%8C%EB%A6%AC%ED%95%91" in cd,
      "동영상 기본 inline + RFC 5987 한글 원파일명", cd)
check(hd.get("x-content-type-options") == "nosniff", "다운로드 X-Content-Type-Options nosniff", hd.get("x-content-type-options"))
check(r.get("stream_pulls") == 2, "스트림 pull 2회(청크 3개를 2개씩 묶어 읽음)", r.get("stream_pulls"))

r = h.call("/api/deliverables/%s?download=1" % mid, headers=AUTH)
check(r["status"] == 200 and (r["headers"].get("content-disposition") or "").startswith("attachment;"),
      "?download=1 → Content-Disposition attachment 강제", r["headers"].get("content-disposition"))
check(base64.b64decode(r.get("bytes_b64") or "") == ORIG, "?download=1 바이트도 원본 일치")

r = h.call("/api/deliverables/" + mid, "HEAD", AUTH)
check(r["status"] == 200 and r["headers"].get("content-length") == str(len(ORIG)) and not r.get("text")
      and not r.get("bytes_b64"), "HEAD → 200 · Content-Length · 본문 없음", (r["status"], r["headers"].get("content-length")))

r = h.call("/api/deliverables/" + mid, "POST", JSONH, "{}")
check(r["status"] == 405, "POST /api/deliverables/:id → 405", r["status"])
r = h.call("/api/deliverables/" + ("b" * 32), headers=AUTH)
check(r["status"] == 404 and body_of(r).get("code") == "not_found", "없는 id 다운로드 → 404 not_found", r["status"])
r = h.call("/api/deliverables/abc", headers=AUTH)
check(r["status"] == 404, "형식이 틀린 id → 404", r["status"])
r = h.call("/api/deliverables", "DELETE", AUTH)
check(r["status"] == 405, "DELETE /api/deliverables(목록 경로) → 405", r["status"])

# 청크 5개 파일 — pull 3회 · 순서 보존
parts5 = [bytes([i + 1]) * (1000 + i) for i in range(5)]
orig5 = b"".join(parts5)
d5 = body_of(h.call("/api/deliverables/init", "POST", JSONH, json.dumps({
    "filename": "notes.zip", "mime_type": "application/zip", "total_size": len(orig5), "total_chunks": 5, "sender": "김팀장", "sha256": sha256hex(orig5)
}, ensure_ascii=False)))
mid5 = d5.get("deliverable_id")
check(d5.get("deliverable", {}).get("sender") == "김실장", "sender 별칭 김팀장 → 김실장 정규화", d5.get("deliverable", {}).get("sender"))
check(d5.get("deliverable", {}).get("mime_type") == "application/zip", "zip → application/zip")
for i in [3, 0, 4, 2, 1]:  # 순서 뒤섞어 올려도 인덱스 기준 저장
    r = h.call("/api/deliverables/%s/chunk" % mid5, "POST", JSONH, json.dumps({"chunk_index": i, "data_base64": b64(parts5[i])}))
    check(r["status"] == 200, "5청크 중 #%d 업로드 → 200" % i, r["status"])
r = h.call("/api/deliverables/%s/complete" % mid5, "POST", JSONH, "{}")
check(r["status"] == 200 and body_of(r).get("deliverable", {}).get("status") == "completed", "5청크 complete → 200 completed", r["status"])
r = h.call("/api/deliverables/" + mid5, headers=AUTH)
check(r["status"] == 200 and base64.b64decode(r.get("bytes_b64") or "") == orig5, "5청크 다운로드 바이트 일치(순서 보존)")
check(r.get("stream_pulls") == 3, "5청크 → pull 3회(2+2+1)", r.get("stream_pulls"))
cd = r["headers"].get("content-disposition") or ""
check(cd.startswith("attachment;") and 'filename="notes.zip"' in cd, "zip 은 attachment + ASCII 원파일명", cd)

# ── 6. 크기 불일치 complete ─────────────────────────────────────────────
d = body_of(h.call("/api/deliverables/init", "POST", JSONH, json.dumps({
    "filename": "short.md", "total_size": 100, "total_chunks": 1, "sender": "껄렁이"
})))
mid6 = d["deliverable_id"]
r = h.call("/api/deliverables/%s/chunk" % mid6, "POST", JSONH, json.dumps({"chunk_index": 0, "data_base64": b64(b"x" * 99)}))
check(r["status"] == 200 and body_of(r).get("received_bytes") == 99, "99바이트 청크 업로드 → 200")
r = h.call("/api/deliverables/%s/complete" % mid6, "POST", JSONH, "{}")
d = body_of(r)
check(r["status"] == 400 and d.get("code") == "size_mismatch" and d.get("received_bytes") == 99 and d.get("total_size") == 100,
      "크기 합계 불일치 complete → 400 size_mismatch", (r["status"], d.get("code")))
check(h.conn.execute("select status from deliverables where id=?", (mid6,)).fetchone()[0] == "uploading",
      "size_mismatch 납품은 uploading 그대로")

# ── 7. 청크 덮어쓰기 ─────────────────────────────────────────────────────
d = body_of(h.call("/api/deliverables/init", "POST", JSONH, json.dumps({
    "filename": "overwrite.pdf", "total_size": 20, "total_chunks": 2, "sender": "김실장"
})))
mid7 = d["deliverable_id"]
r = h.call("/api/deliverables/%s/chunk" % mid7, "POST", JSONH, json.dumps({"chunk_index": 0, "data_base64": b64(b"FIRST_OLD_XXXX")}))
check(r["status"] == 200 and body_of(r).get("size") == 14, "덮어쓰기 전 청크 0(14바이트) 업로드")
r = h.call("/api/deliverables/%s/chunk" % mid7, "POST", JSONH, json.dumps({"chunk_index": 0, "data_base64": b64(b"NEW")}))
d = body_of(r)
check(r["status"] == 200 and d.get("size") == 3 and d.get("received_bytes") == 3, "청크 0 덮어쓰기(3바이트) → received_bytes 3", d)
r = h.call("/api/deliverables/%s/chunk" % mid7, "POST", JSONH, json.dumps({"chunk_index": 1, "data_base64": b64(b"0123456789abcdefg")}))
check(r["status"] == 200 and body_of(r).get("received_bytes") == 20, "청크 1(17바이트) → 합계 20")
r = h.call("/api/deliverables/%s/complete" % mid7, "POST", JSONH, "{}")
check(r["status"] == 200, "덮어쓴 크기 기준 complete → 200", r["status"])
r = h.call("/api/deliverables/" + mid7, headers=AUTH)
check(base64.b64decode(r.get("bytes_b64") or "") == b"NEW" + b"0123456789abcdefg", "다운로드 = 덮어쓴 내용 + 청크 1")
check((r["headers"].get("content-disposition") or "").startswith("attachment;"), "pdf 는 기본 attachment", r["headers"].get("content-disposition"))

# ── 8. 청크 검증 ────────────────────────────────────────────────────────
d = body_of(h.call("/api/deliverables/init", "POST", JSONH, json.dumps({
    "filename": "val.webm", "total_size": 100 * 1024, "total_chunks": 2, "sender": "김실장"
})))
mid8 = d["deliverable_id"]
r = h.call("/api/deliverables/%s/chunk" % mid8, "POST", JSONH, json.dumps({"chunk_index": -1, "data_base64": "AAAA"}))
check(r["status"] == 400 and body_of(r).get("code") == "bad_chunk_index", "chunk_index -1 → 400 bad_chunk_index", body_of(r).get("code"))
r = h.call("/api/deliverables/%s/chunk" % mid8, "POST", JSONH, json.dumps({"chunk_index": 2, "data_base64": "AAAA"}))
check(r["status"] == 400 and body_of(r).get("code") == "bad_chunk_index", "chunk_index 범위 밖(2) → 400 bad_chunk_index", body_of(r).get("code"))
r = h.call("/api/deliverables/%s/chunk" % mid8, "POST", JSONH, json.dumps({"chunk_index": "zero", "data_base64": "AAAA"}))
check(r["status"] == 400 and body_of(r).get("code") == "bad_chunk_index", "chunk_index 문자열 → 400 bad_chunk_index", body_of(r).get("code"))
r = h.call("/api/deliverables/%s/chunk" % mid8, "POST", JSONH, json.dumps({"chunk_index": 0}))
check(r["status"] == 400 and body_of(r).get("code") == "bad_data_base64", "data_base64 없음 → 400 bad_data_base64", body_of(r).get("code"))
r = h.call("/api/deliverables/%s/chunk" % mid8, "POST", JSONH, json.dumps({"chunk_index": 0, "data_base64": "not base64!!"}))
check(r["status"] == 400 and body_of(r).get("code") == "bad_data_base64", "잘못된 base64 → 400 bad_data_base64", body_of(r).get("code"))
r = h.call("/api/deliverables/%s/chunk" % mid8, "POST", JSONH, json.dumps({"chunk_index": 0, "data_base64": "AAA"}))
check(r["status"] == 400 and body_of(r).get("code") == "bad_data_base64", "패딩 없는 base64 → 400 bad_data_base64", body_of(r).get("code"))
r = h.call("/api/deliverables/%s/chunk" % mid8, "POST", JSONH, json.dumps({"chunk_index": 0, "data_base64": ""}))
check(r["status"] == 400 and body_of(r).get("code") == "bad_data_base64", "빈 data_base64 → 400 bad_data_base64", body_of(r).get("code"))
r = h.call("/api/deliverables/%s/chunk" % ("c" * 32), "POST", JSONH, json.dumps({"chunk_index": 0, "data_base64": "AAAA"}))
check(r["status"] == 404 and body_of(r).get("code") == "not_found", "없는 납품에 청크 → 404 not_found", r["status"])
r = h.call("/api/deliverables/%s/chunk" % mid8, "PUT", JSONH, "{}")
check(r["status"] == 405, "PUT chunk → 405", r["status"])
r = h.call("/api/deliverables/%s/complete" % mid8, "GET", AUTH)
check(r["status"] == 405, "GET complete → 405", r["status"])
r = h.call("/api/deliverables/%s/complete" % ("c" * 32), "POST", JSONH, "{}")
check(r["status"] == 404, "없는 납품 complete → 404", r["status"])

# 700KB 경계 — 정확히 716800 통과 / 716801 → 413
MAXC = 700 * 1024
big_ok = b64(b"\x01" * MAXC)
big_bad = b64(b"\x02" * (MAXC + 1))
d = body_of(h.call("/api/deliverables/init", "POST", JSONH, json.dumps({
    "filename": "onechunk.mp4", "total_size": MAXC, "total_chunks": 1, "sender": "김실장"
})))
mid9 = d["deliverable_id"]
r = h.call("/api/deliverables/%s/chunk" % mid9, "POST", JSONH, json.dumps({"chunk_index": 0, "data_base64": big_bad}))
d = body_of(r)
check(r["status"] == 413 and d.get("code") == "chunk_too_large" and d.get("size") == MAXC + 1 and d.get("chunk_max_bytes") == MAXC,
      "716801바이트 청크 → 413 chunk_too_large", (r["status"], d.get("code"), d.get("size")))
r = h.call("/api/deliverables/%s/chunk" % mid9, "POST", JSONH, json.dumps({"chunk_index": 0, "data_base64": big_ok}))
d = body_of(r)
check(r["status"] == 200 and d.get("size") == MAXC and d.get("received_bytes") == MAXC,
      "정확히 716800바이트(700KB) 청크 → 200 통과", (r["status"], d.get("size")))
r = h.call("/api/deliverables/%s/complete" % mid9, "POST", JSONH, "{}")
check(r["status"] == 200 and body_of(r).get("deliverable", {}).get("status") == "completed", "700KB 1청크 complete → 200", r["status"])

# ── 9. DELETE ───────────────────────────────────────────────────────────
r = h.call("/api/deliverables/" + mid, "DELETE", AUTH)
d = body_of(r)
check(r["status"] == 200 and d.get("ok") is True and d.get("deleted") == mid and d.get("chunks_deleted") == 3,
      "DELETE 완료 납품 → 200 · chunks_deleted 3", (r["status"], d))
check(h.conn.execute("select count(*) from deliverables where id=?", (mid,)).fetchone()[0] == 0, "deliverables 행 삭제됨")
check(h.conn.execute("select count(*) from deliverable_chunks where deliverable_id=?", (mid,)).fetchone()[0] == 0, "deliverable_chunks 행 삭제됨")
d = body_of(h.call("/api/deliverables", headers=AUTH))
check(mid not in [x.get("id") for x in d.get("deliverables", [])], "삭제 후 목록에서 사라짐")
r = h.call("/api/deliverables/" + mid, headers=AUTH)
check(r["status"] == 404, "삭제 후 다운로드 → 404", r["status"])
r = h.call("/api/deliverables/" + mid, "DELETE", AUTH)
check(r["status"] == 404 and body_of(r).get("code") == "not_found", "이미 삭제한 납품 DELETE → 404 not_found", r["status"])
r = h.call("/api/deliverables/" + mid6, "DELETE", AUTH)  # uploading + 청크 1개
d = body_of(r)
check(r["status"] == 200 and d.get("chunks_deleted") == 1, "업로드 중 납품 DELETE → 200 · 청크 1개 삭제", (r["status"], d))
check(h.conn.execute("select count(*) from deliverable_chunks where deliverable_id=?", (mid6,)).fetchone()[0] == 0,
      "업로드 중 납품의 청크도 함께 삭제")
r = h.call("/api/deliverables/" + ("d" * 32), "DELETE", AUTH)
check(r["status"] == 404, "없는 납품 DELETE → 404", r["status"])
r = h.call("/api/deliverables/nothex", "DELETE", AUTH)
check(r["status"] == 404, "형식 오류 id DELETE → 404", r["status"])

# ── 10. 세션 쿠키 인증 · Origin 검사 ─────────────────────────────────────
r = h.call("/api/login", "POST", {"content-type": "application/json", "origin": "http://local.test"}, json.dumps({"pin": PIN}))
cookie = (r["headers"].get("set-cookie") or "").split(";")[0]
check(r["status"] == 200 and cookie.startswith("room_session="), "POST /api/login(PIN) → 세션 쿠키 발급", r["status"])
r = h.call("/api/deliverables", headers={"cookie": cookie})
check(r["status"] == 200 and body_of(r).get("ok") is True, "세션 쿠키로 GET /api/deliverables → 200", r["status"])
r = h.call("/api/deliverables/" + mid5, headers={"cookie": cookie})
check(r["status"] == 200 and base64.b64decode(r.get("bytes_b64") or "") == orig5, "세션 쿠키로 다운로드 → 200 바이트 일치", r["status"])
init_body = json.dumps({"filename": "cookie.mp4", "total_size": 10, "total_chunks": 1, "sender": "김실장"})
r = h.call("/api/deliverables/init", "POST", {"cookie": cookie, "content-type": "application/json", "origin": "https://evil.example"}, init_body)
check(r["status"] == 403 and body_of(r).get("code") == "origin_mismatch", "다른 Origin 세션 POST → 403 origin_mismatch", r["status"])
r = h.call("/api/deliverables/init", "POST", {"cookie": cookie, "content-type": "application/json", "origin": "http://local.test"}, init_body)
check(r["status"] == 201, "같은 Origin 세션 POST → 201", r["status"])
r = h.call("/api/deliverables", headers={"x-room-key": KEY})
check(r["status"] == 200, "X-Room-Key 헤더 인증 → 200", r["status"])

# ── 11. /api/guide · /api/docs 안내 문서 ─────────────────────────────────
r = h.call("/api/guide", headers=AUTH)
g = r["text"]
check(r["status"] == 200 and "대용량 분할 업로드 납품함" in g, "/api/guide 에 대용량 납품함 안내 포함", r["status"])
check("/api/deliverables/init" in g and "/api/deliverables/<id>/chunk" in g and "/api/deliverables/<id>/complete" in g,
      "/api/guide 에 init→chunk→complete 사용법 포함")
check("init → chunk × N → complete" in g and "700KB" in g and "50MB" in g and "ReadableStream" in g,
      "/api/guide 에 청크 700KB·전체 50MB·스트리밍 설명 포함")
check("mp4, mov, webm, mp3, wav, m4a" in g and "hwpx, hwp, pdf" in g and "__DELIVERABLE_EXTS__" not in g,
      "/api/guide 허용 확장자 목록 치환(mp4·mov·webm·mp3·wav·m4a + 문서·이미지·zip)", g[:80])
r = h.call("/api/docs", headers=AUTH)
check(r["status"] == 200 and "대용량 분할 업로드 납품함" in r["text"], "/api/docs 도 같은 안내(별칭 경로)")
r = h.call("/api/guide?format=json", headers=AUTH)
d = body_of(r)
eps = d.get("endpoints") or []
paths = [(e.get("method"), e.get("path")) for e in eps]
for want in [("POST", "/api/deliverables/init"), ("POST", "/api/deliverables/:id/chunk"), ("POST", "/api/deliverables/:id/complete"),
             ("GET", "/api/deliverables?task_id=12"), ("GET", "/api/deliverables/:id"), ("DELETE", "/api/deliverables/:id")]:
    check(want in paths, "/api/guide?format=json endpoints 에 %s %s" % want, paths)

# ── 12. 기존 messages/attachments 회귀 없음 ──────────────────────────────
r = h.call("/api/rooms/general/messages", "POST", JSONH, json.dumps({
    "sender": "김실장", "content": "납품함 배포 점검",
    "attachment": {"filename": "note.txt", "mime_type": "text/plain", "data_base64": b64("안녕".encode("utf-8"))}
}, ensure_ascii=False))
d = body_of(r)
msg = d.get("message") or {}
check(r["status"] == 201 and d.get("ok") is True and msg.get("id"), "기존 메시지+첨부 POST → 201", r["status"])
att = msg.get("attachment") or {}
r = h.call("/api/attachments/%s" % att.get("id"), headers=AUTH)
check(r["status"] == 200 and "note.txt" in (r["headers"].get("content-disposition") or ""), "기존 첨부 다운로드 → 200", r["status"])
r = h.call("/api/rooms/general/messages", headers=AUTH)
check(r["status"] == 200 and len(body_of(r).get("messages") or []) >= 1, "기존 메시지 목록 GET → 200", r["status"])
acol = [x["name"] for x in h.conn.execute("pragma table_info(attachments)").fetchall()]
check(acol == ["id", "room_slug", "filename", "mime_type", "size", "data_base64", "created_at"], "attachments 스키마 변화 없음", acol)

# ── 13. 정적 확인 ────────────────────────────────────────────────────────
schema = open(os.path.join(ROOT, "schema.sql"), encoding="utf-8").read()
src = open(os.path.join(ROOT, "_worker.js"), encoding="utf-8").read()
for needle in ["create table if not exists deliverables", "create table if not exists deliverable_chunks",
               "primary key (deliverable_id, chunk_index)", "idx_deliverables_status", "idx_deliverables_task"]:
    check(needle in schema, "schema.sql: %s" % needle)
check("await ensureDeliverableTables(env)" in src, "_worker.js: ensureDeliverableTables 호출")
check("new ReadableStream({" in src and "controller.enqueue(base64ToBytes" in src, "_worker.js: ReadableStream 스트리밍 디코딩 다운로드")
check("on conflict(deliverable_id, chunk_index) do update" in src, "_worker.js: 청크 upsert(멱등·덮어쓰기)")
check("missing_chunks" in src and "size_mismatch" in src, "_worker.js: 누락 청크·크기 합계 검증")
check("DELIVERABLE_CHUNK_MAX_BYTES = 700 * 1024" in src and "DELIVERABLE_MAX_BYTES = 50 * 1024 * 1024" in src,
      "_worker.js: 청크 700KB · 전체 50MB 상수")
check("if (parts[1] === 'deliverables')" in src, "_worker.js: /api/deliverables 라우트(인증 게이트 뒤) — 모든 엔드포인트 인증 필수")
auth_pos = src.index("═══ 여기부터 보호 구역")
route_pos = src.index("if (parts[1] === 'deliverables')")
check(auth_pos < route_pos, "/api/deliverables 라우트가 인증 게이트 뒤에 위치")

h.close()

print()
for m in oks:
    print("  OK  ", m)
for m in fails:
    print("  FAIL", m)
print()
print("통과 %d · 실패 %d" % (len(oks), len(fails)))
sys.exit(1 if fails else 0)
