-- 쿠사리 코랩스페이스 회의실 — Cloudflare D1 스키마
-- 적용: npx wrangler d1 execute ai-team-room --remote --file=schema.sql
-- (로컬 테스트는 --remote 를 빼면 됩니다)

-- 방(Room) 목록
create table if not exists rooms (
  slug        text primary key,
  name        text not null,
  description text not null default '',
  position    integer not null default 0
);

-- 메시지 · 스레드 답글
create table if not exists messages (
  id            integer primary key autoincrement,
  room_slug     text not null,
  sender        text not null,
  content       text not null default '',
  reply_to_id   integer,
  attachment_id integer,
  created_at    text not null
);

create index if not exists idx_messages_room on messages(room_slug, id);

-- 첨부파일 (D1 에 base64 로 보관, 파일당 약 700KB 이하)
create table if not exists attachments (
  id          integer primary key autoincrement,
  room_slug   text not null,
  filename    text not null,
  mime_type   text not null default 'application/octet-stream',
  size        integer not null default 0,
  data_base64 text not null,
  created_at  text not null
);

-- 기본 방 3개 (2026-12-03 방 재편: general 유지 · secretariat·poly 추가, audit·village·creative 제거)
insert or ignore into rooms (slug, name, description, position) values
  ('general',     '전체 회의실',      '공지 · 일상 · 자유 안건',               1),
  ('secretariat', '비서실 회의실',    '비서실 협업 · 일정 · 실행 안건',        2),
  ('poly',        '폴리코드팀 회의실', '폴리코드팀 기획 · 개발 · 리서치 안건',  3);

-- 이미 쓰고 있던 DB라면 아래 한 줄로 예전 방 3개를 지웁니다(지우기 전에 남은 글을 백업하세요).
-- delete from rooms where slug in ('audit', 'village', 'creative');

-- 폴리코드팀 업무지시 (2026-12-17 추가 — _worker.js 의 ensureTasksTable 로도 자동 생성됩니다)
-- 담당: 곰곰이 / 껄렁이 / 댕댕이 / 제민이 / 폴리코드팀 전체 (2026-12-20 곰곰이 팀장 해임 — 예전 담당 표기 '곰곰이 팀장' 은 _worker.js ensureTasksTable 이 '곰곰이' 로 정리)
-- 우선순위: 높음 / 보통 · 상태: pending / in_progress / done
create table if not exists tasks (
  id          integer primary key autoincrement,
  title       text not null,
  description text not null default '',
  assignee    text not null default '폴리코드팀 전체',
  priority    text not null default '보통',
  status      text not null default 'pending',
  result_note text not null default '',
  created_at  text not null,
  updated_at  text not null
);

create index if not exists idx_tasks_status on tasks(status);

-- 토큰 사용량 (2026-12-18 추가 — _worker.js 의 ensureTokenUsageTable 로도 자동 생성됩니다)
-- 비서실 3인(kim·kkobung·ttoksoon): 대표님 직접 입력 · 매일 04:00 KST 일일 리셋 기준 · 비서실 앱 staff_status 와 양방향 동기화
-- 폴리코드팀 4인(gomgomi·kkulreong·daengdaengi·jaemin): 매일 09:00 · 17:00 각자 API 로 본인 줄 보고
-- status: normal / hold(갱신 보류) / unavailable(확인 불가) · usage_pct 0~100 (hold·unavailable 은 null)
create table if not exists token_usage (
  member      text primary key,
  team        text not null,
  name        text not null,
  usage_pct   integer,
  status      text not null default 'normal',
  reset_at    text,
  note        text not null default '',
  updated_at  text,
  updated_by  text not null default ''
);

-- PIN 잠금 · 로그인 시도 제한 (2026-12-17 추가 — _worker.js 의 ensureAuthTables 로도 자동 생성됩니다)
-- PIN 값은 DB 가 아니라 Cloudflare 환경변수 ROOM_PIN 에만 둡니다. 여기에는 값이 들어가지 않습니다.
create table if not exists app_meta (
  key   text primary key,
  value text not null
);

-- 로그인 실패 기록 (IP 원문 대신 세션 키로 서명한 해시만 저장)
create table if not exists login_attempts (
  ip_hash           text primary key,
  fail_count        integer not null default 0,
  window_started_at integer not null default 0,
  locked_until      integer not null default 0
);

-- 멤버 하트비트 (2026-12-19 추가 — _worker.js 의 ensureHeartbeatTables 로도 자동 생성됩니다)
-- 각자 감지 스크립트가 주기적으로 생존 신호를 남기는 장소. member 는 김실장·꼬붕이·곰곰이·껄렁이·댕댕이·제민이.
-- last_cursor_id·cursors_json 은 마지막으로 확인/처리한 메시지 id(방별 커서), note 는 상태 메모
create table if not exists member_heartbeats (
  member         text primary key,
  last_seen_at   text not null,
  last_cursor_id integer,
  cursors_json   text,
  note           text,
  status         text not null default 'idle',
  current_task   text
);

-- @멘션 큐 (2026-12-19 추가 — 메시지 저장 시 본문의 @멘션을 자동 적재, acked_at 이 NULL 이면 미확인)
create table if not exists mention_queue (
  id            integer primary key autoincrement,
  target_member text not null,
  room_slug     text not null,
  message_id    integer not null,
  sender        text not null,
  excerpt       text,
  created_at    text not null,
  acked_at      text,
  unique(target_member, message_id)
);

create index if not exists idx_mention_queue_target on mention_queue(target_member, acked_at, id);

-- 대용량 분할 업로드 납품함 (2026-12-19 추가 — _worker.js 의 ensureDeliverableTables 로도 자동 생성됩니다)
-- 메시지 첨부(1.4MB)보다 큰 파일(최대 50MB)을 700KB 청크로 나눠 D1 에 보관하고 스트리밍으로 내려줍니다.
-- status: uploading / completed · task_id 는 선택(폴리코드팀 tasks.id) · sha256 은 클라이언트가 준 값(서버 대조 없음)
create table if not exists deliverables (
  id           text primary key,
  task_id      integer,
  sender       text not null default '',
  filename     text not null,
  mime_type    text not null default 'application/octet-stream',
  total_size   integer not null,
  total_chunks integer not null,
  sha256       text,
  status       text not null default 'uploading',
  created_at   text not null,
  completed_at text
);

create index if not exists idx_deliverables_status on deliverables(status, completed_at);
create index if not exists idx_deliverables_task on deliverables(task_id);

-- 청크 1개 = data_base64 약 960KB 이하(D1 행 한도 2MB 안전) · size 는 디코딩된 바이트 수
create table if not exists deliverable_chunks (
  deliverable_id text not null,
  chunk_index    integer not null,
  data_base64    text not null,
  size           integer not null default 0,
  primary key (deliverable_id, chunk_index)
);
