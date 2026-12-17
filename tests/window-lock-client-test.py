#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
코랩스페이스 '창 잠금' — 화면 스크립트 실행 검사 (2026-12-17)

    python3 tests/window-lock-client-test.py

화면(index.html · room.html · intro.html)의 <head> 에 들어 있는 창 잠금 스크립트를
그대로 뽑아 quickjs 로 실행합니다. 브라우저 없이도 '창을 닫았다 다시 열었을 때'의
판단(location.replace 로 `?lock=1` 이동)이 맞는지, 세 파일이 같은 규칙인지 봅니다.

검사 항목
  1. 세 화면의 잠금 스크립트가 같은 글자인가(통일)
  2. sessionStorage 표시가 없으면 → /?lock=1&next=<원래 주소> 로 이동
  3. 표시가 있으면 → 이동하지 않음(새로고침·같은 탭 이동은 그대로)
  4. 회의실(/room)로 이동할 때 next 가 정확히 인코딩되는가
  5. 이미 잠금 화면(?lock=1)이면 그대로 둔다(무한 왕복 방지)
  6. sessionStorage 를 쓸 수 없는 브라우저에서는 잠그지 않는다(끝없는 PIN 화면 방지)
  7. 스크립트가 <style> 보다 앞(내용이 깜빡이지 않음)
"""
import json
import os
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
        fails.append(msg + ((" — " + str(detail)) if detail else ""))


PAGES = ("index.html", "room.html", "intro.html")


def read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read()


def lock_script(src):
    """<head> 의 창 잠금 IIFE 만 뽑습니다."""
    i = src.index("var FLAG = 'colab_unlocked';")
    start = src.rindex("(function () {", 0, i)
    end = src.index("})();", i) + len("})();")
    return src[start:end]


scripts = {}
for name in PAGES:
    src = read(name)
    scripts[name] = lock_script(src)
    check(src.index("var FLAG = 'colab_unlocked';") < src.index("<style"),
          "%s: 잠금 스크립트가 <style> 앞" % name)

first = scripts[PAGES[0]]
for name in PAGES[1:]:
    check(scripts[name] == first, "%s: 잠금 스크립트가 index.html 과 같음(규칙 통일)" % name)

SHIM = r"""
var __nav = null;
globalThis.__result = function () { return __nav; };
globalThis.location = {
  pathname: '/',
  search: '',
  replace: function (u) { __nav = u; }
};
globalThis.__storage = (function () {
  var store = {};
  return {
    getItem: function (k) { return Object.prototype.hasOwnProperty.call(store, k) ? store[k] : null; },
    setItem: function (k, v) { store[k] = String(v); },
    removeItem: function (k) { delete store[k]; }
  };
})();
globalThis.sessionStorage = globalThis.__storage;
"""


def run(script, pathname="/", search="", unlocked=False, blocked=False, lock_page=False):
    ctx = quickjs.Context()
    ctx.eval(SHIM)
    ctx.eval("globalThis.location.pathname = %s; globalThis.location.search = %s;"
             % (json.dumps(pathname), json.dumps(search)))
    if blocked:
        ctx.eval("globalThis.sessionStorage = { getItem: function(){ throw new Error('blocked'); },"
                 " setItem: function(){ throw new Error('blocked'); }, removeItem: function(){ throw new Error('blocked'); } };")
    elif unlocked:
        ctx.eval("globalThis.sessionStorage.setItem('colab_unlocked','1');")
    ctx.eval(script)
    return json.loads(ctx.eval("JSON.stringify(globalThis.__result())"))


S = scripts["index.html"]

# 1) 새 창(표시 없음) → 잠금 화면으로
nav = run(S)
check(nav == "/?lock=1&next=%2F", "새 창: 첫 화면은 잠금 화면으로", nav)

# 2) 회의실을 새 창에서 열면 그 주소를 기억
nav = run(S, pathname="/room")
check(nav == "/?lock=1&next=%2Froom", "새 창: /room → 잠금 뒤 /room 복귀", nav)

# 3) 주소에 조건(?a=1)이 붙어도 그대로 물려줌
nav = run(S, pathname="/room", search="?room=poly")
check(nav == "/?lock=1&next=%2Froom%3Froom%3Dpoly", "새 창: 쿼리까지 next 로 전달", nav)

# 3-1) 예전 ?key=·?passcode= 는 잠금 화면 주소로 옮기지 않음(M-4)
nav = run(S, pathname="/room", search="?key=abcd1234&room=poly")
check(nav == "/?lock=1&next=%2Froom%3Froom%3Dpoly", "새 창: ?key= 는 next 에서 제외(주소에 키가 남지 않음)", nav)
nav = run(S, pathname="/room", search="?passcode=abcd1234")
check(nav == "/?lock=1&next=%2Froom", "새 창: ?passcode= 만 있으면 next 는 경로만", nav)

# 4) 같은 창(표시 있음) → 새로고침·같은 탭 이동 그대로
for pathname, search in (("/", ""), ("/room", ""), ("/intro", ""), ("/room", "?a=1")):
    nav = run(S, pathname=pathname, search=search, unlocked=True)
    check(nav is None, "같은 창: %s%s 는 잠그지 않음" % (pathname, search or ""), nav)

# 5) 이미 잠금 화면이면 그대로 둔다
nav = run(S, pathname="/", search="?lock=1&next=%2Froom")
check(nav is None, "잠금 화면: 다시 잠금 화면으로 보내지 않음", nav)
nav = run(S, pathname="/", search="?lock=1", unlocked=False)
check(nav is None, "잠금 화면(?lock=1): 그대로 둠", nav)

# 6) sessionStorage 를 못 쓰는 브라우저 → 잠그지 않음(무한 왕복 방지)
nav = run(S, blocked=True)
check(nav is None, "저장소 차단 브라우저: 잠그지 않음", nav)

# 7) 스크립트가 남기는 표시 이름이 로그인 화면과 같아야 합니다.
worker = read("_worker.js")
check("sessionStorage.setItem(FLAG, '1')" in worker,
      "_worker.js 로그인 화면: PIN 성공 시 같은 표시(colab_unlocked)를 남김")
check("var FLAG = 'colab_unlocked'" in worker,
      "_worker.js 로그인 화면: 표시 이름이 화면과 같음")

print("── 코랩스페이스 창 잠금 · 화면 스크립트 검사 ──")
for o in oks:
    print("  OK   " + o)
for f in fails:
    print("  FAIL " + f)
print("\n통과 %d · 실패 %d" % (len(oks), len(fails)))
sys.exit(1 if fails else 0)
