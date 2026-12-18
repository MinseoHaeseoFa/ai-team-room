/* 코랩스페이스 — 📊 토큰 사용량 팝업 (2026-12-18)
 *
 * - 하단 [📊 토큰 사용량] 버튼(data-usage-open)을 누르면 열립니다.
 * - 수동 조회: 팝업을 열 때와 팝업 안 [↻ 새로고침] 을 누를 때만 GET /api/token-usage 를 부릅니다.
 *   (자동 새로고침·폴링 없음 — 사용량을 읽는 일 자체가 사용량을 쓰기 때문입니다)
 * - 비서실(김실장·꼬붕이·똑순이): 대표님이 줄마다 0~100% 입력·저장·초기화(미확인).
 *   저장은 POST /api/token-usage → D1 token_usage → (비밀키가 있으면) 비서실 앱 /api/status-sync 즉시 푸시.
 * - 폴리코드팀(곰곰이 팀장·껄렁이·댕댕이·제민이): 사용률 바·% (80%↑ 노랑 · 95%↑ 빨강) · 리셋 시각 · 마지막 갱신 시각.
 *   상태 normal / hold(갱신 보류) / unavailable(확인 불가).
 * - 401 이면 tasks.js 처럼 회의실 비밀번호로 세션을 받아 다시 읽습니다.
 */
(function () {
  'use strict';
  if (window.KusariUsage) return;

  var KEY_STORAGE = 'ai_team_room_key';
  var state = {
    built: false,
    loading: false,
    saving: {},
    rowMsg: {},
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
    var out = fmtKst(new Date(t).toISOString());
    return out ? out + ' KST' : s;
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
              '<button type="button" class="us-x" id="usageClose" aria-label="토큰 사용량 닫기">×</button>' +
            '</div>' +
            '<div class="us-tools">' +
              '<p class="us-sub">수동 조회 — <b>열 때</b>와 <b>↻ 새로고침</b>에만 불러옵니다 (자동 새로고침 없음)</p>' +
              '<button type="button" class="us-refresh" id="usageRefresh">↻ 새로고침</button>' +
            '</div>' +
            '<div class="us-meta" id="usageMeta" aria-live="polite"></div>' +
          '</header>' +
          '<div class="us-body" id="usageBody">' +
            '<p class="us-msg">토큰 사용량을 불러오는 중…</p>' +
          '</div>' +
          '<footer class="us-foot">' +
            '<span class="us-legend"><i class="us-lg-ok"></i>기본</span>' +
            '<span class="us-legend"><i class="us-lg-warn"></i>80% 이상 노랑</span>' +
            '<span class="us-legend"><i class="us-lg-danger"></i>95% 이상 빨강</span>' +
            '<span>폴리코드팀은 매일 09:00 · 17:00 각자 본인 줄만 API(<b>POST /api/token-usage</b>)로 보고합니다.</span>' +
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

  function badge(label, cls) {
    return '<span class="us-badge ' + cls + '">' + esc(label) + '</span>';
  }

  function levelOf(pct) {
    if (pct == null || isNaN(Number(pct))) return 'none';
    var n = Number(pct);
    if (n >= 95) return 'danger';
    if (n >= 80) return 'warn';
    return 'normal';
  }

  function editFormHtml(m) {
    var val = m.usage_pct == null ? '' : String(Math.round(Number(m.usage_pct)));
    var busy = !!state.saving[m.id];
    var msg = state.rowMsg[m.id];
    return '<form class="us-edit" data-us-edit data-member="' + esc(m.id) + '" autocomplete="off" novalidate>' +
      '<label class="us-edit-lbl" for="us-num-' + esc(m.id) + '">직접 입력</label>' +
      '<div class="us-edit-ctl">' +
        '<input class="us-num" id="us-num-' + esc(m.id) + '" data-us-num type="number" inputmode="numeric" min="0" max="100" step="1" ' +
          'value="' + esc(val) + '" placeholder="0~100" aria-label="' + esc(m.name) + ' 사용률 (0~100 퍼센트)">' +
        '<span class="us-unit">%</span>' +
        '<button type="submit" class="us-btn us-btn-primary" data-us-save' + (busy ? ' disabled' : '') + '>' + (busy ? '저장 중…' : '저장') + '</button>' +
        '<button type="button" class="us-btn us-btn-ghost" data-us-reset' + (busy || m.usage_pct == null ? ' disabled' : '') + '>초기화</button>' +
      '</div>' +
      '<div class="us-edit-msg' + (msg && msg.isErr ? ' is-err' : '') + '" role="status">' + esc(msg ? msg.text : '') + '</div>' +
    '</form>';
  }

  function memberRowHtml(m, group) {
    var hasPct = m.usage_pct != null && m.usage_pct !== '' && !isNaN(Number(m.usage_pct));
    var pct = hasPct ? Math.max(0, Math.min(100, Number(m.usage_pct))) : null;
    var status = m.status === 'hold' || m.status === 'unavailable' ? m.status : 'normal';
    var level = levelOf(pct);
    var stale = !!m.stale && status === 'normal';

    var nameBadges = stale ? ' ' + badge('이전 주기', 'is-stale') : '';
    var when = m.updated_at
      ? '마지막 갱신 ' + esc(fmtKst(m.updated_at)) + ' KST'
      : '아직 기록 없음';

    var valueHtml;
    if (status === 'hold') valueHtml = badge('갱신 보류', 'is-hold');
    else if (status === 'unavailable') valueHtml = badge('확인 불가', 'is-unavail');
    else if (hasPct) valueHtml = '<span class="us-pct">' + esc(String(Math.round(pct))) + '<small>%</small></span>';
    else valueHtml = '<span class="us-pct is-empty">' + (group.id === 'secretary' ? '미확인' : '미보고') + '</span>';

    var barHtml = (status === 'normal' && hasPct)
      ? '<div class="us-bar" role="img" aria-label="사용률 ' + esc(String(Math.round(pct))) + '%"><span style="width:' + pct + '%"></span></div>'
      : '';

    var facts = [];
    if (group.id === 'secretary') {
      var next = group.reset_rule && group.reset_rule.next_reset_at ? fmtKst(group.reset_rule.next_reset_at) : '';
      facts.push('<span class="us-fact">↺ 다음 리셋 <b>' + esc(next ? next + ' KST' : '매일 04:00 KST') + '</b></span>');
      if (stale) facts.push('<span class="us-fact">지난 주기(04:00 이전) 기록</span>');
    } else {
      facts.push('<span class="us-fact">↺ 리셋 <b>' + esc(m.reset_at ? fmtReset(m.reset_at) : '미보고') + '</b></span>');
    }
    var factsHtml = '<div class="us-facts">' + facts.join('') + '</div>';

    var noteHtml = m.note ? '<p class="us-note">' + esc(m.note) + '</p>' : '';
    var editHtml = group.editable ? editFormHtml(m) : '';

    return '<li class="us-row" data-member="' + esc(m.id) + '" data-level="' + level + '" data-status="' + status + '" data-stale="' + (stale ? 'true' : 'false') + '">' +
      '<div class="us-row-main">' +
        '<div class="us-who">' +
          '<span class="us-ava" aria-hidden="true">' + esc(m.emoji || '·') + '</span>' +
          '<div class="us-who-txt">' +
            '<span class="us-name">' + esc(m.name) + nameBadges + '</span>' +
            '<span class="us-when">' + when + '</span>' +
          '</div>' +
        '</div>' +
        '<div class="us-value">' + valueHtml + '</div>' +
      '</div>' +
      barHtml +
      factsHtml +
      noteHtml +
      editHtml +
    '</li>';
  }

  function groupHtml(g) {
    var tag = g.editable ? '대표님 직접 입력' : '각자 API 보고';
    var members = (g.members || []).map(function (m) { return memberRowHtml(m, g); }).join('');
    return '<section class="us-group" data-group="' + esc(g.id) + '" aria-label="' + esc(g.title) + '">' +
      '<div class="us-group-head">' +
        '<h3 class="us-group-name"><span class="us-dot" aria-hidden="true"></span>' + esc(g.title) +
          '<span class="us-group-people">' + esc(g.subtitle || '') + '</span></h3>' +
        '<span class="us-group-tag">' + esc(tag) + '</span>' +
        '<p class="us-group-note">' + esc(g.note || '') + '</p>' +
      '</div>' +
      '<ul class="us-list">' + members + '</ul>' +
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
    render();
    request('/api/token-usage').then(function (d) {
      state.loading = false;
      state.data = d;
      state.fetchedAt = d.server_time || new Date().toISOString();
      state.connectOpen = false;
      state.rowMsg = {};
      state.saving = {};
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

  /* ── 비서실 줄 저장 / 초기화 ──────────────────────────── */
  function setRowMsg(id, text, isErr) {
    state.rowMsg[id] = { text: text, isErr: !!isErr };
  }

  function saveRow(id, pct, okText) {
    state.saving[id] = true;
    render();
    request('/api/token-usage', {
      method: 'POST',
      body: JSON.stringify({ member: id, usage_pct: pct })
    }).then(function (d) {
      state.saving[id] = false;
      replaceMember(d.member);
      setRowMsg(id, okText, false);
      state.msg = '';
      render();
    }).catch(function (err) {
      state.saving[id] = false;
      if (err && (err.status === 401 || err.status === 403)) {
        state.connectOpen = true;
        state.connectMsg = '다시 연결한 뒤 저장해 주세요.';
      }
      setRowMsg(id, '저장하지 못했습니다. ' + ((err && err.message) || ''), true);
      render();
    });
  }

  function onSubmitEdit(e) {
    var form = e.target && e.target.closest ? e.target.closest('form[data-us-edit]') : null;
    if (!form) return;
    e.preventDefault();
    var id = form.getAttribute('data-member');
    var input = form.querySelector('[data-us-num]');
    var raw = input ? String(input.value).trim() : '';
    if (raw === '') {
      setRowMsg(id, '0~100 사이 숫자를 입력해 주세요. 비우려면 초기화를 누르세요.', true);
      render();
      return;
    }
    var n = Number(raw);
    if (!isFinite(n) || n < 0 || n > 100 || Math.floor(n) !== n) {
      setRowMsg(id, '0~100 사이 정수로 입력해 주세요.', true);
      render();
      return;
    }
    if (state.saving[id]) return;
    setRowMsg(id, '', false);
    saveRow(id, n, '사용률 ' + n + '% 를 저장했습니다.');
  }

  function onBodyClick(e) {
    var t = e.target;
    var resetBtn = t && t.closest ? t.closest('[data-us-reset]') : null;
    if (resetBtn) {
      var form = resetBtn.closest('form[data-us-edit]');
      var id = form ? form.getAttribute('data-member') : '';
      if (!id || state.saving[id]) return;
      setRowMsg(id, '', false);
      saveRow(id, null, '사용량을 초기화했습니다(미확인).');
      return;
    }
    var connBtn = t && t.closest ? t.closest('#usageConnectBtn') : null;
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
