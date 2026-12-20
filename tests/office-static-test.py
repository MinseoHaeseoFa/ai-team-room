#!/usr/bin/env python3
"""
코랩스페이스 (Co-Lab Space) 정적 검사 (index.html / office.js / office-scene.js / room.html / _worker.js)

    python3 tests/office-static-test.py

무대 파일이 지켜야 할 규칙만 검사합니다.
  · 금지어 '존' 0건 (UI·메뉴·간판 어디에도)
  · 클로드 표기 0건 (장면·현황판·명부)
  · 똑순이(ttoksuni)가 PEOPLE · SEC_WORKERS 에 '휴가 중'으로 들어 있을 것
  · 시점 프리셋 5개(전체·김팀장 중앙석·비서실·폴리코드팀·회의·휴게공간)
  · Three.js 의존 없음 (importmap / three 모듈)
  · 무대 그림(webp) 존재
  · 오피스 명칭 '코랩스페이스 (Co-Lab Space)' 통일, '실바니안 오피스' 표기 0건
  · 선택 표시에 점선(dashed) 0건
  · 화면 경로 — 첫 화면 '/' = 코랩스페이스(index.html), 회의실 '/room'(room.html),
    /office·/office.html → / 리다이렉트
  · 명칭 — 첫 화면 제목/HUD = '코랩스페이스 (Co-Lab Space)', 회의실 = '코랩스페이스 회의실',
    'AI 팀 회의실'·'김팀장 중앙 총괄' 같은 부제 0건
  · 방 구성 — schema.sql 시드 = general / secretariat / poly 3개, audit·village·creative 0건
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


html = read("index.html")      # 첫 화면 = 코랩스페이스
js = read("office.js")
scene = read("office-scene.js")
room = read("room.html")       # 회의실
worker = read("_worker.js")

# 1) 금지어
for name, src in (("index.html", html), ("office.js", js), ("office-scene.js", scene)):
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

# 8) 명칭 통일 · 선택 표시 점선 없음
if "코랩스페이스 (Co-Lab Space)" in html and "<b>코랩스페이스 <span class=\"en\">(Co-Lab Space)</span></b>" in html:
    oks.append("명칭: 제목·HUD 타이틀 = 코랩스페이스 (Co-Lab Space)")
else:
    fails.append("코랩스페이스 (Co-Lab Space) 명칭이 index.html 제목/HUD에 없습니다")
for name, src in (("index.html", html), ("office.js", js), ("office-scene.js", scene)):
    left = src.count("실바니안")
    (oks if left == 0 else fails).append(f"'실바니안' 잔여 표기 {name}: {left}건")
if "dashed" in html:
    fails.append("선택 표시에 dashed(점선)가 남아 있습니다")
else:
    oks.append("점선(dashed) 0건")
if "signFont" in scene:
    oks.append("현판 글자 크기: 화면 기준 보정(signFont)")
else:
    fails.append("현판 글자 크기 보정(signFont) 누락")

# 9) 화면 경로 — 첫 화면 '/' = 코랩스페이스, 회의실 '/room'
if 'href="/room"' in html and "href=\"/room?room=general\"" in js:
    oks.append("코랩스페이스 → 회의실 링크: /room")
else:
    fails.append("코랩스페이스의 회의실 링크가 /room 이 아닙니다")
if re.search(r'class="home-link office-link" href="/"', room):
    oks.append("회의실 → 코랩스페이스 링크: /")
else:
    fails.append("회의실(room.html)의 코랩스페이스 링크가 / 가 아닙니다")
if "url.pathname === '/office'" in worker and "url.pathname === '/room/'" in worker:
    oks.append("_worker.js: /office·/office.html → / 리다이렉트")
else:
    fails.append("_worker.js 의 /office 리다이렉트 누락")

# 10) 명칭 통일 — 첫 화면 · 회의실
if "<title>🐻 코랩스페이스 (Co-Lab Space)</title>" in html:
    oks.append("첫 화면 제목: 🐻 코랩스페이스 (Co-Lab Space)")
else:
    fails.append("index.html <title> 이 '🐻 코랩스페이스 (Co-Lab Space)' 가 아닙니다")
title_line = re.search(r"<title>([^<]*)</title>", html).group(1) if re.search(r"<title>([^<]*)</title>", html) else ""
(oks if "김팀장 중앙 총괄" not in title_line else fails).append("첫 화면 <title> 에 '김팀장 중앙 총괄' 없음")
if "<small>함께 일하다(Collaborate) + 실험실(Lab)</small>" in html:
    oks.append("첫 화면 HUD 부제: 함께 일하다(Collaborate) + 실험실(Lab)")
else:
    fails.append("index.html HUD 부제가 '함께 일하다(Collaborate) + 실험실(Lab)' 만 남은 형태가 아닙니다")
if "<title>코랩스페이스 회의실</title>" in room:
    oks.append("회의실 제목: 코랩스페이스 회의실")
else:
    fails.append("room.html <title> 이 '코랩스페이스 회의실' 이 아닙니다")
if "<b>코랩스페이스 회의실</b>" in room:
    oks.append("회의실 사이드바 타이틀: 코랩스페이스 회의실")
else:
    fails.append("room.html 사이드바 타이틀이 '코랩스페이스 회의실' 이 아닙니다")
for name, src in (("index.html", html), ("room.html", room), ("_worker.js", worker)):
    n = src.count("AI 팀 회의실")
    (oks if n == 0 else fails).append(f"'AI 팀 회의실' 잔여 표기 {name}: {n}건")

# 11) 방 구성 — schema.sql 시드 = general / secretariat / poly (주석 줄은 제외)
schema = read("schema.sql")
schema_sql = "\n".join(l for l in schema.splitlines() if not l.strip().startswith("--"))
for slug in ("general", "secretariat", "poly"):
    has = ("('" + slug + "'") in schema_sql
    (oks if has else fails).append("schema.sql 방 '" + slug + "': " + ("있음" if has else "없음"))
for slug in ("audit", "village", "creative"):
    n = schema_sql.count("('" + slug + "'")
    (oks if n == 0 else fails).append(f"schema.sql 예전 방 '{slug}' 시드: {n}건")
if "state.rooms.length" in room and "localStorage.setItem('ai_team_room_room'" in room:
    oks.append("회의실: 저장된 방이 없으면 첫 방으로 이동")
else:
    fails.append("room.html 에 사라진 방을 첫 방으로 옮기는 처리 누락")

# 12) 쿠사리 빌리지 복귀 링크 — 첫 화면 우측 상단 HUD(.topright)
topright = re.search(r'<div class="topright">([\s\S]*?)</header>', html)
topright_html = topright.group(1) if topright else ""
if 'href="https://kusari-village.vercel.app/"' in topright_html:
    oks.append("첫 화면 HUD → 쿠사리 빌리지 복귀 링크: https://kusari-village.vercel.app/")
else:
    fails.append("index.html 우측 상단 HUD(.topright)에 쿠사리 빌리지(https://kusari-village.vercel.app/) 링크가 없습니다")
if re.search(r'class="hud-link village-link"[^>]*href="https://kusari-village\.vercel\.app/"', topright_html or html):
    oks.append("복귀 링크 표기·톤: hud-link village-link (🏡)")
else:
    fails.append("쿠사리 빌리지 링크가 hud-link village-link 스타일로 달려 있지 않습니다")
if re.search(r'class="hud-link village-link"[^>]*aria-label="[^"]*쿠사리 빌리지', topright_html or html):
    oks.append("복귀 링크: 좁은 화면에서도 이름이 남는 aria-label")
else:
    fails.append("쿠사리 빌리지 링크에 aria-label(쿠사리 빌리지)이 없습니다")
if re.search(r'\.village-link', html) and ".village-link .short{display:none}" in html and ".hud-link .full{display:none}" in html:
    oks.append("HUD 반응형: 좁은 화면에서 짧은 라벨(빌리지)로 전환")
else:
    fails.append("HUD 반응형 짧은 라벨(.full/.short) 규칙 누락")
if ".chip button[hidden]{display:none}" in html:
    oks.append("연결 칩: 연결됐을 때 '연결' 버튼 숨김 유지(모바일 포함)")
else:
    fails.append("모바일에서 숨긴 '연결' 버튼이 다시 보이는 문제(.chip button[hidden]) 미수정")

# 13) 쿠사리님 비서실 상호 연결 링크 — 첫 화면 HUD + 회의실 상단
OFFICE = "https://kusari-secretary-office.pages.dev/"
if re.search(r'class="hud-link office-link" href="' + re.escape(OFFICE) + r'"[^>]*target="_blank"[^>]*rel="noopener noreferrer"', topright_html):
    oks.append("첫 화면 HUD → 쿠사리님 비서실 링크(새 탭 · noopener noreferrer)")
else:
    fails.append("index.html 우측 상단 HUD 에 쿠사리님 비서실 링크가 없습니다")
if re.search(r'class="hud-link office-link"[^>]*aria-label="[^"]*비서실', topright_html):
    oks.append("비서실 링크: 좁은 화면에서도 이름이 남는 aria-label")
else:
    fails.append("비서실 링크에 aria-label(비서실)이 없습니다")
if re.search(r'class="home-link secretary-link" href="' + re.escape(OFFICE) + r'"[^>]*target="_blank"[^>]*rel="noopener noreferrer"', room):
    oks.append("회의실 상단 → 쿠사리님 비서실 링크(새 탭 · noopener noreferrer)")
else:
    fails.append("room.html 상단에 쿠사리님 비서실 링크가 없습니다")
if ".hud-link .office-link" in html or ".hud-link.office-link{" in html:
    oks.append("비서실 링크 톤: hud-link office-link")
else:
    fails.append("비서실 링크 스타일(.hud-link.office-link) 누락")
if "max-width:430px" in html and ".hud-link .label{display:none}" in html:
    oks.append("HUD 반응형: 390px 에서 바로가기 아이콘만으로 한 줄 유지")
else:
    fails.append("HUD 390px 아이콘 전용 규칙(max-width:430px) 누락")

# 14) 2026-12-17 전면 인사개편 — 김실장(비서실장) · 꼬붕이 · 똑순이 · 곰곰이(구 폴리코드팀 팀장 → 2026-12-20 해임, 연구·검증 담당 · 김실장 직할)
#     · 껄렁이(구 뮤즈) · 댕댕이 · 제민이(구 제미나이)
for nm, em in (("김실장", "🌸"), ("꼬붕이", "🐣"), ("똑순이", "🐱"),
               ("곰곰이", "🐻"), ("껄렁이", "😎"), ("댕댕이", "🐶"), ("제민이", "💎")):
    ok_worker = bool(re.search(r"'" + nm + r"':\s*\{[^}]*emoji:\s*'" + em + "'", worker))
    ok_room = ("name:'" + nm + "', emoji:'" + em + "'") in room
    ok_js = bool(re.search(r"name:\s*'" + nm + r"',\s*emoji:\s*'" + em + "'", js))
    (oks if ok_worker else fails).append(f"_worker.js AGENTS '{nm}' ({em}): {'있음' if ok_worker else '없음'}")
    (oks if ok_room else fails).append(f"room.html SENDERS '{nm}' ({em}): {'있음' if ok_room else '없음'}")
    (oks if ok_js else fails).append(f"office.js PEOPLE '{nm}' ({em}): {'있음' if ok_js else '없음'}")
for pair in (("'김비서': '김실장'", "김비서→김실장"), ("'김팀장': '김실장'", "김팀장→김실장"),
             ("'🌸 김팀장': '김실장'", "🌸 김팀장→김실장"),
             ("'뮤즈': '껄렁이'", "뮤즈→껄렁이"), ("'제미나이': '제민이'", "제미나이→제민이")):
    (oks if pair[0] in worker else fails).append(f"_worker.js 별칭 {pair[1]}: {'있음' if pair[0] in worker else '없음'}")
for pair in (("'김비서':'김실장'", "김비서→김실장"), ("'김팀장':'김실장'", "김팀장→김실장"),
             ("'뮤즈':'껄렁이'", "뮤즈→껄렁이"), ("'제미나이':'제민이'", "제미나이→제민이")):
    (oks if pair[0] in room else fails).append(f"room.html 별칭 {pair[1]}: {'있음' if pair[0] in room else '없음'}")
old_senders = [n for n in ("김팀장", "김비서", "뮤즈", "제미나이") if ("{name:'" + n + "'") in room]
(oks if not old_senders else fails).append("회의실 보내는 사람 선택지에 옛 이름 0건: " + (str(old_senders) if old_senders else "OK"))
if ("뮤즈" not in scene) and ("김팀장" not in scene) and ("제미나이" not in scene) and ("muse" not in scene) and ("gemini" not in scene):
    oks.append("office-scene.js 옛 이름(김팀장·뮤즈·제미나이·muse·gemini) 잔여 0건")
else:
    fails.append("office-scene.js 에 옛 이름이 남아 있습니다")
if re.search(r"POLY_MEMBERS\s*=\s*\[[^\]]*'gomgomi'[^\]]*'kkulreong'[^\]]*'daengdaengi'[^\]]*'jaemin'", js):
    oks.append("office.js 폴리코드팀 현황판 명단: 곰곰이·껄렁이·댕댕이·제민이")
else:
    fails.append("office.js POLY_MEMBERS 에 곰곰이·껄렁이·댕댕이·제민이가 모두 있지 않습니다")
for nm in ("김실장", "곰곰이", "제민이"):
    has_scene = ("name: '" + nm + "'") in scene
    (oks if has_scene else fails).append(f"office-scene.js 무대 이름표 '{nm}': {'있음' if has_scene else '없음'}")
for nm in ("김실장", "곰곰이", "껄렁이", "댕댕이", "꼬붕이", "똑순이"):
    has_mention = ("mentions(c, '" + nm + "')") in worker
    (oks if has_mention else fails).append("_worker.js 제민이 응답 제외 멘션 '@" + nm + "': " + ("있음" if has_mention else "없음"))
if "mentionsJimin" in worker and "mentions(text, '제민이') || mentions(text, '제미나이')" in worker:
    oks.append("_worker.js @제민이·@제미나이 멘션 판정(mentionsJimin) 있음")
else:
    fails.append("_worker.js mentionsJimin(@제민이/@제미나이) 누락")
if "values (?, '제민이'" in worker and "values (?, '제미나이'" not in worker:
    oks.append("_worker.js 자동 답글 저장 sender = '제민이'")
else:
    fails.append("_worker.js 자동 답글이 '제민이' 로 저장되지 않습니다")
if ("김실장(비서실장" in worker and "곰곰이(연구·검증 담당" in worker and "김실장 직할" in worker and "껄렁이(문서·기획" in worker
        and "댕댕이(영상·이미지" in worker and "제민이(리서치" in worker and "꼬붕이(" in worker and "똑순이(휴가 중)" in worker):
    oks.append("_worker.js 제민이 팀 구성 설명: 김실장 직할 · 곰곰이(연구·검증 담당)·껄렁이·댕댕이·제민이")
else:
    fails.append("_worker.js geminiSystemPrompt 팀 구성 설명에 새 직제 반영 누락")

# 15) 2026-12-17 폴리코드팀 📋 업무지시 — tasks API · 드로어 · 스키마
tasks_js = read("tasks.js") if os.path.exists(os.path.join(ROOT, "tasks.js")) else ""
tasks_css = read("tasks.css") if os.path.exists(os.path.join(ROOT, "tasks.css")) else ""
(oks if tasks_js and tasks_css else fails).append("업무지시 UI 파일 tasks.js · tasks.css 있음")
for nm, src in (("index.html", html), ("room.html", room)):
    (oks if 'href="./tasks.css"' in src else fails).append(nm + " tasks.css 포함")
    (oks if 'src="./tasks.js"' in src else fails).append(nm + " tasks.js 포함")
    (oks if 'data-tasks-open' in src else fails).append(nm + " 상단 📋 업무지시 메뉴(data-tasks-open)")
for tok, label in (("/api/tasks", "tasks API 경로"), ("create table if not exists tasks", "tasks 테이블 생성"),
                   ("'곰곰이'", "담당 곰곰이"), ("'폴리코드팀 전체'", "담당 폴리코드팀 전체"),
                   ("'in_progress'", "상태 in_progress")):
    (oks if tok in worker else fails).append("_worker.js " + label)
schema_txt = read("schema.sql")
(oks if "create table if not exists tasks" in schema_txt else fails).append("schema.sql tasks 테이블")
(oks if "result_note" in tasks_js and "assignee" in tasks_js and "status" in tasks_js else fails).append("tasks.js: 담당·상태·결과 메모 UI")

# 15-1) 2026-12-20 곰곰이 폴리코드팀 팀장 해임 — 직제·UI 라벨 정정(김실장 직할)
intro_html = read("intro.html") if os.path.exists(os.path.join(ROOT, "intro.html")) else ""
role_new = "폴리코드팀 · 연구·검증 담당 (김실장 직할)"
for nm, src in (("_worker.js", worker), ("room.html", room), ("office.js", js), ("intro.html", intro_html)):
    (oks if role_new in src else fails).append(f"{nm} 곰곰이 역할 표기 '{role_new}'")
legacy_leftover = [nm for nm, src in (("intro.html", intro_html), ("index.html", html), ("office-scene.js", scene), ("tasks.js", tasks_js))
                   if ("곰곰이 팀장" in src) or ("폴리코드팀 팀장" in src)]
(oks if not legacy_leftover else fails).append("현재 직제 화면·안내(intro/index/office-scene/tasks)에 '곰곰이 팀장'·'폴리코드팀 팀장' 잔여 0건"
                                               + ("" if not legacy_leftover else ": " + str(legacy_leftover)))
(oks if "'곰곰이 팀장': '곰곰이'" in worker and "'곰곰이 팀장':'곰곰이'" in room else fails).append("예전 호칭 '곰곰이 팀장' → '곰곰이' 별칭 정규화(_worker.js·room.html)")
(oks if "'곰곰이 팀장': '곰곰이'" in worker and 'update tasks set assignee' in worker else fails).append("_worker.js tasks 예전 담당('곰곰이 팀장') → '곰곰이' 정리")

# 16) 2026-12-17 와이드 2×2 · 휴게공간 복원 — '회의·휴게' 잔여 표기 0건, '휴게공간' 통일
for name, src in (("index.html", html), ("office.js", js), ("office-scene.js", scene)):
    n = src.count("회의·휴게")
    (oks if n == 0 else fails).append(f"'회의·휴게' 잔여 표기 {name}: {n}건")
(oks if "휴게공간" in scene and "휴게공간" in js else fails).append("휴게공간 명칭 통일")

# 17) 2026-12-17 홈 화면 앱(PWA) + PIN 잠금
import struct

man_path = os.path.join(ROOT, "manifest.webmanifest")
if os.path.exists(man_path):
    import json as _json
    try:
        man = _json.loads(open(man_path, encoding="utf-8").read())
    except Exception as e:  # noqa: BLE001
        man = None
        fails.append(f"manifest.webmanifest JSON 파싱 실패: {e}")
    if isinstance(man, dict):
        oks.append("manifest.webmanifest: JSON 파싱 OK")
        for key, want in (("name", "코랩스페이스"), ("short_name", "코랩스페이스"), ("start_url", "/"),
                          ("scope", "/"), ("display", "standalone"), ("theme_color", "#e8d5ba"),
                          ("background_color", "#e8d5ba"), ("lang", "ko")):
            (oks if man.get(key) == want else fails).append(f"manifest.{key} = {man.get(key)!r} (기대 {want!r})")
        icons = man.get("icons") or []
        got = {(str(i.get("sizes")), str(i.get("purpose", "any"))) for i in icons if isinstance(i, dict)}
        for need in (("192x192", "any"), ("512x512", "any"), ("192x192", "maskable"), ("512x512", "maskable")):
            (oks if need in got else fails).append(f"manifest 아이콘 {need[0]} purpose={need[1]}: {'있음' if need in got else '없음'}")
        missing_src = [i.get("src") for i in icons if not os.path.exists(os.path.join(ROOT, str(i.get("src", "")).lstrip("/")))]
        (oks if not missing_src else fails).append("manifest 아이콘 파일 존재: " + ("OK" if not missing_src else str(missing_src)))
else:
    fails.append("manifest.webmanifest 없음")


def png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", head[16:24])


for rel, want in (("icons/icon-192.png", (192, 192)), ("icons/icon-512.png", (512, 512)),
                  ("icons/icon-maskable-192.png", (192, 192)), ("icons/icon-maskable-512.png", (512, 512)),
                  ("icons/apple-touch-icon-180.png", (180, 180))):
    p = os.path.join(ROOT, rel)
    size = png_size(p) if os.path.exists(p) else None
    (oks if size == want else fails).append(f"아이콘 {rel}: {size}")

sw_path = os.path.join(ROOT, "sw.js")
sw = open(sw_path, encoding="utf-8").read() if os.path.exists(sw_path) else ""
(oks if sw else fails).append("sw.js 있음")
for tok, label in (("self.skipWaiting()", "install skipWaiting"), ("clients.claim()", "activate clients.claim"),
                   ("caches.delete", "옛 캐시 삭제")):
    (oks if tok in sw else fails).append(f"sw.js {label}")
(oks if "isApi(url.pathname)" in sw and "return;" in sw else fails).append("sw.js: /api/* 는 캐시하지 않음(fetch 가로막지 않음)")
(oks if "catch" in sw and "caches.match" in sw else fails).append("sw.js: 네트워크 우선 · 실패 시에만 캐시")

for nm, src in (("index.html", html), ("room.html", room)):
    for tok, label in (('rel="manifest" href="/manifest.webmanifest"', "manifest 링크"),
                       ('name="apple-mobile-web-app-capable"', "apple-mobile-web-app-capable"),
                       ('name="apple-mobile-web-app-status-bar-style"', "apple 상태바 스타일"),
                       ('rel="apple-touch-icon"', "apple-touch-icon"),
                       ("navigator.serviceWorker.register('/sw.js'", "서비스 워커 등록")):
        (oks if tok in src else fails).append(f"{nm}: {label}")

for tok, label in (("/api/login", "POST /api/login"), ("/api/auth-status", "GET /api/auth-status"),
                   ("env.ROOM_PIN", "PIN 은 env.ROOM_PIN"), ("sameString(", "상수시간 PIN 비교"),
                   ("LOGIN_MAX_FAILS", "실패 5회 제한"), ("429", "429 잠금 응답"),
                   ("login_attempts", "시도 기록 테이블"), ("env.SESSION_SECRET", "세션 키 분리"),
                   ("SameSite=Strict", "세션 쿠키 SameSite=Strict"), ("HttpOnly", "세션 쿠키 HttpOnly"),
                   ("isPublicAsset", "잠금 예외 자산 판정"), ("loginPageResponse", "PIN 로그인 화면"),
                   ("safeNext", "?next= 열린 리다이렉트 방지"), ("not_configured", "PIN 미설정 시 잠금 유지")):
    (oks if tok in worker else fails).append("_worker.js " + label)
(oks if "'0000'" not in worker and "change-me" not in worker else fails).append("_worker.js 에 기본 PIN 값 없음")

schema_pin = read("schema.sql")
(oks if "create table if not exists app_meta" in schema_pin else fails).append("schema.sql app_meta 테이블")
(oks if "create table if not exists login_attempts" in schema_pin else fails).append("schema.sql login_attempts 테이블")

# 18) 2026-12-18 오피스 상태 전방(모든 방)·업무지시(/api/tasks) 연동
if re.search(r"sends:\s*\['곰곰이',\s*'곰곰이 팀장'\]", js):
    oks.append("office.js PEOPLE.gomgomi.sends: 곰곰이 · 곰곰이 팀장(예전 호칭 호환)")
else:
    fails.append("office.js PEOPLE.gomgomi.sends 에 '곰곰이 팀장' 이 없습니다")
for tok, label in (
    ("/api/tasks", "업무지시 /api/tasks 조회"),
    ("/messages?limit=' + FETCH_LIMIT", "방마다 최근 메시지 조회"),
    ("Promise.all", "방·업무지시 병렬 조회"),
    ("roomSlug", "발신자 최근 글에 roomSlug 저장"),
    ("roomName", "발신자 최근 글에 roomName 저장"),
    ("created_at", "방이 달라도 created_at 시각으로 최신 비교"),
    ("'작업 중'", "상태 라벨 작업 중"),
    ("'최근 활동'", "상태 라벨 최근 활동"),
    ("'최근 3시간 내 글 없음'", "상태 라벨 최근 3시간 내 글 없음"),
    ("'in_progress'", "in_progress 업무 반영"),
    ("state.messages = bySlug[NOTICE_ROOM]", "현황판 공지·지시는 #general 맥락 유지"),
):
    (oks if tok in js else fails).append("office.js " + label)
if "isLater" in js and "msgTime" in js and "kstDayKey" in js:
    oks.append("office.js 상태 계산 도우미: msgTime · isLater · kstDayKey(Asia/Seoul)")
else:
    fails.append("office.js 상태 계산 도우미(msgTime/isLater/kstDayKey) 누락")

try:
    import esprima as _esp
    _esp.parseScript(read("usage.js"))
    oks.append("문법 usage.js: OK")
except ImportError:
    pass
except Exception as _e:  # noqa: BLE001
    fails.append("문법 usage.js: %s" % _e)

# 19) 2026-12-18 하단 독(소개·프리셋·토큰 사용량) · 📊 토큰 사용량 팝업
usage_js = read("usage.js") if os.path.exists(os.path.join(ROOT, "usage.js")) else ""
usage_css = read("usage.css") if os.path.exists(os.path.join(ROOT, "usage.css")) else ""
(oks if usage_js and usage_css else fails).append("토큰 사용량 UI 파일 usage.js · usage.css 있음")
for tok, label in (('href="./usage.css"', "usage.css 포함"), ('src="./usage.js"', "usage.js 포함"),
                   ('class="hud dock"', "하단 독(.dock) 컨테이너"), ('data-usage-open', "📊 토큰 사용량 버튼"),
                   ('class="intro-link"', "📖 소개 버튼")):
    (oks if tok in html else fails).append("index.html " + label + (": 있음" if tok in html else ": 없음"))
if re.search(r'<div class="hud dock"[^>]*>\s*<a class="intro-link"[\s\S]*?<nav class="presets"[\s\S]*?</nav>[\s\S]*?<button[^>]*data-usage-open', html):
    oks.append("index.html 하단 독 순서: 📖 소개 → 시점 프리셋 → 📊 토큰 사용량")
else:
    fails.append("index.html 하단 독 순서가 소개 → 프리셋 → 토큰 사용량이 아닙니다")
if ".dock{" in html and "gap:14px" in html and "max-width:759px" in html:
    oks.append("index.html 하단 독: 14px 간격 · 759px 이하 모바일 배치")
else:
    fails.append("index.html 하단 독 반응형(간격 14px · 759px) 누락")
for tok, label in (("/api/token-usage", "토큰 사용량 API 경로"), ("create table if not exists token_usage", "token_usage 테이블 생성"),
                   ("TOKEN_USAGE_TEAMS", "비서실·폴리코드팀 묶음"), ("'hold'", "상태 hold"), ("'unavailable'", "상태 unavailable"),
                   ("env.SECRETARY_API_KEY", "비서실 앱 즉시 푸시 비밀키"), ("warn: 80, danger: 95", "임계치 80·95")):
    (oks if tok in worker else fails).append("_worker.js " + label)
(oks if "create table if not exists token_usage" in read("schema.sql") else fails).append("schema.sql token_usage 테이블")
for tok, label in (("data-usage-open", "버튼 열기"), ("GET /api/token-usage", "수동 조회 주석"),
                   ("80", "80% 임계치"), ("95", "95% 임계치"), ("갱신 보류", "갱신 보류 배지"),
                   ("확인 불가", "확인 불가 배지"), ("이전 주기", "이전 주기 배지"), ("초기화", "빈 값 저장=미확인 초기화"),
                   ("미보고", "미보고(보고 전) 표시"), ("data-us-edit-open", "도넛 카드 클릭 편집"),
                   ("매일 09:00", "안내 문구는 서버 note 로 채움")):
    if tok == "매일 09:00":
        (oks if tok in worker else fails).append("_worker.js 폴리코드팀 안내 문구(매일 09:00 · 17:00)")
    else:
        (oks if tok in usage_js else fails).append("usage.js " + label)
for tok, label in ((".us-pct", "사용률 %"), (".us-ring-arc", "원형 도넛 진행 링"), ("stroke-linecap:round", "둥근 끝선"),
                   (".us-grid", "도넛 그리드"), ("stroke-dasharray", "점선 트랙"),
                   ('[data-level="warn"]', "80%↑ 앰버"), ('[data-level="danger"]', "95%↑ 코랄"),
                   (".us-edit", "비서실 직접 입력 편집 바"), (".us-badge.is-hold", "갱신 보류 배지"),
                   (".us-badge.is-unavail", "확인 불가 배지"), (".us-badge.is-stale", "이전 주기 배지"),
                   (".us-badge.is-none", "미보고·미확인 배지")):
    (oks if tok in usage_css else fails).append("usage.css " + label)
if "setInterval" not in usage_js and "setTimeout" in usage_js:
    oks.append("usage.js 자동 새로고침(폴링) 없음")
else:
    fails.append("usage.js 에 폴링(setInterval)이 들어 있습니다")

print("── 코랩스페이스 (Co-Lab Space) 정적 검사 ──")
for o in oks:
    print("  OK   " + o)
for f in fails:
    print("  FAIL " + f)
print(f"\n통과 {len(oks)} · 실패 {len(fails)}")
sys.exit(1 if fails else 0)
