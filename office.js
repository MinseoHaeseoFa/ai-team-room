/**
 * 코랩스페이스 (Co-Lab Space) — 화면과 회의실 데이터
 *   이름: '함께 일하다(Collaborate)' + '실험실(Lab)'
 *
 * - 무대 그림은 office-scene.js 가 그립니다.
 *   (가운데 김실장 비서실장 총괄석 · 왼쪽 비서실 · 오른쪽 폴리코드팀 2×2 · 앞쪽 휴게공간)
 * - 팀 이름 '폴리코드팀 (PolyCode Team)'과 부서명 '비서실'은 그대로 둡니다.
 * - 이 파일은 회의실 API(/api/rooms, /api/rooms/general/messages)에서 읽어
 *   캐릭터 상태(작업 중/대기/휴가 중)와 두 현황판(비서실 · 폴리코드팀) 내용을 만들고,
 *   클릭하면 정보 패널을 엽니다.
 * - 읽기 전용입니다. 글을 쓰지 않습니다.
 */

import { createOffice } from './office-scene.js';

var KST = 'Asia/Seoul';
var POLL_MS = 20000;
var FETCH_LIMIT = 50; // 현황판이 읽는 #general 최근 글 수
var KEY_STORAGE = 'ai_team_room_key'; // 회의실(index.html)과 같은 저장소를 씁니다.
var NOTICE_ROOM = 'general';
var REPORTERS = ['김실장', '김팀장', '김비서'];          // 보고 칸에 세울 사람
var WORKER_SENDERS = ['꼬붕이', '똑순이'];     // 비서실 워커
var DIRECT_SENDERS = ['쿠사리', '김실장', '김팀장', '김비서', '곰곰이']; // 지시·공지 칸
var POLY_MEMBERS = ['gomgomi', 'kkulreong', 'daengdaengi', 'jaemin']; // 폴리코드팀 현황판에 세울 팀원 (클로드는 표기 제외)

/* 사람 정보 — 장면(office-scene.js)의 key 와 맞춰야 합니다. */
var PEOPLE = {
  kim: {
    name: '김실장', emoji: '🌸', color: '#ff6b9d',
    role: '비서실장 · 전체 총괄 (Chief of Staff)',
    seat: '중앙 총괄석 · 비서실과 폴리코드팀 사이',
    about: '대표님 지시를 접수해 비서실과 폴리코드팀 전체를 총괄·실행·배포·최종 검수합니다. 두 팀 사이 중앙석에서 양쪽을 살피고, 회의실에서는 🌸 김실장으로 활동합니다.',
    sends: ['김실장', '김팀장', '김비서'],
  },
  kkobung: {
    name: '꼬붕이', emoji: '🐣', color: '#f6b45c',
    role: '비서실 · 조사·실행 워커',
    seat: '비서실 · 실행 데스크 (노란 후드)',
    handle: '@iseohaeseopa2',
    about: '자료 조사와 실행을 도맡는 비서실 워커입니다. 김실장의 지시를 받아 빠르게 확인하고 처리합니다.',
    sends: ['꼬붕이'],
  },
  ttoksuni: {
    name: '똑순이', emoji: '🐱', color: '#c3b3e8',
    role: '비서실 워커 (휴가 중)',
    seat: '비서실 · 연보라 가디건 자리',
    fixedStatus: { code: 'vacation', label: '휴가 중' },
    about: '비서실에서 함께 일하는 워커입니다. 지금은 휴가 중이라 회의실 활동이 잠시 멈춰 있습니다.',
    sends: ['똑순이'],
  },
  gomgomi: {
    name: '곰곰이', emoji: '🐻', color: '#f472b6',
    role: '폴리코드팀 팀장 · 기획 총괄·업무 배분·검토·단일안 상정',
    seat: '폴리코드팀 · 팀장 데스크 (보라 스웨터)',
    about: '폴리코드팀 팀장입니다. 기획 총괄·업무 배분·검토·단일안 상정을 맡습니다.',
    sends: ['곰곰이'],
  },
  kkulreong: {
    name: '껄렁이', emoji: '😎', color: '#34d399',
    role: '문서·기획·조사·정리',
    seat: '폴리코드팀 · 문서·기획 (현황판 표시)',
    about: '문서·기획·조사·정리를 맡는 팀원입니다. 신중하게 따져 보고 안을 세웁니다.',
    sends: ['껄렁이', '뮤즈'],
  },
  daengdaengi: {
    name: '댕댕이', emoji: '🐶', color: '#60a5fa',
    role: '영상·이미지 제작 · 자료 조사·문서 정리',
    seat: '폴리코드팀 · 영상·이미지 (현황판 표시)',
    about: '영상·이미지 제작과 자료 조사·문서 정리를 맡는 팀원입니다.',
    sends: ['댕댕이'],
  },
  jaemin: {
    name: '제민이', emoji: '💎', color: '#6fc3ff',
    role: '리서치·수치 교차검증',
    seat: '폴리코드팀 · 리서치 데스크 (하늘색 셔츠)',
    about: '리서치와 수치 교차검증을 맡는 팀원입니다. 회의실에서는 제민이로 활동합니다. 예전 이름 제미나이입니다.',
    sends: ['제민이', '제미나이'],
  },
  // 클로드는 지금 표기하지 않습니다(2026-11-29 대표님 지시 #422).
  // 무대·이름표·현판·현황판 어디에도 올리지 않습니다.
};

/* 비서실 현황판에 세울 워커 목록 */
var SEC_WORKERS = [
  { key: 'kim', name: '김실장', role: '비서실장 · 전체 총괄' },
  { key: 'kkobung', name: '꼬붕이', role: '조사·실행 워커' },
  { key: 'ttoksuni', name: '똑순이', role: '비서실 워커 (휴가 중)' },
];

/* ---------- 작은 도우미 ---------- */
function $(id) { return document.getElementById(id); }
function esc(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}
function kstTime(iso) {
  try {
    return new Date(iso).toLocaleTimeString('ko-KR', { timeZone: KST, hour: '2-digit', minute: '2-digit', hour12: false });
  } catch (e) { return ''; }
}
function kstStamp(d) {
  try {
    var p = new Intl.DateTimeFormat('ko-KR', {
      timeZone: KST, month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false,
    }).formatToParts(d);
    var o = {};
    p.forEach(function (x) { o[x.type] = x.value; });
    return o.month + '/' + o.day + ' ' + o.hour + ':' + o.minute;
  } catch (e) { return ''; }
}
function kstClock(d) {
  try {
    return new Intl.DateTimeFormat('ko-KR', { timeZone: KST, hour: '2-digit', minute: '2-digit', hour12: false }).format(d);
  } catch (e) { return ''; }
}
function stripMd(s) {
  return String(s || '')
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/[*_`>#]/g, '')
    .replace(/\|/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}
function relTime(iso) {
  var t = new Date(iso).getTime();
  if (!isFinite(t)) return '';
  var m = Math.max(0, Math.round((Date.now() - t) / 60000));
  if (m < 1) return '방금';
  if (m < 60) return m + '분 전';
  var h = Math.round(m / 60);
  if (h < 24) return h + '시간 전';
  return Math.round(h / 24) + '일 전';
}

/* ---------- 상태 ---------- */
var state = {
  key: '',
  connected: false,
  rooms: [],
  messages: [],
  lastBy: {},
  statuses: {},
  board: null,
  secBoard: null,
  updatedAt: null,
  error: '',
  selection: null,
  timer: null,
};

var api = null;

/* ---------- 연결 ---------- */
function storedKey() {
  try { return localStorage.getItem(KEY_STORAGE) || ''; } catch (e) { return ''; }
}
function saveKey(k) {
  try { if (k) localStorage.setItem(KEY_STORAGE, k); } catch (e) { /* 저장 실패는 무시 */ }
}
function urlKey() {
  try {
    var p = new URLSearchParams(window.location.search);
    return (p.get('key') || '').trim();
  } catch (e) { return ''; }
}

function getJson(path, key) {
  var headers = {};
  if (key) headers['X-Room-Key'] = key;
  return fetch(path, { headers: headers, cache: 'no-store' }).then(function (res) {
    return res.json().catch(function () { return {}; }).then(function (data) {
      if (!res.ok || !data || !data.ok) {
        var err = new Error((data && data.message) || ('HTTP ' + res.status));
        err.status = res.status;
        throw err;
      }
      return data;
    });
  });
}

function loadData() {
  /* PIN 로그인 세션(HttpOnly 쿠키)이 있으면 비밀번호(API 키) 없이도 회의실 API 가 열립니다(2026-12-17). */
  return getJson('/api/rooms', state.key)
    .then(function (roomsData) {
      var raw = roomsData.rooms || [];
      state.rooms = raw.map(function (r) {
        return { slug: r.slug, name: r.name, description: r.description, count: r.message_count || 0, lastId: r.last_id || 0 };
      });
      return getJson('/api/rooms/' + encodeURIComponent(NOTICE_ROOM) + '/messages?limit=' + FETCH_LIMIT, state.key);
    })
    .then(function (msgData) {
      state.messages = (msgData && msgData.messages) || [];
      state.connected = true;
      state.error = '';
      state.updatedAt = new Date();
      rebuildModel();
      setOnline();
    })
    .catch(function (err) {
      var status = err && err.status;
      if (status === 401) {
        /* PIN 세션이 끝났으면 서버가 로그인 화면을 돌려줍니다. 키로 붙는 경우는 안내만 합니다. */
        if (!state.key) { location.reload(); return; }
        setOffline('비밀번호가 맞지 않습니다. 다시 연결해 주세요.');
      } else if (status === 403) {
        setOffline('비밀번호가 맞지 않습니다. 다시 연결해 주세요.');
      } else {
        setOffline('회의실에 연결하지 못했습니다.');
      }
    });
}

function setOnline() {
  var chip = $('connChip');
  chip.className = 'chip live';
  $('connText').textContent = '실시간 연결';
  chip.title = '회의실 연결됨 · ' + kstClock(state.updatedAt || new Date()) + ' 기준';
  $('connBtn').hidden = true;
}
function setOffline(msg) {
  state.connected = false;
  state.error = msg || '';
  state.rooms = [];
  state.messages = [];
  state.lastBy = {};
  state.board = null;
  state.secBoard = null;
  var chip = $('connChip');
  chip.className = 'chip offline';
  $('connText').textContent = '오프라인';
  chip.title = msg || '회의실 연결이 필요합니다.';
  $('connBtn').hidden = false;
  rebuildModel();
}

/* ---------- 상태 계산 ---------- */
function statusOfLast(last) {
  if (!last) return { code: 'idle', label: '대기' };
  var mins = (Date.now() - new Date(last.created_at).getTime()) / 60000;
  if (!isFinite(mins)) return { code: 'idle', label: '대기' };
  if (mins < 25) return { code: 'active', label: '작업 중' };
  if (mins < 180) return { code: 'recent', label: '최근 활동' };
  return { code: 'idle', label: '최근 3시간 내 글 없음' };
}

function lastMessageFor(key) {
  var p = PEOPLE[key];
  if (!p) return null;
  var last = null;
  (p.sends || []).forEach(function (name) {
    var m = state.lastBy[name];
    if (m && (!last || (m.id || 0) > (last.id || 0))) last = m;
  });
  return last;
}

function rebuildModel() {
  // 발신자별 최근 발언
  var lastBy = {};
  state.messages.forEach(function (m) {
    var prev = lastBy[m.sender];
    if (!prev || (m.id || 0) > (prev.id || 0)) lastBy[m.sender] = m;
  });
  state.lastBy = lastBy;

  var statuses = {};
  Object.keys(PEOPLE).forEach(function (key) {
    var p = PEOPLE[key];
    if (p.fixedStatus) {
      statuses[key] = { code: p.fixedStatus.code, label: p.fixedStatus.label };
      return;
    }
    statuses[key] = statusOfLast(lastMessageFor(key));
  });
  state.statuses = statuses;

  // 폴리코드팀 현황판: 방별 건수 + 최근 #general 공지(김실장 우선, 없으면 최신 글)
  var notice = null;
  for (var i = state.messages.length - 1; i >= 0; i--) {
    var m = state.messages[i];
    if (m.sender === '김실장' || m.sender === '김팀장' || m.sender === '김비서') { notice = m; break; }
  }
  if (!notice && state.messages.length) notice = state.messages[state.messages.length - 1];

  state.board = state.connected ? {
    connected: true,
    updated: kstStamp(state.updatedAt || new Date()) + ' KST',
    rooms: state.rooms.map(function (r) { return { name: r.name, count: r.count }; }),
    members: POLY_MEMBERS.map(function (key) {
      var p = PEOPLE[key] || {};
      var st = state.statuses[key] || { code: 'idle', label: '대기' };
      var last = lastMessageFor(key);
      return {
        name: p.name || key,
        emoji: p.emoji || '',
        role: p.role || '',
        code: st.code,
        label: st.label,
        last: last ? kstTime(last.created_at) : '',
      };
    }),
    notice: notice ? {
      who: notice.emoji ? notice.emoji + ' ' + notice.sender : notice.sender,
      time: kstTime(notice.created_at),
      text: stripMd(notice.content).slice(0, 320),
    } : null,
  } : { connected: false };

  // 비서실 현황판: 워커 상태 + 최근 지시/보고
  var directs = [];
  for (var d = state.messages.length - 1; d >= 0 && directs.length < 2; d--) {
    var dm = state.messages[d];
    if (DIRECT_SENDERS.indexOf(dm.sender) !== -1) {
      directs.push({
        who: dm.sender,
        time: kstTime(dm.created_at),
        text: stripMd(dm.content).slice(0, 120),
      });
    }
  }
  var reportMsg = null;
  for (var r = state.messages.length - 1; r >= 0; r--) {
    var rs = state.messages[r].sender;
    if (REPORTERS.indexOf(rs) !== -1 || WORKER_SENDERS.indexOf(rs) !== -1) { reportMsg = state.messages[r]; break; }
  }

  state.secBoard = state.connected ? {
    connected: true,
    updated: kstStamp(state.updatedAt || new Date()) + ' KST',
    workers: SEC_WORKERS.map(function (w) {
      var st = state.statuses[w.key] || { code: 'idle', label: '대기' };
      var last = lastMessageFor(w.key);
      return {
        name: w.name,
        role: w.role,
        code: st.code,
        label: st.label,
        last: last ? kstTime(last.created_at) : '',
      };
    }),
    directs: directs,
    report: reportMsg ? {
      who: reportMsg.emoji ? reportMsg.emoji + ' ' + reportMsg.sender : reportMsg.sender,
      time: kstTime(reportMsg.created_at),
      text: stripMd(reportMsg.content).slice(0, 150),
    } : null,
  } : { connected: false };

  api.applyData({
    connected: state.connected,
    statuses: state.statuses,
    board: state.board,
    secBoard: state.secBoard,
    devBoard: state.board,
    rooms: state.board && state.board.rooms,
    clock: kstClock(new Date()),
  });

  if (state.selection) renderInspector(state.selection);
}

/* ---------- 정보 패널 ---------- */
function closeInspector() {
  state.selection = null;
  var ins = $('inspector');
  ins.classList.remove('show');
  ins.setAttribute('aria-hidden', 'true');
  api.hideBubble();
  api.setSelection(null, null);
}

function openInspector(kind, key) {
  state.selection = { kind: kind, key: key };
  var ins = $('inspector');
  ins.classList.add('show');
  ins.setAttribute('aria-hidden', 'false');
  api.setSelection(kind, key);
  renderInspector(state.selection);
}

function stateBadge(code, label) {
  return '<span class="state ' + esc(code) + '">' + esc(label) + '</span>';
}

function roomRows() {
  if (!state.rooms.length) return '';
  return '<div class="rows">' + state.rooms.map(function (r) {
    return '<div class="row">' +
      '<span class="hash">#</span>' +
      '<span class="nm">' + esc(r.name) + '</span>' +
      '<span class="cnt">' + r.count + '건</span>' +
      '<a class="go" href="/room?room=' + encodeURIComponent(r.slug) + '" target="_blank" rel="noopener">열기</a>' +
      '</div>';
  }).join('') + '</div>';
}

function connectBlock() {
  return '<div class="ins-sec">' +
    '<p style="margin-bottom:9px">' + esc(state.error || '회의실 비밀번호를 넣으면 실시간 현황이 표시됩니다.') + '</p>' +
    '<button class="btn" type="button" data-act="connect">🔑 회의실 연결하기</button>' +
    '</div>';
}

/* 워커 한 줄 */
function workerRow(w) {
  return '<div class="row">' +
    '<span class="nm">' + esc(w.name) + ' <span class="role">' + esc(w.role) + '</span></span>' +
    '<span class="cnt">' + esc(w.label || '대기') + '</span>' +
    '</div>';
}

function renderInspector(sel) {
  var ins = $('inspector');
  var html = '';
  var last = null;
  if (sel.kind === 'person') {
    var p = PEOPLE[sel.key];
    if (!p) return;
    var st = p.fixedStatus
      ? { code: p.fixedStatus.code, label: p.fixedStatus.label }
      : (state.connected ? (state.statuses[sel.key] || { code: 'idle', label: '대기' }) : { code: 'idle', label: '연결 전' });
    last = state.connected ? lastMessageFor(sel.key) : null;
    html += '<div class="ins-head">' +
      '<div class="ins-avatar" style="background:' + esc(p.color) + '22;border-color:' + esc(p.color) + '66">' + p.emoji + '</div>' +
      '<div class="ins-title"><h2>' + esc(p.name) + ' ' + stateBadge(st.code, st.label) + '</h2>' +
      '<p>' + esc(p.role) + (p.handle ? ' · <span class="mono">' + esc(p.handle) + '</span>' : '') + '</p></div>' +
      '<button class="ins-close" type="button" data-act="close" aria-label="닫기">×</button>' +
      '</div>';
    html += '<div class="ins-sec"><h3>하는 일</h3><p>' + esc(p.about) + '</p>' +
      '<div class="meta-line"><span>🪑 ' + esc(p.seat) + '</span></div></div>';

    if (p.fixedStatus) {
      html += '<div class="ins-sec"><h3>상태</h3><p>지금은 <b>' + esc(p.fixedStatus.label) + '</b>입니다. 복귀하면 #general 마지막 글 시각을 기준으로 상태가 다시 계산됩니다.</p></div>';
    } else if (!state.connected) {
      html += '<div class="ins-sec"><h3>상태</h3><p>연결 전이라 상태를 판정할 수 없음. 회의실 비밀번호를 넣으면 마지막 #general 글 시각을 근거로 상태가 계산됩니다.</p></div>';
    } else if (last) {
      html += '<div class="ins-sec"><h3>상태 근거</h3><p>' +
        '마지막 #general 글 <b>' + esc(kstTime(last.created_at)) + ' (' + esc(relTime(last.created_at)) + ')</b> 기준으로 <b>' + esc(st.label) + '</b>입니다.</p></div>';
    }
    if (last) {
      html += '<div class="ins-sec"><h3>회의실 최근 발언 · #general</h3>' +
        '<blockquote class="quote"><span class="who">' + esc(last.emoji ? last.emoji + ' ' + last.sender : last.sender) +
        ' · ' + esc(kstTime(last.created_at)) + ' (' + esc(relTime(last.created_at)) + ')</span>' +
        esc(stripMd(last.content).slice(0, 420)) + '</blockquote></div>';
    } else if (state.connected && !p.fixedStatus) {
      html += '<div class="ins-sec"><h3>회의실 최근 발언 · #general</h3><p>최근 ' + FETCH_LIMIT + '개 메시지에 이 사람의 발언이 없습니다.</p></div>';
    } else if (!state.connected) {
      html += connectBlock();
    }
    html += '<div class="ins-sec"><a class="btn" href="/room?room=general" target="_blank" rel="noopener">💬 회의실에서 대화하기</a></div>';
  } else if (sel.kind === 'board' && sel.key === 'secretariat') {
    var sec = state.secBoard || { connected: false };
    html += '<div class="ins-head">' +
      '<div class="ins-avatar">🗂️</div>' +
      '<div class="ins-title"><h2>비서실 현황판 ' + (state.connected ? '<span class="state planned">실시간</span>' : '') + '</h2>' +
      '<p>Pickle Desk · 워커 상태 · 최근 지시</p></div>' +
      '<button class="ins-close" type="button" data-act="close" aria-label="닫기">×</button></div>';
    if (state.connected) {
      html += '<div class="ins-sec"><h3>픽클 워커 현황</h3><div class="rows">' +
        (sec.workers || []).map(workerRow).join('') + '</div></div>';
      if (sec.directs && sec.directs.length) {
        html += '<div class="ins-sec"><h3>최근 지시 · #general</h3>' +
          sec.directs.map(function (d) {
            return '<blockquote class="quote"><span class="who">👤 ' + esc(d.who) + ' · ' + esc(d.time) + '</span>' +
              esc(d.text) + '</blockquote>';
          }).join('<div style="height:7px"></div>') + '</div>';
      }
      if (sec.report) {
        html += '<div class="ins-sec"><h3>최근 보고</h3><blockquote class="quote">' +
          '<span class="who">' + esc(sec.report.who) + ' · ' + esc(sec.report.time) + '</span>' +
          esc(sec.report.text) + '</blockquote></div>';
      }
      html += '<div class="ins-sec"><a class="btn" href="/room?room=general" target="_blank" rel="noopener">💬 회의실 열기</a></div>';
    } else {
      html += connectBlock() + '<div class="ins-sec"><a class="btn ghost" href="/room" target="_blank" rel="noopener">💬 회의실로 이동</a></div>';
    }
  } else if (sel.kind === 'board' && sel.key === 'poly') {
    html += '<div class="ins-head">' +
      '<div class="ins-avatar">🧑‍💻</div>' +
      '<div class="ins-title"><h2>폴리코드팀 현황판 ' + (state.connected ? '<span class="state planned">실시간</span>' : '') + '</h2>' +
      '<p>팀원 상태 · 방별 메시지 수 · 최근 #general 공지</p></div>' +
      '<button class="ins-close" type="button" data-act="close" aria-label="닫기">×</button></div>';
    if (state.connected) {
      var members = (state.board && state.board.members) || [];
      if (members.length) {
        html += '<div class="ins-sec"><h3>팀원 상태</h3><div class="rows">' + members.map(function (m) {
          // 상태 근거 시각을 함께 보여 줍니다(비서실 현황판과 같은 방식).
          return workerRow({ name: m.name, role: (m.role || '') + (m.last ? '  ·  마지막 ' + m.last : ''), label: m.label });
        }).join('') + '</div></div>';
      }
      html += '<div class="ins-sec"><h3>회의실 방</h3>' + roomRows() + '</div>';
      if (state.board && state.board.notice) {
        html += '<div class="ins-sec"><h3>최근 공지</h3><blockquote class="quote">' +
          '<span class="who">' + esc(state.board.notice.who) + ' · ' + esc(state.board.notice.time) + '</span>' +
          esc(state.board.notice.text) + '</blockquote></div>';
      }
      html += '<div class="ins-sec"><a class="btn" href="/room?room=general" target="_blank" rel="noopener">💬 회의실 열기</a></div>';
    } else {
      html += connectBlock() + '<div class="ins-sec"><a class="btn ghost" href="/room" target="_blank" rel="noopener">💬 회의실로 이동</a></div>';
    }
  } else if (sel.kind === 'lounge') {
    html += '<div class="ins-head">' +
      '<div class="ins-avatar">☕</div>' +
      '<div class="ins-title"><h2>휴게공간</h2><p>앞쪽 중앙 · 크림 소파 · 원형 찻상 · 찻주전자</p></div>' +
      '<button class="ins-close" type="button" data-act="close" aria-label="닫기">×</button></div>';
    html += '<div class="ins-sec"><h3>이렇게 씁니다</h3><p>크림 소파와 원형 찻상이 놓인 자리입니다. 잠깐 쉬거나 둘러앉을 이야기가 있을 때 쓰고, 여럿이 모여 정할 안건의 회의는 아래 버튼으로 회의실 #general에서 바로 엽니다.</p></div>';
    if (state.connected) {
      html += '<div class="ins-sec"><h3>회의실 방</h3>' + roomRows() + '</div>';
    }
    html += '<div class="ins-sec"><a class="btn" href="/room?room=general" target="_blank" rel="noopener">💬 #general 회의 열기</a></div>';
  }
  ins.innerHTML = html;
}

/* ---------- 클릭 처리 ---------- */
function bubbleTextFor(kind, key) {
  if (kind === 'person') {
    var p = PEOPLE[key] || {};
    if (p.fixedStatus) return p.fixedStatus.label + ' · 회의실 활동이 잠시 멈춰 있습니다.';
    var st = state.statuses[key] || { label: '대기' };
    if (!state.connected) return p.name + ' · ' + (p.role || '') + ' (회의실을 연결하면 활동 상태가 보입니다)';
    var last = lastMessageFor(key);
    if (last) return st.label + ' · ' + relTime(last.created_at) + '에 #general에 글을 남겼습니다.';
    return st.label + ' · 최근 #general 발언이 없습니다.';
  }
  if (kind === 'board') {
    if (key === 'secretariat') {
      if (!state.connected) return '회의실을 연결하면 워커 상태와 최근 지시가 이 현판에 뜹니다.';
      var sec = state.secBoard || {};
      var busy = 0;
      (sec.workers || []).forEach(function (w) { if (w.code === 'active') busy += 1; });
      return '픽클 워커 ' + (sec.workers || []).length + '명 · 작업 중 ' + busy + '명 · 최근 지시 ' +
        (sec.directs && sec.directs.length ? sec.directs[0].time : '없음');
    }
    if (!state.connected) return '회의실을 연결하면 방별 현황과 최근 공지가 이 현판에 뜹니다.';
    var total = state.rooms.reduce(function (a, r) { return a + r.count; }, 0);
    return state.rooms.length + '개 방 · 메시지 ' + total + '건 · ' + (state.board && state.board.notice ? '최근 공지 ' + state.board.notice.time : '공지 없음');
  }
  if (kind === 'lounge') return state.connected ? '휴게공간 · 크림 소파와 원형 찻상 · 회의실 #general로 바로 갈 수 있습니다.' : '휴게공간 · 크림 소파와 원형 찻상 · 회의실 비밀번호를 넣으면 방 목록이 열립니다.';
  return '';
}

function onPick(kind, key) {
  openInspector(kind, key);
  var t = bubbleTextFor(kind, key);
  if (t) api.say(key, t);
}

/* ---------- 시점 프리셋 ---------- */
function setPreset(name) {
  var btns = document.querySelectorAll('#presets button');
  Array.prototype.forEach.call(btns, function (b) {
    b.setAttribute('aria-pressed', b.getAttribute('data-view') === name ? 'true' : 'false');
  });
  if (state.selection) closeInspector();
  api.setView(name);
}

/* ---------- 비밀번호 입력 ---------- */
function openGate(msg) {
  var gate = $('gate');
  gate.hidden = false;
  $('gateErr').textContent = msg || '';
  setTimeout(function () { $('gateInput').focus(); }, 80);
}
function closeGate() { $('gate').hidden = true; }

function tryConnect(key) {
  var v = String(key || '').trim();
  if (!v) { $('gateErr').textContent = '비밀번호를 입력하세요.'; return; }
  $('gateErr').textContent = '확인 중…';
  getJson('/api/rooms', v).then(function () {
    state.key = v;
    saveKey(v);
    closeGate();
    $('gateInput').value = '';
    loadData();
  }).catch(function (err) {
    $('gateErr').textContent = (err && err.status === 401) ? '비밀번호가 맞지 않습니다.' : '연결할 수 없습니다. 잠시 후 다시 시도하세요.';
  });
}

/* ---------- 부팅 ---------- */
function boot() {
  var mount = $('stage');
  try {
    api = createOffice(mount, {
      onPick: onPick,
      bubbleLayer: $('bubbleLayer'),
    });
  } catch (err) {
    $('loader').innerHTML = '<div class="box"><b>무대를 열 수 없습니다</b>' +
      '<span>이 브라우저에서 장면을 그리지 못했어요. 회의실은 그대로 쓸 수 있습니다.</span><br><br>' +
      '<a href="/room" style="color:#a34d2a;font-weight:700">💬 회의실로 이동</a></div>';
    return;
  }

  // 프리셋
  Array.prototype.forEach.call(document.querySelectorAll('#presets button'), function (b) {
    b.addEventListener('click', function () { setPreset(b.getAttribute('data-view')); });
  });

  // 정보 패널 안의 버튼
  $('inspector').addEventListener('click', function (e) {
    var t = e.target;
    while (t && t !== this) {
      var act = t.getAttribute && t.getAttribute('data-act');
      if (act === 'close') { closeInspector(); return; }
      if (act === 'connect') { openGate(); return; }
      t = t.parentNode;
    }
  });
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') {
      if (!$('gate').hidden) closeGate();
      else if (state.selection) closeInspector();
    }
  });

  // 연결 칩
  $('connBtn').addEventListener('click', function () { openGate(state.error ? '비밀번호를 다시 입력해 주세요.' : ''); });
  $('gateBtn').addEventListener('click', function () { tryConnect($('gateInput').value); });
  $('gateCancel').addEventListener('click', closeGate);
  $('gateInput').addEventListener('keydown', function (e) { if (e.key === 'Enter') tryConnect($('gateInput').value); });
  $('gate').addEventListener('click', function (e) { if (e.target === $('gate')) closeGate(); });

  // 첫 연결: ?key= → 저장 → localStorage 순서
  var k = urlKey();
  if (k) { state.key = k; saveKey(k); }
  else state.key = storedKey();

  api.applyData({ connected: false, statuses: {} });
  loadData().then(function () {
    var loader = $('loader');
    loader.classList.add('hide');
    setTimeout(function () { loader.style.display = 'none'; }, 600);
    // 비밀번호 없이 들어온 경우는 장면을 그대로 보여 주고, 오른쪽 위 '연결'로 안내합니다.
  });

  // 주기 갱신 (탭이 보일 때만)
  if (state.timer) clearInterval(state.timer);
  state.timer = setInterval(function () {
    if (document.hidden) return;
    loadData();
  }, POLL_MS);
  document.addEventListener('visibilitychange', function () {
    if (!document.hidden) loadData();
  });
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
else boot();
