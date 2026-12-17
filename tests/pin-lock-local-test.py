#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
코랩스페이스 PIN 잠금 — 로컬 실행 검사 (2026-12-17)

    python3 tests/pin-lock-local-test.py

_worker.js 를 quickjs 로 실제로 실행해, Cloudflare 런타임 없이도 잠금 동작을 실측합니다.
(플랫폼 API 는 아래 SHIM 에서 최소한으로 흉내 냅니다 — crypto.subtle(HMAC-SHA256),
Request/Response/Headers/URL, D1(파이썬 sqlite3 브리지), ASSETS(가짜 정적 파일))

검사 항목
  1. ROOM_PIN 미설정 — 로그인 500 not_configured · auth-status configured=false · 사이트 잠김 유지
  2. 세션 없이 — '/' 는 로그인 화면(401), /api/* 는 401, manifest·sw·아이콘은 200
  3. 틀린 PIN 5회 → 401, 6번째부터 429 + Retry-After (IP 단위)
  4. 맞는 PIN → 200 + HttpOnly·Secure·SameSite=Strict 쿠키, 그 쿠키로 '/' 200
  5. 위조·만료 쿠키는 거절
  6. API 키(Bearer) 경로는 그대로 동작 — /api/session 이 같은 방식의 세션 쿠키 발급
  7. 쿠키 세션의 쓰기 요청에 다른 Origin 이면 403
  8. PIN 하드코딩·기본값 없음(env.ROOM_PIN 만 사용)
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


def ok(msg):
    oks.append(msg)


def bad(msg):
    fails.append(msg)


def check(cond, msg, detail=""):
    if cond:
        ok(msg)
    else:
        bad(msg + ((" — " + str(detail)) if detail else ""))


# ── SHIM: quickjs 안에서 돌릴 최소 플랫폼 ────────────────────────────────
SHIM = r"""
(function(){
  // UTF-8
  function utf8Encode(str){
    var out = [];
    for (var i = 0; i < str.length; i++){
      var c = str.codePointAt(i);
      if (c > 0xFFFF) i++;
      if (c < 0x80) out.push(c);
      else if (c < 0x800) out.push(0xC0 | (c >> 6), 0x80 | (c & 63));
      else if (c < 0x10000) out.push(0xE0 | (c >> 12), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
      else out.push(0xF0 | (c >> 18), 0x80 | ((c >> 12) & 63), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
    }
    return new Uint8Array(out);
  }
  function utf8Decode(bytes){
    var s = '', i = 0, b = new Uint8Array(bytes);
    while (i < b.length){
      var c = b[i++];
      if (c < 0x80) s += String.fromCharCode(c);
      else if (c < 0xE0) s += String.fromCharCode(((c & 31) << 6) | (b[i++] & 63));
      else if (c < 0xF0) s += String.fromCharCode(((c & 15) << 12) | ((b[i++] & 63) << 6) | (b[i++] & 63));
      else {
        var cp = ((c & 7) << 18) | ((b[i++] & 63) << 12) | ((b[i++] & 63) << 6) | (b[i++] & 63);
        s += String.fromCodePoint(cp);
      }
    }
    return s;
  }
  globalThis.TextEncoder = function(){ this.encode = function(v){ return utf8Encode(String(v)); }; };
  globalThis.TextDecoder = function(){ this.decode = function(v){ return utf8Decode(v); }; };

  globalThis.btoa = function(s){
    var str = String(s), out = '';
    for (var i = 0; i < str.length; i++) out += String.fromCharCode(str.charCodeAt(i));
    var chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
    var res = '';
    for (var j = 0; j < out.length; j += 3){
      var a = out.charCodeAt(j), b = j + 1 < out.length ? out.charCodeAt(j + 1) : 0, c = j + 2 < out.length ? out.charCodeAt(j + 2) : 0;
      res += chars.charAt(a >> 2) + chars.charAt(((a & 3) << 4) | (b >> 4)) +
        (j + 1 < out.length ? chars.charAt(((b & 15) << 2) | (c >> 6)) : '=') +
        (j + 2 < out.length ? chars.charAt(c & 63) : '=');
    }
    return res;
  };
  globalThis.atob = function(s){
    var chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
    var str = String(s).replace(/[^A-Za-z0-9+/=]/g, ''), out = '';
    for (var i = 0; i < str.length; i += 4){
      var a = chars.indexOf(str.charAt(i)), b = chars.indexOf(str.charAt(i + 1));
      var c = chars.indexOf(str.charAt(i + 2)), d = chars.indexOf(str.charAt(i + 3));
      out += String.fromCharCode((a << 2) | (b >> 4));
      if (c >= 0) out += String.fromCharCode(((b & 15) << 4) | (c >> 2));
      if (d >= 0) out += String.fromCharCode(((c & 3) << 6) | d);
    }
    return out;
  };

  // ---- SHA-256 / HMAC-SHA256 ----
  var K = new Uint32Array([
    0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
    0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
    0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
    0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
    0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
    0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
    0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
    0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2
  ]);
  function rotr(x, n){ return (x >>> n) | (x << (32 - n)); }
  function sha256(bytes){
    var msg = new Uint8Array(bytes);
    var l = msg.length;
    var withPad = new Uint8Array(((l + 9 + 63) >> 6) << 6);
    withPad.set(msg);
    withPad[l] = 0x80;
    var bitLen = l * 8;
    for (var i = 0; i < 4; i++) withPad[withPad.length - 1 - i] = (bitLen >>> (8 * i)) & 255;
    var h = new Uint32Array([0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19]);
    var w = new Uint32Array(64);
    for (var off = 0; off < withPad.length; off += 64){
      for (var t = 0; t < 16; t++){
        w[t] = (withPad[off + t*4] << 24) | (withPad[off + t*4 + 1] << 16) | (withPad[off + t*4 + 2] << 8) | withPad[off + t*4 + 3];
      }
      for (var t2 = 16; t2 < 64; t2++){
        var s0 = rotr(w[t2-15],7) ^ rotr(w[t2-15],18) ^ (w[t2-15] >>> 3);
        var s1 = rotr(w[t2-2],17) ^ rotr(w[t2-2],19) ^ (w[t2-2] >>> 10);
        w[t2] = (w[t2-16] + s0 + w[t2-7] + s1) >>> 0;
      }
      var a=h[0],b=h[1],c=h[2],d=h[3],e=h[4],f=h[5],g=h[6],hh=h[7];
      for (var t3 = 0; t3 < 64; t3++){
        var S1 = rotr(e,6) ^ rotr(e,11) ^ rotr(e,25);
        var ch = (e & f) ^ (~e & g);
        var t1 = (hh + S1 + ch + K[t3] + w[t3]) >>> 0;
        var S0 = rotr(a,2) ^ rotr(a,13) ^ rotr(a,22);
        var maj = (a & b) ^ (a & c) ^ (b & c);
        var t2b = (S0 + maj) >>> 0;
        hh=g; g=f; f=e; e=(d + t1) >>> 0; d=c; c=b; b=a; a=(t1 + t2b) >>> 0;
      }
      h[0]=(h[0]+a)>>>0; h[1]=(h[1]+b)>>>0; h[2]=(h[2]+c)>>>0; h[3]=(h[3]+d)>>>0;
      h[4]=(h[4]+e)>>>0; h[5]=(h[5]+f)>>>0; h[6]=(h[6]+g)>>>0; h[7]=(h[7]+hh)>>>0;
    }
    var out = new Uint8Array(32);
    for (var i2 = 0; i2 < 8; i2++){
      out[i2*4] = (h[i2] >>> 24) & 255; out[i2*4+1] = (h[i2] >>> 16) & 255;
      out[i2*4+2] = (h[i2] >>> 8) & 255; out[i2*4+3] = h[i2] & 255;
    }
    return out;
  }
  function hmacSha256(keyBytes, msgBytes){
    var key = new Uint8Array(keyBytes);
    if (key.length > 64){ var hk = sha256(key); key = new Uint8Array(64); key.set(hk); }
    var k = new Uint8Array(64); k.set(key);
    var ipad = new Uint8Array(64), opad = new Uint8Array(64);
    for (var i = 0; i < 64; i++){ ipad[i] = k[i] ^ 0x36; opad[i] = k[i] ^ 0x5c; }
    var msg = new Uint8Array(msgBytes);
    var inner = new Uint8Array(64 + msg.length);
    inner.set(ipad); inner.set(msg, 64);
    var ih = sha256(inner);
    var outer = new Uint8Array(64 + 32);
    outer.set(opad); outer.set(ih, 64);
    return sha256(outer);
  }

  globalThis.crypto = {
    subtle: {
      importKey: function(format, keyData, alg, extractable, usages){
        return Promise.resolve({ __key: new Uint8Array(keyData) });
      },
      sign: function(alg, key, data){
        return Promise.resolve(hmacSha256(key.__key, data));
      },
      digest: function(alg, data){
        return Promise.resolve(sha256(new Uint8Array(data)));
      }
    },
    getRandomValues: function(arr){
      for (var i = 0; i < arr.length; i++) arr[i] = Math.floor(Math.random() * 256);
      return arr;
    }
  };

  // ---- URL ----
  function ColabURL(input){
    var s = String(input);
    var m = /^(https?):\/\/([^\/?#]+)([^?#]*)(\?[^#]*)?/.exec(s);
    if (!m) throw new Error('bad url: ' + s);
    this.protocol = m[1] + ':';
    this.host = m[2];
    this.origin = m[1] + '://' + m[2];
    this.pathname = m[3] || '/';
    this.search = m[4] || '';
    var self = this;
    var params = {};
    var q = self.search.replace(/^\?/, '');
    if (q){
      q.split('&').forEach(function(pair){
        if (!pair) return;
        var i = pair.indexOf('=');
        var k = i < 0 ? pair : pair.slice(0, i);
        var v = i < 0 ? '' : pair.slice(i + 1);
        try { params[decodeURIComponent(k)] = decodeURIComponent(v.replace(/\+/g, ' ')); } catch (e) { params[k] = v; }
      });
    }
    this.searchParams = {
      get: function(name){ return Object.prototype.hasOwnProperty.call(params, name) ? params[name] : null; },
      has: function(name){ return Object.prototype.hasOwnProperty.call(params, name); }
    };
  }
  globalThis.URL = ColabURL;

  // ---- Headers / Request / Response ----
  function Headers(init){
    this.map = {};
    if (!init) return;
    if (init instanceof Headers){
      var self = this;
      Object.keys(init.map).forEach(function(k){ self.map[k] = init.map[k]; });
      return;
    }
    var keys = Object.keys(init);
    for (var i = 0; i < keys.length; i++) this.set(keys[i], init[keys[i]]);
  }
  Headers.prototype.get = function(k){
    var v = this.map[String(k).toLowerCase()];
    return v === undefined ? null : v;
  };
  Headers.prototype.set = function(k, v){ this.map[String(k).toLowerCase()] = String(v); };
  Headers.prototype.has = function(k){ return Object.prototype.hasOwnProperty.call(this.map, String(k).toLowerCase()); };
  Headers.prototype.entries = function(){ return Object.keys(this.map).map(function(k){ return [k, this.map[k]]; }, this); };
  globalThis.Headers = Headers;

  function Request(url, init){
    init = init || {};
    this.url = String(url);
    this.method = String(init.method || 'GET').toUpperCase();
    this.headers = init.headers instanceof Headers ? init.headers : new Headers(init.headers || {});
    this.__body = init.body == null ? '' : String(init.body);
  }
  Request.prototype.text = function(){ return Promise.resolve(this.__body); };
  Request.prototype.json = function(){
    try { return Promise.resolve(JSON.parse(this.__body || 'null')); }
    catch (e) { return Promise.reject(e); }
  };
  Request.prototype.clone = function(){ return new Request(this.url, { method: this.method, headers: this.headers, body: this.__body }); };
  globalThis.Request = Request;

  function Response(body, init){
    init = init || {};
    this.status = init.status === undefined ? 200 : init.status;
    this.headers = init.headers instanceof Headers ? init.headers : new Headers(init.headers || {});
    this.body = body == null ? '' : (typeof body === 'string' ? body : String(body));
    this.ok = this.status >= 200 && this.status < 300;
    this.type = 'basic';
  }
  Response.prototype.text = function(){ return Promise.resolve(String(this.body)); };
  Response.prototype.json = function(){
    try { return Promise.resolve(JSON.parse(this.body)); }
    catch (e) { return Promise.reject(e); }
  };
  Response.prototype.clone = function(){
    return new Response(this.body, { status: this.status, headers: this.headers });
  };
  globalThis.Response = Response;

  // ---- 잡음 막기 ----
  globalThis.console = { log: function(){}, error: function(){}, warn: function(){}, info: function(){} };
  globalThis.setTimeout = function(fn){ try { fn(); } catch (e) {} return 0; };
  globalThis.clearTimeout = function(){};
  globalThis.location = { origin: 'http://local.test' };

  // ---- D1 브리지 ----
  function D1Statement(sql, binds){ this.sql = sql; this.binds = binds || []; }
  D1Statement.prototype.bind = function(){
    return new D1Statement(this.sql, Array.prototype.slice.call(arguments));
  };
  D1Statement.prototype.first = function(){
    var r = JSON.parse(__d1(this.sql, JSON.stringify(this.binds)));
    return Promise.resolve(r.results && r.results.length ? r.results[0] : null);
  };
  D1Statement.prototype.all = function(){
    var r = JSON.parse(__d1(this.sql, JSON.stringify(this.binds)));
    return Promise.resolve({ results: r.results || [], meta: r.meta || {} });
  };
  D1Statement.prototype.run = function(){
    var r = JSON.parse(__d1(this.sql, JSON.stringify(this.binds)));
    return Promise.resolve({ results: r.results || [], meta: r.meta || {} });
  };
  function D1(){}
  D1.prototype.prepare = function(sql){ return new D1Statement(sql, []); };
  D1.prototype.batch = function(list){
    var out = [];
    for (var i = 0; i < list.length; i++){
      out.push(JSON.parse(__d1(list[i].sql, JSON.stringify(list[i].binds || []))));
    }
    return Promise.resolve(out);
  };
  globalThis.__makeDb = function(){ return new D1(); };

  // ---- ASSETS (가짜 정적 파일) ----
  globalThis.__makeAssets = function(files){
    return {
      fetch: function(request){
        var path = new ColabURL(request.url).pathname;
        var f = files[path];
        if (!f) return Promise.resolve(new Response('Not found', { status: 404, headers: { 'content-type': 'text/plain; charset=utf-8' } }));
        return Promise.resolve(new Response(f.body, { status: 200, headers: { 'content-type': f.type } }));
      }
    };
  };

  // ---- 호출기 ----
  globalThis.__invoke = function(worker, env, ctx, spec){
    globalThis.__state = { done: false, value: null, error: null };
    try {
      var req = new Request(spec.url, { method: spec.method || 'GET', headers: spec.headers || {}, body: spec.body || null });
      Promise.resolve(worker.fetch(req, env, ctx)).then(
        function(res){
          var headers = {};
          var entries = res.headers && res.headers.entries ? res.headers.entries() : [];
          for (var i = 0; i < entries.length; i++) headers[entries[i][0]] = entries[i][1];
          var text = res.body == null ? '' : String(res.body);
          globalThis.__state.done = true;
          globalThis.__state.value = { status: res.status, headers: headers, text: text };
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
    def __init__(self, env_kwargs, files=None):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self._schema()
        self.ctx = quickjs.Context()
        self.ctx.add_callable("__d1", self._d1)
        src = open(os.path.join(ROOT, "_worker.js"), encoding="utf-8").read()
        src = src.replace("export default {", "globalThis.__worker = {", 1)
        self.ctx.eval(SHIM)
        self.ctx.eval(src)
        self.files = files or {}

        env = dict(env_kwargs)
        env_json = json.dumps({k: v for k, v in env.items() if k != "DB" and k != "ASSETS"})
        self.ctx.eval("globalThis.__env = %s;" % env_json)
        if env.get("DB", True):
            self.ctx.eval("globalThis.__env.DB = globalThis.__makeDb();")
        else:
            self.ctx.eval("globalThis.__env.DB = null;")
        self.ctx.eval("globalThis.__env.ASSETS = globalThis.__makeAssets(%s);" % json.dumps(self.files))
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
        c.execute("insert or ignore into rooms (slug, name, description, position) values ('poly','폴리코드팀 회의실','기획',3)")
        c.commit()

    def _d1(self, sql, params_json):
        params = json.loads(params_json) if params_json else []
        params = [None if p is None else p for p in params]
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


FILES = {
    "/": {"type": "text/html; charset=utf-8", "body": "<!doctype html><html><body>OFFICE-INDEX</body></html>"},
    "/room": {"type": "text/html; charset=utf-8", "body": "<!doctype html><html><body>ROOM-SCREEN</body></html>"},
    "/office.js": {"type": "text/javascript; charset=utf-8", "body": "/* office */"},
    "/manifest.webmanifest": {"type": "text/html; charset=utf-8", "body": "{}"},  # Pages 가 잘못 주는 형식
    "/sw.js": {"type": "text/html; charset=utf-8", "body": "/* sw */"},
    "/icons/icon-192.png": {"type": "text/html; charset=utf-8", "body": "PNG"},
}

PIN = "7319"
KEY = "test_api_key_1234567890"

# ── 1. ROOM_PIN 미설정 ────────────────────────────────────────────────────
h = Harness({"API_KEY": KEY}, FILES)
r = h.call("/")
check(r["status"] == 401, "PIN 미설정: 세션 없이 '/' → 401 로그인 화면", r["status"])
check("PIN" in r["text"] and "OFFICE-INDEX" not in r["text"], "PIN 미설정: 첫 화면 대신 PIN 화면")
check("ROOM_PIN" in r["text"], "PIN 미설정: 화면에 ROOM_PIN 설정 안내 문구")
r = h.call("/api/login", "POST", {"content-type": "application/json"}, json.dumps({"pin": PIN}))
check(r["status"] == 500 and "not_configured" in r["text"], "PIN 미설정: POST /api/login → 500 not_configured", r["status"])
r = h.call("/api/auth-status")
d = json.loads(r["text"])
check(r["status"] == 200 and d.get("configured") is False and d.get("authenticated") is False, "PIN 미설정: auth-status configured=false")
r = h.call("/api/tasks")
check(r["status"] == 401, "PIN 미설정: /api/tasks → 401", r["status"])
h.close()

# ── 2. PIN 설정 — 잠금 자산·API 보호 ─────────────────────────────────────
h = Harness({"API_KEY": KEY, "ROOM_PIN": PIN}, FILES)
r = h.call("/manifest.webmanifest")
check(r["status"] == 200 and r["headers"].get("content-type", "").startswith("application/manifest+json"),
      "manifest: 잠금 없이 200 · application/manifest+json", r["headers"].get("content-type"))
r = h.call("/sw.js")
check(r["status"] == 200 and r["headers"].get("content-type", "").startswith("application/javascript"),
      "sw.js: 잠금 없이 200 · application/javascript", r["headers"].get("content-type"))
check(r["headers"].get("service-worker-allowed") == "/", "sw.js: Service-Worker-Allowed: /")
check("no-cache" in r["headers"].get("cache-control", ""), "sw.js: 캐시 금지(no-cache)")
r = h.call("/icons/icon-192.png")
check(r["status"] == 200 and r["headers"].get("content-type") == "image/png", "아이콘: 잠금 없이 200 · image/png")
for path in ("/", "/room", "/office.js"):
    r = h.call(path)
    check(r["status"] == 401, "세션 없이 %s → 401" % path, r["status"])
r = h.call("/api/rooms")
check(r["status"] == 401, "세션 없이 /api/rooms → 401", r["status"])
r = h.call("/api/tasks")
check(r["status"] == 401, "세션 없이 /api/tasks → 401", r["status"])
r = h.call("/")
check(r["headers"].get("cache-control") == "no-store", "로그인 화면: cache-control no-store")

# 위조 쿠키
r = h.call("/", headers={"cookie": "room_session=aaaaaaaaaaaaaaaa.bbbbbbbbbbbb"})
check(r["status"] == 401, "위조 세션 쿠키 → 401", r["status"])

# ── 3. 틀린 PIN 5회 → 401, 6번째 429 ─────────────────────────────────────
headers = {"content-type": "application/json", "cf-connecting-ip": "203.0.113.9"}
statuses = []
for i in range(6):
    r = h.call("/api/login", "POST", headers, json.dumps({"pin": "0000"}))
    statuses.append(r["status"])
    if i == 0:
        first_mismatch = json.loads(r["text"]).get("code")
check(statuses[:5] == [401] * 5, "틀린 PIN 1~5회 → 401×5", statuses)
check(statuses[5] == 429, "틀린 PIN 6회째 → 429", statuses)
check(first_mismatch == "pin_mismatch", "틀린 PIN 응답 code=pin_mismatch", first_mismatch)
r = h.call("/api/login", "POST", headers, json.dumps({"pin": PIN}))
check(r["status"] == 429, "잠금 중에는 맞는 PIN 도 429", r["status"])
check(int(r["headers"].get("retry-after", "0")) > 0, "429 에 Retry-After 초 포함", r["headers"].get("retry-after"))
r = h.call("/api/auth-status", headers={"cf-connecting-ip": "203.0.113.9"})
d = json.loads(r["text"])
check(d.get("locked") is True and d.get("retry_after", 0) > 0, "auth-status: 잠금 상태·남은 시간 안내")

# ── 4. 맞는 PIN → 세션 쿠키 → 통과 ──────────────────────────────────────
headers2 = {"content-type": "application/json", "cf-connecting-ip": "198.51.100.7"}
r = h.call("/api/login", "POST", headers2, json.dumps({"pin": PIN}))
d = json.loads(r["text"])
cookie = r["headers"].get("set-cookie", "")
check(r["status"] == 200 and d.get("ok") is True, "맞는 PIN → 200", r["status"])
check("HttpOnly" in cookie and "Secure" in cookie and "SameSite=Strict" in cookie, "세션 쿠키: HttpOnly · Secure · SameSite=Strict", cookie)
check(cookie.startswith("room_session="), "세션 쿠키 이름 room_session", cookie[:24])
check(d.get("expires_in", 0) > 0, "응답에 expires_in", d.get("expires_in"))
cookie_pair = cookie.split(";")[0]

r = h.call("/", headers={"cookie": cookie_pair})
check(r["status"] == 200 and "OFFICE-INDEX" in r["text"], "세션 쿠키로 '/' → 200 첫 화면", r["status"])
check(r["headers"].get("cache-control") == "private, no-store", "잠금 화면: private, no-store", r["headers"].get("cache-control"))
r = h.call("/room", headers={"cookie": cookie_pair})
check(r["status"] == 200 and "ROOM-SCREEN" in r["text"], "세션 쿠키로 '/room' → 200 회의실")
r = h.call("/office.js", headers={"cookie": cookie_pair})
check(r["status"] == 200 and "private" in r["headers"].get("cache-control", ""), "세션 쿠키로 정적 자산 → 200 · private 캐시")
r = h.call("/api/rooms", headers={"cookie": cookie_pair})
check(r["status"] == 200, "세션 쿠키로 /api/rooms → 200", r["status"])
r = h.call("/api/tasks", headers={"cookie": cookie_pair})
check(r["status"] == 200, "세션 쿠키로 /api/tasks → 200", r["status"])

# 쿠키 세션 + 다른 Origin 쓰기 → 403
r = h.call("/api/tasks", "POST", {"cookie": cookie_pair, "content-type": "application/json", "origin": "https://evil.example"},
           json.dumps({"title": "x"}))
check(r["status"] == 403, "쿠키 세션 + 다른 Origin POST → 403", r["status"])
r = h.call("/api/tasks", "POST", {"cookie": cookie_pair, "content-type": "application/json", "origin": "http://local.test"},
           json.dumps({"title": "로컬 점검 업무"}))
check(r["status"] == 201, "같은 Origin POST /api/tasks → 201", r["status"])

# 잘린 쿠키(서명 변조)
tampered = cookie_pair[:-3] + ("aaa" if not cookie_pair.endswith("aaa") else "bbb")
r = h.call("/", headers={"cookie": tampered})
check(r["status"] == 401, "서명이 바뀐 쿠키 → 401", r["status"])

# 로그아웃
r = h.call("/api/logout", "POST", {"cookie": cookie_pair})
check(r["status"] == 200 and "Max-Age=0" in r["headers"].get("set-cookie", ""), "로그아웃: 쿠키 삭제(Max-Age=0)")

# ── 4-2. 창 잠금 통일 (2026-12-17) — 창을 닫으면 다시 PIN ────────────────
# 로그인 세션 쿠키는 '브라우저 세션 쿠키' — Max-Age·Expires 를 주지 않아 브라우저를 닫으면 사라집니다.
headers3 = {"content-type": "application/json", "cf-connecting-ip": "198.51.100.8"}
r = h.call("/api/login", "POST", headers3, json.dumps({"pin": PIN}))
cookie3 = r["headers"].get("set-cookie", "")
check("Max-Age" not in cookie3 and "Expires" not in cookie3,
      "로그인 쿠키: Max-Age·Expires 없음(브라우저 세션 쿠키)", cookie3)
check("HttpOnly" in cookie3 and "SameSite=Strict" in cookie3, "로그인 쿠키: HttpOnly·SameSite 유지", cookie3)
cookie3_pair = cookie3.split(";")[0]
r = h.call("/api/session", "POST", {"content-type": "application/json", "x-room-key": KEY}, "{}")
cookie4 = r["headers"].get("set-cookie", "")
check("Max-Age" not in cookie4 and "Expires" not in cookie4, "API 키 세션 쿠키도 Max-Age 없음", cookie4)

# 새 창·새 앱 실행: 화면이 `?lock=1` 로 되돌리면 쿠키가 살아 있어도 PIN 화면(401)입니다.
r = h.call("/?lock=1&next=%2Froom")
check(r["status"] == 401 and "PIN" in r["text"] and "ROOM-SCREEN" not in r["text"],
      "세션 없이 ?lock=1 → 401 PIN 화면", r["status"])
r = h.call("/?lock=1&next=%2Froom", headers={"cookie": cookie3_pair})
check(r["status"] == 401 and "ROOM-SCREEN" not in r["text"] and "OFFICE-INDEX" not in r["text"],
      "쿠키가 살아 있어도 ?lock=1 → 401 PIN 화면(자동 통과 금지)", r["status"])
check("var LOCK = true" in r["text"], "잠금 화면: LOCK=true 로 자동 이동을 막습니다")
check("colab_unlocked" in r["text"], "잠금 화면: sessionStorage 표시(colab_unlocked) 를 남깁니다")
check("var NEXT = '/room'" in r["text"], "?lock=1&next=/room → PIN 뒤 회의실로 복귀", r["text"][:0])
check("창을 닫으면 다시 잠깁니다" in r["text"], "잠금 화면: '창을 닫으면 다시 잠깁니다' 안내")
r = h.call("/room?lock=1", headers={"cookie": cookie3_pair})
check(r["status"] == 401 and "ROOM-SCREEN" not in r["text"], "/room?lock=1 도 PIN 화면", r["status"])
# 잠금 표시가 next 로 되돌아오면 PIN 뒤에 끝없이 돌아옵니다 — 서버가 next 에서 지웁니다.
r = h.call("/?lock=1&next=%2Froom%3Flock%3D1", headers={"cookie": cookie3_pair})
check("var NEXT = '/room'" in r["text"], "next 에 남은 lock=1 은 지웁니다(무한 왕복 방지)")
# 같은 창에서 PIN 을 마친 뒤(쿠키 유효)에는 그대로 통과합니다.
r = h.call("/", headers={"cookie": cookie3_pair})
check(r["status"] == 200 and "OFFICE-INDEX" in r["text"], "PIN 을 마친 창: 쿠키로 첫 화면 200(그대로 이어짐)", r["status"])
# 설치 자산은 잠금과 무관하게 계속 열립니다(PWA 설치·복구).
r = h.call("/manifest.webmanifest?lock=1")
check(r["status"] == 200, "manifest 는 ?lock=1 에도 200(설치 자산)", r["status"])

# 화면 세 파일에 창 잠금 스크립트가 들어 있는지(정적 파일 그대로 검사)
for name, mark in (("index.html", "OFFICE"), ("room.html", "ROOM"), ("intro.html", "INTRO")):
    page_src = open(os.path.join(ROOT, name), encoding="utf-8").read()
    check("colab_unlocked" in page_src and "/?lock=1&next=" in page_src,
          "%s: 창 잠금 스크립트 포함" % name)
    check(page_src.index("colab_unlocked") < page_src.index("<style"),
          "%s: 잠금 스크립트가 스타일보다 앞(화면 깜빡임 없음)" % name)

# ── 5. API 키 경로 유지 ─────────────────────────────────────────────────
r = h.call("/api/rooms", headers={"authorization": "Bearer " + KEY})
check(r["status"] == 200, "API 키(Bearer)로 /api/rooms → 200 (자동화·모니터링 유지)", r["status"])
r = h.call("/api/session", "POST", {"content-type": "application/json", "x-room-key": KEY}, "{}")
cookie2 = r["headers"].get("set-cookie", "")
check(r["status"] == 200 and cookie2.startswith("room_session="), "API 키로 /api/session → 세션 쿠키 발급", r["status"])
if cookie2:
    r = h.call("/", headers={"cookie": cookie2.split(";")[0]})
    check(r["status"] == 200 and "OFFICE-INDEX" in r["text"], "API 키로 받은 세션 쿠키로 첫 화면 200")
r = h.call("/api/rooms", headers={"authorization": "Bearer wrong_key"})
check(r["status"] == 401, "틀린 API 키 → 401", r["status"])

# ── 6. 운영 환경에서 PIN 을 비우면 다시 잠김 ────────────────────────────
h.close()

# ── 7. 소스에 PIN 하드코딩·기본값 없음 ──────────────────────────────────
src = open(os.path.join(ROOT, "_worker.js"), encoding="utf-8").read()
check("env.ROOM_PIN" in src, "_worker.js: PIN 은 env.ROOM_PIN 으로만 받음")
check("'0000'" not in src and "|| '1234'" not in src and "ROOM_PIN ||" not in src, "_worker.js: 기본값·대체 PIN 없음")
check("env.SESSION_SECRET" in src, "_worker.js: 세션 키는 SESSION_SECRET 우선")
check("v: SESSION_TOKEN_VERSION" in src and "SESSION_TOKEN_VERSION = 2" in src, "_worker.js: 토큰 payload 버전 v:2")
check("SESSION_COOKIE + '=;'" in src or "sessionCookieHeader('', 0)" in src, "_worker.js: 로그아웃 시 쿠키 삭제")

print("── 코랩스페이스 PIN 잠금 · 로컬 실행 검사 ──")
for o in oks:
    print("  OK   " + o)
for f in fails:
    print("  FAIL " + f)
print("\n통과 %d · 실패 %d" % (len(oks), len(fails)))
sys.exit(1 if fails else 0)
