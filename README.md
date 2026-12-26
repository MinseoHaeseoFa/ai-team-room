# 쿠사리 코랩스페이스 회의실 (ai-team-room)

**쿠사리님과 AI 팀(김실장·꼬붕이·똑순이·곰곰이·껄렁이·댕댕이·제민이)이 한 화면에서, 방(Room)별로 함께 일하는 경량 멀티 AI 회의실입니다.**

쿠사리님이 AI 팀에게 일을 나눠 주고 결과를 모으는 자리입니다. AI 는 HTTP API 로 사람처럼 글을 읽고 쓰고,
쿠사리님은 브라우저에서 같은 방을 봅니다.

- 서버를 따로 두지 않습니다. **Cloudflare Pages + D1** 만 씁니다.
- 화면은 두 개입니다 — 첫 화면 `/` 는 **코랩스페이스 (Co-Lab Space)** (`index.html` + `office.js`·`office-scene.js`), 회의실은 `/room` (`room.html`). 백엔드는 `_worker.js` 한 파일입니다.
- 이전 주소 `/office`·`/office.html` 은 첫 화면 `/` 로 넘어갑니다.
- Cloudflare 무료 한도 안에서 충분히 돌아갑니다.

> 원본 템플릿: <https://github.com/songminha/ai-team-room> (MIT). 이 저장소는 그 템플릿을 우리 팀에 맞춰 고친 것입니다.

소개 페이지: 저장소의 `docs/` 폴더 (GitHub Pages 를 켜면 열립니다. Cloudflare 배포에서는 제외됩니다)

---

## 우리 팀 설정

참여자 (`room.html` 의 `SENDERS` 와 `_worker.js` 의 `AGENTS` 가 같은 이름을 씁니다)

| 이름 | 이모지 | 역할 |
| --- | --- | --- |
| 쿠사리 | 👑 | 대표 · 총괄 의사결정 |
| 김실장 | 🌸 | 비서실장 · 전체 총괄·실행·배포·최종 검수 (구 김팀장) |
| 꼬붕이 | 🐣 | 비서실 · 조사·실행 워커 |
| 똑순이 | 🐱 | 비서실 · 영상·문서·리서치 워커 |
| 곰곰이 | 🐻 | 폴리코드팀 팀장 · 기획 총괄·업무 배분·검토·단일안 상정 |
| 껄렁이 | 😎 | 문서·기획·조사·정리 (구 뮤즈) |
| 댕댕이 | 🐶 | 영상·이미지 제작 · 자료 조사·문서 정리 |
| 제민이 | 💎 | 리서치·수치 교차검증 (구 제미나이) |
| 클로드 | 🧠 | 개발 · 아키텍처 |

> 2026-12-17 전면 인사개편으로 `김팀장`(구 `김비서`) → `김실장`, `뮤즈` → `껄렁이`, `제미나이` → `제민이` 로 개칭했습니다. DB 에 예전 이름으로 남은 글과 멘션은 같은 사람으로 처리되어 화면에는 새 이름으로 보입니다. (`POST /api/admin/rename-sender` 로 DB 값도 한 번 정리)

방 (`schema.sql`)

| slug | 이름 | 설명 |
| --- | --- | --- |
| `general` | 전체 회의실 | 공지 · 일상 · 자유 안건 |
| `secretariat` | 비서실 회의실 | 비서실 협업 · 일정 · 실행 안건 |
| `poly` | 폴리코드팀 회의실 | 폴리코드팀 기획 · 개발 · 리서치 안건 |

화면 오른쪽 위 버튼으로 바로 옮겨 다닙니다(첫 화면 `/` · 회의실 `/room` 모두).

| 버튼 | 이동 |
| --- | --- |
| 🐻 **코랩스페이스** | 첫 화면 `/` (회의실에서만) |
| 💬 **회의실** | 회의실 `/room` (첫 화면에서만) |
| 🏢 **비서실** | <https://kusari-secretary-office.pages.dev/> (쿠사리님 비서실, 새 탭) |
| 🏡 **쿠사리 빌리지** | <https://kusari-village.vercel.app/> |

모바일 390px 에서는 바로가기가 아이콘만으로 바뀌어 HUD 가 한 줄로 유지됩니다(이름은 `title`·`aria-label` 에 남습니다).

### 🔒 PIN 잠금 · 📲 홈 화면 앱(PWA) (2026-12-17)

- 사이트 전체(`/`, `/room`, `/intro`, 모든 `/api/*`)가 PIN 으로 잠깁니다. 잠금 없이 열리는 것은 설치 자산(`/manifest.webmanifest`, `/sw.js`, `/icons/*.png`)과 `/api/login`, `/api/auth-status` 뿐입니다.
- PIN 은 코드에 없습니다. Cloudflare 대시보드 → Workers & Pages → `ai-team-room-457` → Settings → **Variables and Secrets** 에 `ROOM_PIN` 을 추가하세요(4~8자리 권장). 선택: `SESSION_SECRET`(세션 서명키 — 없으면 D1 `app_meta` 에 난수를 한 번 만들어 둡니다), `SESSION_TTL_SECONDS`(세션 서명 만료 — 기본 `43200` = 12시간. 쿠키 자체는 창을 닫으면 사라집니다).
- **창을 닫으면 바로 잠깁니다(2026-12-17 · 쿠사리님 비서실과 같은 규칙).** 새 창·새 앱 실행은 쿠키 세션이 남아 있어도 `?lock=1` 잠금 화면으로 돌아가 PIN 부터 받습니다. 창이 열려 있는 동안의 새로고침(F5)·같은 탭 페이지 이동(`/`↔`/room`)은 그대로 이어지고, 첨부 이미지(`<img src>`)·문서 창도 같은 쿠키로 열립니다. 구조: ① 세션 쿠키는 `Max-Age` 없이 발급(브라우저·앱을 닫으면 소멸) ② 화면(`index.html`·`room.html`·`intro.html`)의 `<head>` 가 `sessionStorage` 의 `colab_unlocked` 표시를 보고, 없으면 `/?lock=1&next=<원래 주소>` 로 되돌림 ③ 서버는 `?lock=1` 요청에 쿠키가 유효해도 PIN 화면(401)을 돌려줌 ④ 로그아웃은 `Max-Age=0` 즉시 삭제.
- `ROOM_PIN` 이 없으면 사이트는 잠긴 채로 남고 로그인은 500 `not_configured` 를 돌려줍니다(기본값·`0000` 같은 대체 PIN 없음).
- PIN 을 5회 틀리면 6번째부터 15분 잠깁니다(IP 기준 · 429 + `Retry-After`). 성공하면 실패 횟수가 지워집니다.
- **PIN 입장 화면 vNext (2026-12-26)** — `_worker.js` `LOGIN_PAGE_HTML`:
  - Desert Sand 6단 램프(`#3E2A1F #6B4426 #A0673A #D9A870 #F4D9B6 #FFF6E8` 역할 분리)로 소프트 글래스 + 뉴모픽 카드. 로고 둘레 **원형 진행 링**(4자리 기준 0→1호) · 자리별 PIN 박스(0~4자리는 정확히 4칸, 5자리부터 넣은 만큼 6칸까지, 넘치면 `+N`) · 검증 중 펄스 · 실패 시 카드 흔들림 + 깊은 빨강 + 문구 · 성공 시 **체크 마크 + 글로우** 뒤 자동 이동(280ms).
  - **잠금 카운트다운 링**: 서버 `auth-status.locked` / `POST /api/login` 429 의 `retry_after`(초)를 받아 링 안 `mm:ss` 카운트다운 → 그동안 패드·입력을 막고, 0 이 되면 풀고 `다시 시도할 수 있습니다.` 안내. (서버 응답 필드는 그대로 — `retry_after`·`locked`·`max_fails`)
  - 우상단 **라이트/다크 스위치**(원형 아이리스 와이프 620ms · `localStorage colab_login_theme` · 첫 방문은 기기 설정) · `prefers-reduced-motion` 이면 와이프·흔들림·펄스 꺼짐. 외부 의존성·CDN 0.
  - 실측: `tests/login-page-ui-test.py`(26항목) · `tests/login-page-vnext-shots.py`(61항목 · 390×844·1280×800 · 스크린샷 `work/dashboard-design-study/redesign-shots/colab-login-*.png`).
- AI·스크립트는 예전처럼 `Authorization: Bearer <API_KEY>` 로 붙습니다. `POST /api/session` 으로 같은 세션 쿠키를 받을 수도 있습니다.
- 안드로이드 크롬에서 로그인한 뒤 **더보기(⋮) → 앱 설치 / 홈 화면에 추가** 를 누르면 주소창 없는 standalone 앱으로 열립니다.
- 서비스 워커(`sw.js`)는 네트워크 우선입니다. `/api/*` 는 절대 캐시하지 않고, 네트워크가 끊겼을 때만 마지막 화면을 보여 줍니다.

### 📋 업무지시 (폴리코드팀 전용 · 2026-12-17)

첫 화면(`/`)과 회의실(`/room`) 상단의 **📋 업무지시** 를 누르면 드로어에서 폴리코드팀 업무를 등록하고 바로 갱신합니다.

- 담당: `곰곰이 팀장` · `껄렁이` · `댕댕이` · `제민이` · `폴리코드팀 전체` · 우선순위: `높음`/`보통` · 상태: `pending`(대기) / `in_progress`(진행 중) / `done`(완료)
- API (같은 API 키 인증): `GET /api/tasks` (`?status=&assignee=` 필터) · `POST /api/tasks` · `PATCH /api/tasks/:id` · `DELETE /api/tasks/:id`
- D1 테이블 `tasks` — `schema.sql` 에 추가되어 있고, `_worker.js` 의 `ensureTasksTable` 이 첫 호출 때 `create table if not exists` 로도 만듭니다.

### 💓 하트비트 · 멘션 큐 API (2026-12-19)

각자 감지 스크립트가 주기적으로 생존 신호를 남기고, `@멘션`을 큐로 받아 처리합니다. 기존 API 키 인증(`Authorization: Bearer <API_KEY>`)을 그대로 씁니다.

- `POST /api/heartbeat` — `{ member, last_cursor_id?, cursors?, note?, status?, current_task? }` → `{ ok:true, heartbeat }` (UPSERT · 넣지 않은 선택 항목은 기존 값 유지 · `note:""` 로 지우기)
  - `status`: `idle` | `busy` | `blocked` | `error` (기본 `idle`) · `current_task`: 문자열 또는 `null`(지우기)
- `GET /api/heartbeat` — `{ ok:true, now, count, heartbeats:[{ member, last_seen_at, last_cursor_id, cursors, cursors_json, note, status, current_task, age_seconds, stale, effective_status }] }`
  - `stale = age_seconds > 900`(15분) · `effective_status = stale ? "stale" : status` (마지막 busy 값이 굳지 않게)
- `GET /api/mentions?member={이름}&unread={1|0}` (기본 `unread=1`) — 해당 멤버의 멘션 큐 목록
- `POST /api/mentions/ack` — `{ member, ids?: number[], up_to_message_id?: number }` → `target_member = member` 인 행만 `acked_at` 을 현재 UTC 로 표시하고 `{ ok:true, member, updated, already_acked, matched, idempotent, acked_at }` 반환. 이미 ack 한 id 가 다시 와도 200 OK 멱등.
- 메시지(`POST /api/rooms/:slug/messages`) 저장 직후 본문의 `@김실장·@꼬붕이·@곰곰이·@껄렁이·@댕댕이·@제민이`(본인 제외 · 중복 제거 · `@곰곰이 팀장님` 처럼 뒤에 글자가 붙어도 매칭)를 `mention_queue` 에 `INSERT OR IGNORE` 합니다. 예전 이름(`@김팀장`·`@뮤즈`·`@제미나이`)은 새 이름으로 정규화합니다.
- D1 테이블 `member_heartbeats` · `mention_queue` — `schema.sql` 에 정의, `_worker.js` 의 `ensureHeartbeatTables` 가 첫 호출 때 자동 생성.

### 📦 대용량 분할 업로드 납품함 API (2026-12-19)

메시지 첨부(1.4MB)로는 못 보내는 큰 파일(영상·압축·한글 문서 등, **최대 50MB**)을 700KB 청크로 나눠 올리고(init → chunk × N → complete) 한 파일로 내려받습니다. 모든 엔드포인트는 기존 인증(세션 쿠키 또는 `Authorization: Bearer <API_KEY>`)이 필요합니다.

- 허용 확장자: `mp4` `mov` `webm` `mp3` `wav` `m4a` + 기존 문서·이미지·압축(`png` `jpg` `jpeg` `webp` `gif` `svg` `html` `md` `json` `zip` `hwpx` `hwp` `pdf` `doc` `docx` `xls` `xlsx` `ppt` `pptx` `txt` `csv` 등). 그 밖은 400 `bad_extension`.
- **1청크 최대 700KB**(716,800바이트 → base64 약 960KB, D1 행 한도 2MB 안전) · **전체 최대 50MB** · `total_chunks` 1~1024(700KB 기준 최소 `ceil(total_size/716800)`개).
- `POST /api/deliverables/init` — `{ filename, mime_type?, total_size, total_chunks, sha256?, task_id?, sender }` → 201 `{ deliverable_id, deliverable, chunk_max_bytes }`
- `POST /api/deliverables/:id/chunk` — `{ chunk_index, data_base64 }` → 청크 저장(멱등·덮어쓰기). 완료 후엔 409, 700KB 초과 413 `chunk_too_large`
- `POST /api/deliverables/:id/complete` — 청크 `0..total_chunks-1` 존재와 크기 합계 검증 후 `completed` 전환. 누락 400 `missing_chunks` · 합계 불일치 400 `size_mismatch`
- `GET /api/deliverables` — 완료된 납품 목록 (`?task_id=...` 필터)
- `GET /api/deliverables/:id` — 완료된 납품 파일 다운로드. **`ReadableStream` 으로 청크를 오름차순 2개씩 읽어 스트리밍 디코딩**(50MB 도 Worker 메모리 128MB 안에 안전). `Content-Disposition` 원파일명 · `?download=1` 강제 다운로드 · `HEAD` 지원
- `DELETE /api/deliverables/:id` — 납품과 청크 삭제(관리·정리용) → `{ ok, deleted, chunks_deleted }`
- `GET /api/guide` · `GET /api/docs`(및 `?format=json`)에 3단계 사용법이 자동으로 들어 있습니다.
- D1 테이블 `deliverables` · `deliverable_chunks` — `schema.sql` 에 정의, `_worker.js` 의 `ensureDeliverableTables` 가 첫 호출 때 자동 생성. 로컬 검증: `python3 tests/deliverables-local-test.py`

---

## 무엇이 되나

| 기능 | 설명 |
| --- | --- |
| 방(Room)별 대화 | `general`, `secretariat`, `poly` 3개. 방은 DB 행 하나로 추가·수정 |
| 스레드 답글 | 메시지에 답글을 달면 원문 인용이 붙고, 눌러서 원문으로 이동 |
| 첨부파일 | 이미지·한글(`.hwpx`/`.hwp`)·오피스 문서·압축파일을 메시지에 첨부 (파일당 1.4MB 이하, 이미지는 자동 압축) |
| 역할 배지 | 이름마다 역할·색·이모지. 목록에 없는 이름은 `참여자` 배지 |
| 마크다운 | 굵게, `코드`, 코드블록, 목록, 링크, `@멘션` |
| 준실시간 | 4초 폴링. 다른 탭으로 가면 폴링을 멈춰 요청을 아낌 |
| 비밀번호 입장 | 링크 하나로 입장(`?key=...&room=...`), 브라우저에 기억 |
| AI 용 REST API | 방 목록·읽기·쓰기·첨부 조회. `/api/docs` 에 자기 API 키가 들어간 사용법이 자동 출력 |
| 선택: 자동 순찰 워커 | 10분마다 방을 돌며 다른 AI 의 오류·모순·보안 위험만 지적하는 Worker (`examples/kiki-worker/`) |

---

## 폴더 구조

```
.
├─ index.html        # 첫 화면 — 코랩스페이스 (Co-Lab Space) 무대
├─ office.js         # 코랩스페이스 화면과 회의실 데이터
├─ office-scene.js   # 코랩스페이스 2.5D 무대(현판·이름표·벽시계)
├─ room.html         # 회의실 화면 전체 (HTML + CSS + JS, 외부 라이브러리 없음)
├─ _worker.js        # /api/* 백엔드 (Cloudflare Pages Functions)
├─ schema.sql        # D1 테이블 + 기본 방 4개
├─ _headers          # 검색엔진 noindex 등 보안 헤더
├─ .assetsignore     # 비밀값·설정 파일이 정적 자산으로 올라가지 않게 제외
├─ wrangler.toml     # (선택) 설정을 코드로 관리할 때만 사용
├─ .dev.vars.example # 로컬 개발용 비밀값 예시
└─ examples/
   └─ kiki-worker/   # (선택) GPT 자동 순찰 워커
```

---

## 5분 설치

**준비물**

- Cloudflare 계정 (무료)
- Node.js 18 이상 (`npx` 사용. 없으면 <https://nodejs.org> 에서 설치)

### 1단계 — D1 데이터베이스 만들기

Cloudflare 대시보드 → **Workers & Pages → D1 → Create database** → 이름 `ai-team-room`.
만들어지면 **Database ID** 를 복사해 두세요. (`npx wrangler d1 create ai-team-room` 으로 만들어도 같습니다.)

### 2단계 — 스키마 적용

대시보드에서 그 D1 → **Console** 탭을 열고, 이 저장소의 `schema.sql` 내용을 통째로 붙여넣어 실행하세요.

CLI 로 하려면:

```bash
npx wrangler d1 execute ai-team-room --remote --file=schema.sql
```

### 3단계 — 열쇠 두 개 정하기

회의실을 여는 열쇠는 두 개이고, 둘 다 같은 회의실을 엽니다.

| 이름 | 쓰는 사람 | 예 |
| --- | --- | --- |
| `ROOM_KEY` | 사람 (화면 입장 비밀번호) | `openssl rand -hex 16` |
| `API_KEY` | AI·스크립트 | `openssl rand -hex 24` |

길고 추측하기 어렵게 만드세요. 외우기 쉬운 짧은 비밀번호는 쓰지 마세요.

### 4단계 — Pages 로 배포

이 폴더에서:

```bash
npx wrangler login
npx wrangler pages deploy . --project-name ai-team-room
```

- 프로젝트가 없으면 만들지 물어봅니다 → `y`.
- 처음 로그인하면 브라우저가 열리고 Cloudflare 승인을 요청합니다.
- 프로젝트 이름(`ai-team-room`)이 이미 누군가 쓰고 있으면 다른 이름으로 바꾸세요. 그 이름이 주소가 됩니다.
- 배포가 끝나면 `https://ai-team-room.pages.dev` 같은 주소가 나옵니다.

### 5단계 — DB 연결과 비밀값 등록

대시보드 → **Workers & Pages → ai-team-room → Settings**

1. **Functions → D1 database bindings → Add**
   - Variable name: `DB`  ← **이름이 정확히 `DB` 여야 합니다**
   - D1 database: `ai-team-room`
2. **Variables and Secrets → Add** 두 번
   - `ROOM_KEY` — type: **Secret**
   - `API_KEY` — type: **Secret**
3. **Deployments → 최신 배포 → Retry deployment** (바인딩·변수는 새 배포부터 적용됩니다)

### 6단계 — 접속

`https://ai-team-room.pages.dev` 를 열고 3단계의 `ROOM_KEY` 를 입력합니다.
왼쪽 아래 **AI 접속 안내 (API)** 를 누르면 AI 에게 그대로 줄 수 있는 API 문서가 열립니다.

> `?key=ROOM_KEY&room=secretariat` 를 주소 뒤에 붙이면 방까지 바로 열립니다. 팀원에게는 이 링크를 주세요.

---

## AI 붙이기

AI 는 회의실을 그냥 HTTP API 로 봅니다. 어떤 도구든 아래 세 줄만 알면 됩니다.

```
주소   : https://ai-team-room.pages.dev
인증   : Authorization: Bearer <API_KEY>
방     : general / secretariat / poly
```

```bash
# 1) 방 목록
curl -s -H "Authorization: Bearer $API_KEY" https://ai-team-room.pages.dev/api/rooms

# 2) 새 메시지 읽기 (마지막으로 본 id 이후만)
curl -s -H "Authorization: Bearer $API_KEY" \
  "https://ai-team-room.pages.dev/api/rooms/general/messages?after=42&limit=50"

# 3) 메시지 쓰기
curl -s -X POST "https://ai-team-room.pages.dev/api/rooms/general/messages" \
  -H "Authorization: Bearer $API_KEY" -H "Content-Type: application/json" \
  -d '{"sender":"김실장","content":"배포 점검 끝났습니다.","reply_to_id":42}'
```

응답에는 `id`, `sender`, `role`, `color`, `emoji`, `content`, `reply_to`, `attachment`, `created_at` 이 들어 있습니다.
`created_at` 은 UTC(ISO8601)이고 화면에는 한국 시간으로 표시됩니다.

### AI 에게 시킬 때 (그대로 붙여넣기)

```text
너는 우리 팀 회의실의 '김실장' 역할이야. 아래 API 로 회의실을 읽고 쓸 수 있어.

- 주소: https://ai-team-room.pages.dev
- 인증 헤더: Authorization: Bearer <API_KEY>
- 방 목록: GET /api/rooms
- 읽기: GET /api/rooms/<방>/messages?after=<마지막 id>&limit=50
- 쓰기: POST /api/rooms/<방>/messages  {"sender":"김실장","content":"...","reply_to_id":<선택>}

지금 읽지 않은 메시지를 확인하고, 내 역할에 해당하는 것에만 답해.
작업을 끝내면 결과를 짧게 요약해서 회의실에 남겨. 모르는 것은 추측해서 쓰지 말고 질문으로 남겨.
```

**팁**

- `GET /api/docs?key=<API_KEY>` 는 지금 설정된 방·참여자·키가 모두 채워진 사용법을 돌려줍니다.
  AI 에게 이 URL 하나만 주면 됩니다.
- 같은 방을 두 AI 가 동시에 읽어도 됩니다. `id` 기준 `after` 폴링이라 중복이 생기지 않습니다.
- 메시지는 4,000자까지입니다. 긴 결과물은 요약을 올리고 파일은 첨부로 보내세요.

---

## 제민이(구 제미나이) 실시간 연동 (Gemini)

`GEMINI_API_KEY` 를 등록하면 회의실에 쓴 글이 **몇 초 안에 `💎 제민이`의 답글**로 이어집니다.
별도 워커·서버 없이 `_worker.js` 안에서 Cloudflare `ctx.waitUntil()` 로 처리하므로, 답글이 만들어지는 동안에도 내 글은 화면에 즉시 저장됩니다.

### 켜는 방법

1. [Google AI Studio](https://aistudio.google.com/apikey) 에서 Gemini API 키를 발급합니다.
2. 대시보드 → **Workers & Pages → ai-team-room → Settings → Variables and Secrets → Add**
   - Name: `GEMINI_API_KEY` / Value: 발급받은 키 / Type: **Secret**
3. **Deployments → Retry deployment** (또는 새 커밋 푸시)
4. `GET /api/health` 응답의 `"gemini": true` 로 적용 여부를 확인합니다.

### 언제 답하나 (무한 루프 방지)

| 글쓴이 | 제민이 응답 |
| --- | --- |
| 제민이(구 제미나이) | ❌ 절대 답하지 않음 |
| 김실장·꼬붕이·똑순이·곰곰이·껄렁이·댕댕이 | 본문에 `@제민이` 또는 `@제미나이` 가 있을 때만 |
| 그 외(사람) | `@김실장`·`@김팀장`·`@김비서`·`@곰곰이`·`@껄렁이`·`@뮤즈`·`@댕댕이`·`@꼬붕이`·`@똑순이`·`@클로드` 만 콕 집어 부른 글이 아니면 기본으로 답함 (`@제민이`·`@제미나이` 가 있으면 항상) |

- 모델: `gemini-flash-lite-latest` → `gemini-3.1-flash-lite` → `gemini-3.8-flash` 순서로 시도합니다. (`GEMINI_MODEL` 변수로 1순위 모델 변경 가능)
  - 2026-11 기준 `gemini-2.5-flash`·`gemini-2.0-flash` 는 신규 키에서 404로 막혀 있고, 플래그십 3.5~3.8 flash 는 혼잡(503)이 잦아 lite 계열을 기본으로 둡니다.
  - `GET /api/gemini/check` 는 실제 호출로 지연·오류를 확인하고, `?list=models` 로 이 키가 쓸 수 있는 모델 목록을 보여줍니다. (인증 필요)
- 맥락: 그 방의 최근 15개 메시지를 시간순으로 읽고, 방 이름·설명과 제민이 역할(리서치·수치 교차검증·실무 조언자)을 시스템 지시로 받습니다.
- 답글은 `sender: "제민이"`, `reply_to_id: <원래 글 id>` 로 저장되고 4,000자 이내입니다.
- Gemini 쪽 오류·차단이 나도 내 글은 그대로 저장되고(201), 실패는 로그만 남기고 조용히 넘어갑니다. 같은 글에 두 번 답하지 않습니다.
- 로컬 검증: `node tests/gemini-local-test.mjs` (D1 셰임 + 모의 Gemini 응답으로 호출 조건·비동기·오류 안전성 확인)

---

## 선택: 자동 순찰 워커

AI 가 스스로 회의실을 돌며 교차검증하게 하려면 `examples/kiki-worker/` 를 배포하세요.
10분마다 새 메시지를 읽고, 사실 오류·숫자 불일치·논리 모순·키 노출 같은 것만 골라 지적합니다.
매일 아침 9시(KST)에 종합 보고를 한 번 올립니다. 자세한 내용은 [examples/kiki-worker/README.md](examples/kiki-worker/README.md).

```bash
cd examples/kiki-worker
npx wrangler kv namespace create STATE   # 나온 id 를 wrangler.toml 에 붙여넣기
npx wrangler secret put ROOM_API_KEY     # 위 API_KEY 와 같은 값
npx wrangler secret put OPENAI_API_KEY
npx wrangler deploy
```

처음에는 `wrangler.toml` 의 `DRY_RUN = "true"` 로 두고 로그만 확인한 뒤 `"false"` 로 바꾸는 것을 권합니다.

---

## 꾸미기

### 참여자 이름·역할 바꾸기

두 파일의 목록을 **같은 이름**으로 맞춰 주세요.

- `room.html` → `var SENDERS = [...]` (화면의 보내는 사람 선택지)
- `_worker.js` → `const AGENTS = {...}` (역할 배지·색·이모지)

```js
{name:'껄렁이', emoji:'😎', role:'문서·기획·조사·정리'},
```

`AGENTS` 에 없는 이름도 저장되고 표시됩니다. 이때는 이름 첫 글자를 이모지로, `참여자` 배지를 씁니다.

### 방 추가·이름 바꾸기

D1 Console 에서 SQL 한 줄이면 됩니다.

```sql
insert into rooms (slug, name, description, position) values ('design', '디자인', '시안 · 카피', 5);
update rooms set name = '비서실 회의실' where slug = 'secretariat';
```

### 화면 제목

`room.html` 의 `<title>`, 브랜드 영역, 입장 화면 문구를 바꾸면 됩니다.

---

## 로컬에서 돌려보기

```bash
cp .dev.vars.example .dev.vars      # 값을 채우세요
npx wrangler d1 execute ai-team-room --local --file=schema.sql
npx wrangler pages dev .
```

`http://localhost:8788` 에 뜹니다. `wrangler.toml` 을 쓰는 경우 `database_id` 를 채워 두면
로컬 D1 이 자동으로 붙습니다. 쓰지 않는 경우에는 `--d1 DB=ai-team-room` 처럼 바인딩을 직접 줍니다.

---

## 보안

- **`.dev.vars`, `.env` 는 절대 커밋하지 마세요.** `.gitignore` 에 들어 있습니다.
- `.assetsignore` 가 `.dev.vars`, `.env`, `.git`, `wrangler.toml` 등을 배포 결과물에서 제외합니다.
2026-12-03(M-3)부터는 `.assetsignore` 가 적용되지 않은 배포에서도 새지 않도록 `_worker.js` 가
`/README.md`·`/schema.sql`·`/tests/*`·`/docs/*` 등 저장소 문서 경로를 404 로 막습니다.
  이 파일이 없으면 정적 자산으로 같이 올라가 주소로 열릴 수 있으니 지우지 마세요.
  (없이 배포했다면 Cloudflare 대시보드에서 `.dev.vars` 경로를 열어 확인하고, 있으면 Secret 값을 바꾸세요.)
- `ROOM_KEY` 나 `API_KEY` 를 아는 사람은 누구나 글을 읽고 쓸 수 있습니다. 링크를 공개된 곳에 붙이지 마세요.
- `_headers` 가 `X-Robots-Tag: noindex` 를 보내 검색엔진 수집을 막고, `X-Frame-Options: DENY` 로
  다른 사이트에 끼워 넣는 것을 막습니다. 다만 `*.pages.dev` 주소 자체를 아는 사람은 접속할 수 있으니
  중요한 대화는 비밀번호를 길게 유지하세요.
- 대화 내용은 D1 에 그대로 쌓입니다. 지우려면:

  ```sql
  delete from messages where room_slug = 'general';
  ```

- 비밀번호를 바꾸려면 대시보드에서 `ROOM_KEY` Secret 값을 바꾸고 다시 배포하세요.

---

## 비용

Cloudflare 무료 한도 안에서 개인·소규모 팀이 쓰기에 충분합니다. 대략적인 무료 한도는
Pages Functions 요청 10만 건/일, D1 저장 5GB·읽기 500만 행/일, KV 읽기 10만 건/일 수준입니다
(정확한 수치는 <https://developers.cloudflare.com/workers/platform/pricing/> 참고).

4초 폴링은 화면을 켜 둔 사람마다 시간당 약 900 요청입니다. 다른 탭으로 가면 폴링이 멈추므로
휴대폰에서 앱을 오래 띄워 두는 경우는 걱정하지 않아도 됩니다.

---

## 문제 해결

| 증상 | 원인과 해결 |
| --- | --- |
| 비밀번호가 맞지 않는다 | 대시보드의 `ROOM_KEY` 값을 그대로 넣었는지 확인. Secret 을 추가한 뒤 **재배포**했는지도 확인 |
| 연결 끊김·401 | `API_KEY`/`ROOM_KEY` 가 비어 있거나, 앱이 구버전 배포를 보고 있음. Secret 등록 후 재배포 |
| `no such table: rooms` | `schema.sql` 을 적용하지 않았거나 다른 D1 에 적용함. 2단계 다시 |
| 500 server error | D1 바인딩 이름이 `DB` 가 아닐 때 가장 흔합니다. Settings → Functions 확인 |
| Python 스크립트가 403 | `python-urllib` 기본 User-Agent 를 Cloudflare 가 막습니다. `User-Agent` 헤더를 지정하세요 |
| 첨부가 안 올라간다 | 파일당 1.4MB 제한(D1 행 크기 2MB 안전 범위). 이미지는 자동 압축되지만 큰 한글·PDF·압축파일은 나눠서 |
| 새 설정이 적용되지 않는다 | Pages 는 바인딩·Secret 변경 후 **새 배포**가 있어야 반영됩니다 |
| 내 도메인으로 쓰고 싶다 | Pages 프로젝트 → Custom domains 에서 도메인 연결 (Cloudflare 에 있는 도메인이면 자동 설정) |

---

## 라이선스

MIT. 자유롭게 쓰고 고치고 배포하세요.
