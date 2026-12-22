/* 코랩스페이스 — 📊 토큰 사용량 팝업 v2 (2026-12-18)
 *
 * - 하단 [📊 토큰 사용량] 버튼(data-usage-open)을 누르면 열립니다.
 * - 한 화면에 7명 전원이 한눈에 들어오는 원형 도넛 게이지 그리드 (v2)
 *   · 비서실(김실장·꼬붕이·똑순이): 3열 도넛 (모바일 390px 에서도 3열 한 줄)
 *   · 폴리코드팀(곰곰이 팀장·껄렁이·댕댕이·제민이): 데스크톱 4열 / 모바일 2×2
 * - 수동 조회: 팝업을 열 때와 팝업 안 [↻ 새로고침] 을 누를 때만 GET /api/token-usage 를 부릅니다.
 *   (자동 새로고침·폴링 없음 — 사용량을 읽는 일 자체가 사용량을 쓰기 때문입니다)
 * - 비서실: 카드(도넛)를 누르면 그 아래 컴팩트 편집 바가 열려 0~100 정수 입력 + [저장].
 *   빈 값으로 저장하면 usage_pct null = 미확인 초기화. 별도의 초기화 버튼은 두지 않습니다.
 *   저장은 POST /api/token-usage → D1 token_usage → (비밀키가 있으면) 비서실 앱 /api/status-sync 즉시 푸시.
 * - 폴리코드팀: 각자 API 로 보고. 80%↑ 앰버, 95%↑ 코랄, 이전 주기(04:00 이전) 회색,
 *   hold(갱신 보류) · unavailable(확인 불가) · 아직 보고 전(usage_pct null + normal)은 '미보고'.
 * - 401 이면 tasks.js 처럼 회의실 비밀번호로 세션을 받아 다시 읽습니다.
 */
(function () {
  'use strict';
  if (window.KusariUsage) return;

  var KEY_STORAGE = 'ai_team_room_key';
  var RING_R = 46;
  var RING_C = Number((2 * Math.PI * RING_R).toFixed(2)); /* 289.03 */

  var state = {
    built: false,
    loading: false,
    saving: {},
    rowMsg: {},
    groupMsg: null,
    editing: null,
    data: null,
    fetchedAt: null,
    error: '',
    msg: '',
    msgTone: '',
    connectOpen: false,
    connectMsg: '',
    prevOverflow: null,
    lastFocus: null
  };
  var els = {};

  function getKey() {
    try { return localStorage.getItem(KEY_STORAGE) || ''; } catch (e) { return ''; }
  }
  function setKey(v) {
    try { localStorage.setItem(KEY_STORAGE, v); } catch (e) { /* ignore */ }
  }
  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  /* KST MM.DD HH:MM — 기기 시간대와 관계없이 한국 시간으로 고정 */
  function fmtKst(iso) {
    if (!iso) return '';
    var d = new Date(iso);
    if (isNaN(d.getTime())) return '';
    try {
      var parts = new Intl.DateTimeFormat('en-CA', {
        timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit',
        hour: '2-digit', minute: '2-digit', hourCycle: 'h23'
      }).formatToParts(d);
      var o = {};
      for (var i = 0; i < parts.length; i++) o[parts[i].type] = parts[i].value;
      return o.month + '.' + o.day + ' ' + o.hour + ':' + o.minute;
    } catch (e) {
      return d.toISOString().slice(5, 16).replace('T', ' ');
    }
  }

  /* 리셋 시각은 ISO(권장) 또는 자유 문구 — 날짜로 읽히면 MM.DD HH:MM KST, 아니면 보낸 문구 그대로 */
  function fmtReset(raw) {
    if (!raw) return '';
    var s = String(raw);
    var t = Date.parse(s);
    if (isNaN(t)) return s;
    return fmtKst(new Date(t).toISOString()) || s;
  }

  function request(path, opts) {
    opts = opts || {};
    var headers = {};
    if (opts.body) headers['Content-Type'] = 'application/json';
    return fetch(path, {
      method: opts.method || 'GET',
      headers: headers,
      body: opts.body,
      cache: 'no-store',
      credentials: 'same-origin'
    }).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (data) {
        if (!res.ok || !data || !data.ok) {
          var err = new Error((data && data.message) || ('HTTP ' + res.status));
          err.status = res.status;
          err.code = data && data.code;
          throw err;
        }
        return data;
      });
    });
  }

  /* ── 화면 만들기 ─────────────────────────────────────── */
  function build() {
    if (state.built) return;
    var root = document.createElement('div');
    root.id = 'usageRoot';
    root.innerHTML =
      '<div class="us-backdrop" id="usageBackdrop" hidden>' +
        '<section class="us-panel" id="usagePanel" role="dialog" aria-modal="true" aria-labelledby="usageTitle" tabindex="-1">' +
          '<header class="us-head">' +
            '<div class="us-head-top">' +
              '<h2 class="us-title" id="usageTitle"><span class="us-title-ico" aria-hidden="true">📊</span>토큰 사용량</h2>' +
              '<div class="us-head-act">' +
                '<button type="button" class="us-refresh" id="usageRefresh">↻ 새로고침</button>' +
                '<button type="button" class="us-x" id="usageClose" aria-label="토큰 사용량 닫기">×</button>' +
              '</div>' +
            '</div>' +
            '<div class="us-head-sub">' +
              '<p class="us-sub">수동 조회 — <b>열 때</b>와 <b>↻ 새로고침</b>에만 불러옵니다 (자동 없음)</p>' +
              '<div class="us-meta" id="usageMeta" aria-live="polite"></div>' +
            '</div>' +
          '</header>' +
          '<div class="us-body" id="usageBody">' +
            '<p class="us-msg">토큰 사용량을 불러오는 중…</p>' +
          '</div>' +
          '<footer class="us-foot">' +
            '<span class="us-legend"><i class="us-lg-ok"></i>정상</span>' +
            '<span class="us-legend"><i class="us-lg-warn"></i>80%↑</span>' +
            '<span class="us-legend"><i class="us-lg-danger"></i>95%↑</span>' +
            '<span class="us-legend"><i class="us-lg-stale"></i>이전 주기</span>' +
            '<span class="us-foot-tip">시각 KST · 비서실 카드를 누르면 수정 · 빈 값 저장 = 미확인</span>' +
          '</footer>' +
        '</section>' +
      '</div>';
    document.body.appendChild(root);

    els.root = root;
    els.backdrop = root.querySelector('#usageBackdrop');
    els.panel = root.querySelector('#usagePanel');
    els.body = root.querySelector('#usageBody');
    els.meta = root.querySelector('#usageMeta');
    els.refresh = root.querySelector('#usageRefresh');
    els.close = root.querySelector('#usageClose');

    els.backdrop.addEventListener('click', function (e) {
      if (e.target === els.backdrop) close();
    });
    els.close.addEventListener('click', close);
    els.refresh.addEventListener('click', function () { load(); });
    els.body.addEventListener('submit', onSubmitEdit);
    els.body.addEventListener('click', onBodyClick);
    els.body.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' && e.target && e.target.id === 'usageKey') {
        e.preventDefault();
        onConnect();
      }
    });
    state.built = true;
  }

  /* ── 도넛 카드 한 장 ─────────────────────────────────── */
  var LABELS = {
    normal: '정상', warn: '주의 · 80%↑', danger: '위험 · 95%↑', stale: '이전 주기',
    hold: '갱신 보류', unavail: '확인 불가', missed: '미보고', unknown: '미확인'
  };
  var WORDS = { hold: '보류', unavail: '불가', missed: '미보고', unknown: '미확인' };
  var BADGE_CLS = {
    normal: 'is-ok', warn: 'is-warn', danger: 'is-danger', stale: 'is-stale',
    hold: 'is-hold', unavail: 'is-unavail', missed: 'is-none', unknown: 'is-none'
  };

  function levelOf(pct) {
    if (pct == null || isNaN(Number(pct))) return 'none';
    var n = Number(pct);
    if (n >= 95) return 'danger';
    if (n >= 80) return 'warn';
    return 'normal';
  }

  /* 카드 하나의 표시 상태를 계산한다.
   * 곰곰이 팀장 리스크(#873): usage_pct === null && status === 'normal' 은 '정상'이 아니라 '미보고'.
   * 비서실의 빈 값(직접 초기화)은 '미확인'. */
  function memberView(m, group) {
    var hasPct = m.usage_pct != null && m.usage_pct !== '' && !isNaN(Number(m.usage_pct));
    var pct = hasPct ? Math.max(0, Math.min(100, Math.round(Number(m.usage_pct)))) : null;
    var status = (m.status === 'hold' || m.status === 'unavailable') ? m.status : 'normal';
    var level = levelOf(pct);
    var stale = !!m.stale && status === 'normal' && pct != null;
    var cardState;
    if (status === 'hold') cardState = 'hold';
    else if (status === 'unavailable') cardState = 'unavail';
    else if (pct != null) cardState = stale ? 'stale' : level;
    else cardState = group.editable ? 'unknown' : 'missed';
    return {
      hasPct: hasPct, pct: pct, status: status, level: level, stale: stale, cardState: cardState,
      label: LABELS[cardState], word: WORDS[cardState] || '', badgeCls: BADGE_CLS[cardState]
    };
  }

  function ringSvg(m, v) {
    var gid = 'usg-' + String(m.id).replace(/[^a-zA-Z0-9_-]/g, '');
    var offset = v.pct != null ? (RING_C * (1 - v.pct / 100)).toFixed(2) : RING_C.toFixed(2);
    var center = v.pct != null
      ? '<span class="us-pct">' + v.pct + '<small>%</small></span>'
      : '<span class="us-ring-word">' + esc(v.word) + '</span>';
    return '<span class="us-ring">' +
        '<svg class="us-ring-svg" viewBox="0 0 120 120" aria-hidden="true" focusable="false">' +
          '<defs><linearGradient id="' + gid + '" x1="16" y1="16" x2="104" y2="104" gradientUnits="userSpaceOnUse">' +
            '<stop class="us-grad-a" offset="0"/><stop class="us-grad-b" offset="1"/>' +
          '</linearGradient></defs>' +
          '<circle class="us-ring-track" cx="60" cy="60" r="' + RING_R + '"/>' +
          '<circle class="us-ring-arc" cx="60" cy="60" r="' + RING_R + '" stroke="url(#' + gid + ')" ' +
            'stroke-dasharray="' + RING_C.toFixed(2) + '" stroke-dashoffset="' + offset + '"/>' +
        '</svg>' +
        '<span class="us-ring-inner">' + center + '</span>' +
      '</span>';
  }

  function cardHtml(m, g) {
    var v = memberView(m, g);
    var editable = !!g.editable;
    var editing = editable && state.editing === m.id;
    var whenTxt = m.updated_at ? fmtKst(m.updated_at) : '';

    var meta;
    if (g.id === 'secretary') {
      meta = '<span class="us-card-time">' + (whenTxt ? '갱신 ' + esc(whenTxt) : '기록 없음') + ' · ↺ 04:00</span>';
    } else {
      meta = '<span class="us-card-time">↺ 리셋 ' + esc(m.reset_at ? fmtReset(m.reset_at) : '—') + '</span>' +
             '<span class="us-card-time">' + (whenTxt ? '갱신 ' + esc(whenTxt) : '기록 없음') + '</span>';
    }
    var note = m.note ? '<span class="us-card-note" title="' + esc(m.note) + '">' + esc(m.note) + '</span>' : '';

    var inner = ringSvg(m, v) +
      '<span class="us-card-name">' +
        '<span class="us-card-ava" aria-hidden="true">' + esc(m.emoji || '·') + '</span>' +
        '<span class="us-card-nm">' + esc(m.name) + '</span>' +
        (editable ? '<span class="us-pen" aria-hidden="true">✎</span>' : '') +
      '</span>' +
      '<span class="us-badge ' + v.badgeCls + '">' + esc(v.label) + '</span>' +
      '<span class="us-card-meta">' + meta + '</span>' +
      note;

    var attrs = ' class="us-card' + (editing ? ' is-editing' : '') + '"' +
      ' data-member="' + esc(m.id) + '"' +
      ' data-level="' + v.level + '"' +
      ' data-status="' + v.status + '"' +
      ' data-state="' + v.cardState + '"' +
      ' data-stale="' + (v.stale ? 'true' : 'false') + '"' +
      ' data-editable="' + (editable ? 'true' : 'false') + '"';

    if (editable) {
      var aria = m.name + (v.pct != null ? ' ' + v.pct + '%' : ' ' + v.label) + ' — 눌러서 사용률 수정';
      return '<li' + attrs + '>' +
        '<button type="button" class="us-card-hit" data-us-edit-open="' + esc(m.id) + '"' +
          ' aria-pressed="' + (editing ? 'true' : 'false') + '" aria-label="' + esc(aria) + '">' +
          inner +
        '</button>' +
      '</li>';
    }
    return '<li' + attrs + '><div class="us-card-hit">' + inner + '</div></li>';
  }

  /* 비서실 카드를 누르면 나타나는 컴팩트 편집 바 (평소엔 자리를 차지하지 않음) */
  function editBarHtml(g) {
    if (!state.editing) return '';
    var m = null;
    var list = g.members || [];
    for (var i = 0; i < list.length; i++) {
      if (String(list[i].id) === String(state.editing)) { m = list[i]; break; }
    }
    if (!m) return '';
    var v = memberView(m, g);
    var val = v.pct == null ? '' : String(v.pct);
    var busy = !!state.saving[m.id];
    var msg = state.rowMsg[m.id];
    return '<form class="us-edit" data-us-edit data-member="' + esc(m.id) + '" autocomplete="off" novalidate>' +
      '<div class="us-edit-top">' +
        '<label class="us-edit-lbl" for="us-num-' + esc(m.id) + '">' +
          '<span aria-hidden="true">' + esc(m.emoji || '') + '</span> ' + esc(m.name) + ' 사용률' +
        '</label>' +
        '<div class="us-edit-ctl">' +
          '<input class="us-num" id="us-num-' + esc(m.id) + '" data-us-num type="number" inputmode="numeric" min="0" max="100" step="1" ' +
            'value="' + esc(val) + '" placeholder="0~100" aria-label="' + esc(m.name) + ' 사용률 (0~100 퍼센트)">' +
          '<span class="us-unit">%</span>' +
          '<button type="submit" class="us-btn us-btn-primary" data-us-save' + (busy ? ' disabled' : '') + '>' + (busy ? '저장 중…' : '저장') + '</button>' +
          '<button type="button" class="us-btn us-btn-ghost" data-us-cancel' + (busy ? ' disabled' : '') + '>취소</button>' +
        '</div>' +
      '</div>' +
      '<p class="us-edit-hint">0~100 정수 · 비우고 저장하면 <b>미확인</b>으로 초기화됩니다.</p>' +
      '<div class="us-edit-msg' + (msg && msg.isErr ? ' is-err' : '') + '" role="status">' + esc(msg ? msg.text : '') + '</div>' +
    '</form>';
  }

  function groupHtml(g) {
    var members = (g.members || []).map(function (m) { return cardHtml(m, g); }).join('');
    var tag;
    var note = g.note || '';
    if (g.id === 'secretary') {
      var next = g.reset_rule && g.reset_rule.next_reset_at ? fmtKst(g.reset_rule.next_reset_at) : '';
      tag = next ? '다음 리셋 ' + next : '매일 04:00 리셋';
    } else {
      tag = '매일 09:00 · 17:00 보고';
    }
    var msgHtml = (g.id === 'secretary' && state.groupMsg && state.groupMsg.text)
      ? '<p class="us-group-msg' + (state.groupMsg.isErr ? ' is-err' : '') + '" role="status">' + esc(state.groupMsg.text) + '</p>'
      : '';
    return '<section class="us-group" data-group="' + esc(g.id) + '" aria-label="' + esc(g.title) + '">' +
      '<div class="us-group-head">' +
        '<h3 class="us-group-name"><span class="us-dot" aria-hidden="true"></span>' + esc(g.title) + '</h3>' +
        '<span class="us-group-tag">' + esc(tag) + '</span>' +
        '<span class="us-group-people">' + esc(g.subtitle || '') + '</span>' +
      '</div>' +
      (note ? '<p class="us-group-note">' + esc(note) + '</p>' : '') +
      msgHtml +
      '<ul class="us-grid" role="list">' + members + '</ul>' +
      (g.editable ? editBarHtml(g) : '') +
    '</section>';
  }

  function connectHtml() {
    return '<div class="us-connect" id="usageConnect">' +
      '<p>회의실 비밀번호를 입력하면 토큰 사용량을 읽고 저장할 수 있습니다. 비밀번호는 이 브라우저에만 저장됩니다.</p>' +
      '<div class="us-connect-row">' +
        '<input class="us-input" id="usageKey" type="password" autocomplete="current-password" placeholder="회의실 입장 비밀번호" aria-label="회의실 입장 비밀번호">' +
        '<button type="button" class="us-btn us-btn-primary" id="usageConnectBtn">연결</button>' +
      '</div>' +
      '<div class="us-err" id="usageConnectErr" role="alert">' + esc(state.connectMsg || '') + '</div>' +
    '</div>';
  }

  function render() {
    if (!state.built) return;
    els.refresh.disabled = state.loading;
    els.refresh.textContent = state.loading ? '불러오는 중…' : '↻ 새로고침';

    var dotCls = state.loading ? ' is-busy' : (state.error ? ' is-err' : '');
    var metaTxt;
    if (state.loading && !state.data) metaTxt = '불러오는 중…';
    else if (state.fetchedAt) metaTxt = '조회 ' + fmtKst(state.fetchedAt) + ' KST';
    else metaTxt = '아직 불러오지 않았습니다';
    els.meta.innerHTML = '<span class="us-live' + dotCls + '" aria-hidden="true"></span><span>' + esc(metaTxt) + '</span>';

    var html = '';
    if (state.connectOpen) html += connectHtml();
    if (state.msg) html += '<p class="us-msg' + (state.msgTone ? ' ' + state.msgTone : '') + '" role="status">' + esc(state.msg) + '</p>';
    if (state.error) html += '<p class="us-msg is-err" role="alert">' + esc(state.error) + '</p>';
    if (state.data && state.data.groups && state.data.groups.length) {
      html += state.data.groups.map(groupHtml).join('');
    } else if (state.loading && !state.error) {
      html += '<p class="us-msg" role="status">토큰 사용량을 불러오는 중…</p>';
    }
    els.body.innerHTML = html;
    if (state.editing) focusEdit(false);
  }

  function replaceMember(member) {
    if (!member || !state.data || !state.data.groups) return;
    for (var i = 0; i < state.data.groups.length; i++) {
      var list = state.data.groups[i].members || [];
      for (var j = 0; j < list.length; j++) {
        if (String(list[j].id) === String(member.id)) {
          list[j] = member;
          return;
        }
      }
    }
  }

  /* ── 불러오기 (열 때 · 새로고침 버튼) ─────────────────── */
  function load() {
    if (state.loading) return;
    state.loading = true;
    state.error = '';
    state.msg = '';
    state.connectMsg = '';
    state.editing = null;
    state.groupMsg = null;
    state.rowMsg = {};
    render();
    request('/api/token-usage').then(function (d) {
      state.loading = false;
      state.data = d;
      state.fetchedAt = d.server_time || new Date().toISOString();
      state.connectOpen = false;
      state.rowMsg = {};
      state.saving = {};
      state.editing = null;
      state.groupMsg = null;
      render();
    }).catch(function (err) {
      state.loading = false;
      if (err && (err.status === 401 || err.status === 403)) {
        state.connectOpen = true;
        state.connectMsg = '회의실 비밀번호로 연결하면 사용량을 읽고 저장할 수 있습니다.';
        render();
        setTimeout(function () { try { document.getElementById('usageKey').focus(); } catch (e) { /* ignore */ } }, 40);
      } else {
        state.error = '토큰 사용량을 불러오지 못했습니다. ' + ((err && err.message) || '') + ' 잠시 뒤 ↻ 새로고침을 눌러 주세요.';
        render();
      }
    });
  }

  /* ── 포커스 ──────────────────────────────────────────── */
  function focusEdit(select) {
    if (!state.editing) return;
    var el = document.getElementById('us-num-' + state.editing);
    if (!el) return;
    try { el.focus(); if (select) el.select(); } catch (e) { /* ignore */ }
  }
  function focusCard(id) {
    if (!id) return;
    var el = document.querySelector('.us-card[data-member="' + String(id).replace(/"/g, '') + '"] [data-us-edit-open]');
    if (el) { try { el.focus(); } catch (e) { /* ignore */ } }
  }

  /* ── 비서실 카드 편집 바 저장 / 취소 ─────────────────── */
  function setRowMsg(id, text, isErr) {
    state.rowMsg[id] = { text: text || '', isErr: !!isErr };
  }

  function openEdit(id) {
    if (!id || state.saving[id]) return;
    if (state.editing === id) { focusEdit(true); return; }
    if (state.editing) setRowMsg(state.editing, '');
    state.editing = id;
    state.groupMsg = null;
    setRowMsg(id, '');
    render();
    focusEdit(true);
  }

  function cancelEdit() {
    var ed = state.editing;
    if (!ed) return;
    setRowMsg(ed, '');
    state.editing = null;
    render();
    focusCard(ed);
  }

  function saveRow(id, pct, okText) {
    state.saving[id] = true;
    state.groupMsg = null;
    render();
    request('/api/token-usage', {
      method: 'POST',
      body: JSON.stringify({ member: id, usage_pct: pct })
    }).then(function (d) {
      state.saving[id] = false;
      replaceMember(d.member);
      state.editing = null;
      state.groupMsg = { text: okText, isErr: false };
      setRowMsg(id, '');
      render();
      focusCard(id);
    }).catch(function (err) {
      state.saving[id] = false;
      if (err && (err.status === 401 || err.status === 403)) {
        state.connectOpen = true;
        state.connectMsg = '다시 연결한 뒤 저장해 주세요.';
      }
      setRowMsg(id, '저장하지 못했습니다. ' + ((err && err.message) || ''), true);
      render();
      focusEdit(false);
    });
  }

  function onSubmitEdit(e) {
    var form = e.target && e.target.closest ? e.target.closest('form[data-us-edit]') : null;
    if (!form) return;
    e.preventDefault();
    var id = form.getAttribute('data-member');
    var input = form.querySelector('[data-us-num]');
    var raw = input ? String(input.value).trim() : '';
    if (!id || state.saving[id]) return;

    var pct;
    var okText;
    if (raw === '') {
      /* 빈 값 저장 = 미확인 초기화 (별도 초기화 버튼 없음) */
      pct = null;
      okText = '사용량을 미확인으로 초기화했습니다.';
    } else {
      var n = Number(raw);
      if (!isFinite(n) || n < 0 || n > 100 || Math.floor(n) !== n) {
        setRowMsg(id, '0~100 사이 정수로 입력해 주세요.', true);
        render();
        focusEdit(true);
        return;
      }
      pct = n;
      okText = '사용률 ' + n + '% 를 저장했습니다.';
    }
    setRowMsg(id, '');
    saveRow(id, pct, okText);
  }

  function onBodyClick(e) {
    var t = e.target;
    if (!t || !t.closest) return;
    var openBtn = t.closest('[data-us-edit-open]');
    if (openBtn) {
      openEdit(openBtn.getAttribute('data-us-edit-open'));
      return;
    }
    var cancelBtn = t.closest('[data-us-cancel]');
    if (cancelBtn) { cancelEdit(); return; }
    var connBtn = t.closest('#usageConnectBtn');
    if (connBtn) { onConnect(); return; }
  }

  function onConnect() {
    var input = document.getElementById('usageKey');
    var btn = document.getElementById('usageConnectBtn');
    var errEl = document.getElementById('usageConnectErr');
    var v = input ? input.value.trim() : '';
    if (!v) { if (errEl) errEl.textContent = '비밀번호를 입력하세요.'; return; }
    if (errEl) errEl.textContent = '확인 중…';
    if (btn) btn.disabled = true;
    fetch('/api/session', {
      method: 'POST',
      headers: { 'X-Room-Key': v, 'Content-Type': 'application/json' },
      body: '{}',
      cache: 'no-store',
      credentials: 'same-origin'
    }).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (d) {
        return { ok: res.ok && d.ok, status: res.status };
      });
    }).then(function (out) {
      if (btn) btn.disabled = false;
      if (!out.ok) {
        if (errEl) errEl.textContent = out.status === 401 ? '비밀번호가 맞지 않습니다.' : '연결할 수 없습니다.';
        return;
      }
      setKey(v);
      state.connectOpen = false;
      state.connectMsg = '';
      load();
    }).catch(function () {
      if (btn) btn.disabled = false;
      if (errEl) errEl.textContent = '연결할 수 없습니다. 잠시 후 다시 시도하세요.';
    });
  }

  function onKeyDown(e) {
    if (e.key === 'Escape' && els.backdrop && !els.backdrop.hidden) {
      if (state.editing) {
        e.preventDefault();
        cancelEdit();
        return;
      }
      e.preventDefault();
      close();
    }
  }

  function open() {
    build();
    if (!els.backdrop.hidden) return;
    state.prevOverflow = document.documentElement.style.overflow;
    state.lastFocus = document.activeElement;
    els.backdrop.hidden = false;
    try { els.body.scrollTop = 0; } catch (e) { /* ignore */ }
    document.documentElement.style.overflow = 'hidden';
    document.addEventListener('keydown', onKeyDown);
    setTimeout(function () { try { els.panel.focus(); } catch (e) { /* ignore */ } }, 50);
    load();
  }

  function close() {
    if (!els.backdrop) return;
    if (els.backdrop.hidden) return;
    state.editing = null;
    els.backdrop.hidden = true;
    document.removeEventListener('keydown', onKeyDown);
    document.documentElement.style.overflow = state.prevOverflow || '';
    try { if (state.lastFocus && state.lastFocus.focus) state.lastFocus.focus(); } catch (e) { /* ignore */ }
  }

  document.addEventListener('click', function (e) {
    var t = e.target && e.target.closest ? e.target.closest('[data-usage-open]') : null;
    if (!t) return;
    e.preventDefault();
    open();
  });

  window.KusariUsage = { open: open, close: close, reload: load };
})();
