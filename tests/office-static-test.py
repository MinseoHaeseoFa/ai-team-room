#!/usr/bin/env python3
"""
실바니안 오피스 정적 검사 (office.html / office.js / office-scene.js)

    python3 tests/office-static-test.py

무대 파일이 지켜야 할 규칙만 검사합니다.
  · 금지어 '존' 0건 (UI·메뉴·간판 어디에도)
  · 클로드 표기 0건 (장면·현황판·명부)
  · 똑순이(ttoksuni)가 PEOPLE · SEC_WORKERS 에 '휴가 중'으로 들어 있을 것
  · 시점 프리셋 5개(전체·김팀장 중앙석·비서실·폴리코드팀·회의·휴게공간)
  · Three.js 의존 없음 (importmap / three 모듈)
  · 무대 그림(webp) 존재
  · JS 문법(esprima 가 있으면)
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
fails = []
oks = []


def read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read()


html = read("office.html")
js = read("office.js")
scene = read("office-scene.js")

# 1) 금지어
for name, src in (("office.html", html), ("office.js", js), ("office-scene.js", scene)):
    n = src.count("존")
    (oks if n == 0 else fails).append(f"금지어 '존' {name}: {n}건")
    # '존'이 든 단어도 없어야 합니다(예: 존재, 존중).
    for m in re.finditer(r"[가-힣]*존[가-힣]*", src):
        fails.append(f"금지어가 든 낱말 {name}: {m.group(0)}")

# 2) 클로드 표기 — 주석은 제외한 화면 문자열에서
ui_strings = re.findall(r"'([^']{0,80})'", js) + re.findall(r">([^<>{}]{1,80})<", html)
claude_ui = [s for s in ui_strings if "클로드" in s]
(oks if not claude_ui else fails).append(f"클로드 UI 표기: {len(claude_ui)}건")
if "클로드" in scene:
    fails.append("office-scene.js 에 클로드 표기가 남아 있습니다")

# 3) 똑순이
if "'ttoksuni'" in js and "fixedStatus" in js and "휴가 중" in js:
    oks.append("똑순이: PEOPLE + fixedStatus(휴가 중)")
else:
    fails.append("똑순이(ttoksuni) PEOPLE/fixedStatus 누락")
if re.search(r"SEC_WORKERS[\s\S]{0,400}ttoksuni", js):
    oks.append("똑순이: SEC_WORKERS 포함")
else:
    fails.append("똑순이(ttoksuni) SEC_WORKERS 누락")

# 4) 프리셋 5개
views = re.findall(r'data-view="([^"]+)"', html)
want = ["all", "kim", "secretariat", "poly", "common"]
(oks if views == want else fails).append(f"시점 프리셋: {views}")

# 5) Three.js 의존 제거
if "importmap" in html or "three.module" in html or "from 'three'" in scene:
    fails.append("Three.js 의존이 남아 있습니다")
else:
    oks.append("Three.js 의존 없음")

# 6) 무대 그림
webp = os.path.join(ROOT, "office-sylvanian.webp")
if os.path.exists(webp) and os.path.getsize(webp) > 100 * 1024:
    oks.append(f"무대 그림: office-sylvanian.webp ({os.path.getsize(webp)//1024}KB)")
else:
    fails.append("무대 그림 office-sylvanian.webp 없음/너무 작음")

# 7) 실시간 벽시계 · 부서 현판
for token, label in (("sy-clock", "벽시계"), ("sy-sign", "부서 현판"), ("Asia/Seoul", "KST 계산")):
    (oks if token in scene else fails).append(f"{label}: {'있음' if token in scene else '없음'}")

# 8) 문법
try:
    import esprima  # type: ignore
    for name, src in (("office.js", js), ("office-scene.js", scene)):
        try:
            esprima.parseModule(src)
            oks.append(f"문법 {name}: OK")
        except Exception as e:  # noqa: BLE001
            fails.append(f"문법 {name}: {e}")
except ImportError:
    oks.append("문법 검사: esprima 없음(건너뜀)")

print("── 실바니안 오피스 정적 검사 ──")
for o in oks:
    print("  OK   " + o)
for f in fails:
    print("  FAIL " + f)
print(f"\n통과 {len(oks)} · 실패 {len(fails)}")
sys.exit(1 if fails else 0)
