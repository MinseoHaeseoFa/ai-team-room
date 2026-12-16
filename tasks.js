/* 코랩스페이스 — 폴리코드팀 📋 업무지시 드로어 (2026-12-17)
 *
 * - 상단 [data-tasks-open] 버튼(📋 업무지시)을 누르면 열립니다.
 * - 회의실 API(/api/tasks)를 회의실 비밀번호(ai_team_room_key)로 호출합니다.
 *   회의실 비밀번호가 없으면 드로어 안에서 바로 연결할 수 있습니다(POST /api/session).
 * - 390px 모바일: 전체 화면 시트, PC: 오른쪽 드로어(폭 580px)
 */
(function () {
  'use strict';
  if (window.KusariTasks) return;

  var KEY_STORAGE = 'ai_team_room_key';
  var ASSIGNEES = ['곰곰이 팀장', '껄렁이', '댕댕이', '제민이', '폴리코드팀 전체'];
  var STATUSES = ['pending', 'in_progress', 'done'];
  var STATUS_LABELS = { pending: '대기', in_progress: '진행 중', done: '완료' };

  var state = {
    built: false,
    tasks: [],
    loading: false,
    saving: false,
    showConnect: false,
    connectMsg: '',
    filterStatus: '',
    filterAssignee: '',
    prevOverflow: null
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
  function kst(iso) {
    try {
      return new Date(iso).toLocaleString('ko-KR', {
        timeZone: 'Asia/Seoul', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false
      });
    } catch (e) { return ''; }
  }
  function request(path, opts) {
    opts = opts || {};
    var headers = { 'X-Room-Key': getKey() };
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
          throw err;
        }
        return data;
      });
    });
  }

  function assigneeOptions(selected) {
    return ASSIGNEES.map(function (v) {
      return '<option value="' + esc(v) + '"' + (v === selected ? ' selected' : '') + '>' + esc(v) + '</option>';
    }).join('');
  }
  function statusOptions(selected) {
    return STATUSES.map(function (s) {
      return '<option value="' + s + '"' + (s === selected ? ' selected' : '') + '>' + STATUS_LABELS[s] + '</option>';
    }).join('');
  }

  function build() {
    if (state.built) return;
    var root = document.createElement('div');
    root.id = 'tkRoot';
    root.innerHTML =
      '<div class="tk-backdrop" id="tkBackdrop" hidden>' +
        '<section class="tk-panel" role="dialog" aria-modal="true" aria-labelledby="tkHeading">' +
          '<div class="tk-head">' +
            '<div><h2 id="tkHeading">📋 업무지시</h2>' +
            '<p>폴리코드팀 전용 · 곰곰이 팀장 · 껄렁이 · 댕댕이 · 제민이</p></div>' +
            '<button type="button" class="tk-x" data-tk-close aria-label="업무지시 닫기">×</button>' +
          '</div>' +
          '<div class="tk-body">' +
            '<div class="tk-connect" id="tkConnect" hidden>' +
              '<p>회의실 비밀번호를 입력하면 업무지시를 읽고 쓸 수 있습니다. 비밀번호는 이 브라우저에만 저장됩니다.</p>' +
              '<div class="tk-connect-row">' +
                '<input class="tk-input" id="tkConnectKey" type="password" autocomplete="current-password" placeholder="회의실 입장 비밀번호" aria-label="회의실 입장 비밀번호">' +
                '<button type="button" class="tk-btn tk-btn-primary" id="tkConnectBtn">연결</button>' +
              '</div>' +
              '<div class="tk-err" id="tkConnectErr" role="alert"></div>' +
            '</div>' +
            '<form class="tk-form" id="tkForm" autocomplete="off">' +
              '<input class="tk-input" id="tkTitle" name="title" maxlength="200" placeholder="새 업무지시 제목" aria-label="업무 제목" required>' +
              '<textarea class="tk-textarea" id="tkDesc" name="description" rows="2" maxlength="4000" placeholder="상세 내용 (선택)" aria-label="업무 상세 내용"></textarea>' +
              '<div class="tk-row">' +
                '<label class="tk-field"><span>담당</span><select class="tk-select" id="tkAssignee" aria-label="담당 선택">' + assigneeOptions('폴리코드팀 전체') + '</select></label>' +
                '<label class="tk-field"><span>우선순위</span><select class="tk-select" id="tkPriority" aria-label="우선순위 선택">' +
                  '<option value="보통">보통</option><option value="높음">높음</option>' +
                '</select></label>' +
              '</div>' +
              '<button type="submit" class="tk-btn tk-btn-primary" id="tkSubmit">업무지시 등록</button>' +
            '</form>' +
            '<div class="tk-filters" id="tkFilters">' +
              '<div class="tk-chips" role="group" aria-label="상태 필터">' +
                '<button type="button" class="tk-chip" data-tk-status="" aria-pressed="true">전체</button>' +
                '<button type="button" class="tk-chip" data-tk-status="pending" aria-pressed="false">대기</button>' +
                '<button type="button" class="tk-chip" data-tk-status="in_progress" aria-pressed="false">진행 중</button>' +
                '<button type="button" class="tk-chip" data-tk-status="done" aria-pressed="false">완료</button>' +
              '</div>' +
              '<select class="tk-select tk-select-sm" id="tkAssigneeFilter" aria-label="담당 필터">' +
                '<option value="">담당 전체</option>' + assigneeOptions('') +
              '</select>' +
            '</div>' +
            '<div class="tk-msg" id="tkMsg" role="status" aria-live="polite"></div>' +
            '<div class="tk-list" id="tkList"></div>' +
          '</div>' +
        '</section>' +
      '</div>';
    document.body.appendChild(root);

    els.root = root;
    els.backdrop = root.querySelector('#tkBackdrop');
    els.panel = root.querySelector('.tk-panel');
    els.msg = root.querySelector('#tkMsg');
    els.form = root.querySelector('#tkForm');
    els.title = root.querySelector('#tkTitle');
    els.desc = root.querySelector('#tkDesc');
    els.assignee = root.querySelector('#tkAssignee');
    els.priority = root.querySelector('#tkPriority');
    els.submit = root.querySelector('#tkSubmit');
    els.filters = root.querySelector('#tkFilters');
    els.assigneeFilter = root.querySelector('#tkAssigneeFilter');
    els.list = root.querySelector('#tkList');
    els.connect = root.querySelector('#tkConnect');
    els.connectKey = root.querySelector('#tkConnectKey');
    els.connectBtn = root.querySelector('#tkConnectBtn');
    els.connectErr = root.querySelector('#tkConnectErr');

    els.backdrop.addEventListener('click', function (e) {
      if (e.target === els.backdrop) close();
    });
    Array.prototype.forEach.call(root.querySelectorAll('[data-tk-close]'), function (b) {
      b.addEventListener('click', close);
    });
    els.form.addEventListener('submit', onSubmit);
    els.filters.addEventListener('click', function (e) {
      var b = e.target && e.target.closest ? e.target.closest('.tk-chip') : null;
      if (!b) return;
      state.filterStatus = b.getAttribute('data-tk-status') || '';
      render();
    });
    els.assigneeFilter.addEventListener('change', function () {
      state.filterAssignee = els.assigneeFilter.value;
      render();
    });
    els.list.addEventListener('change', onListChange);
    els.list.addEventListener('click', onListClick);
    els.connectBtn.addEventListener('click', onConnect);
    els.connectKey.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { e.preventDefault(); onConnect(); }
    });
    state.built = true;
  }

  function note(text, isErr) {
    if (!els.msg) return;
    els.msg.textContent = text || '';
    els.msg.className = 'tk-msg' + (isErr ? ' is-err' : '');
  }

  function cardHtml(t) {
    var st = STATUS_LABELS[t.status] ? t.status : 'pending';
    return '<article class="tk-card" data-id="' + esc(t.id) + '" data-status="' + st + '">' +
      '<div class="tk-card-top">' +
        '<h3 class="tk-title">' + (t.priority === '높음' ? '<span class="tk-pri">높음</span>' : '') +
          esc(t.title) + '<span class="tk-st" data-s="' + st + '">' + esc(STATUS_LABELS[st]) + '</span></h3>' +
        '<button type="button" class="tk-del" data-tk-act="delete" aria-label="업무지시 삭제">삭제</button>' +
      '</div>' +
      (t.description ? '<p class="tk-desc">' + esc(t.description) + '</p>' : '') +
      '<div class="tk-card-row">' +
        '<label class="tk-mini"><span>담당</span><select class="tk-select tk-select-sm" data-tk-act="assignee" aria-label="담당 변경">' +
          assigneeOptions(t.assignee) + '</select></label>' +
        '<label class="tk-mini"><span>상태</span><select class="tk-select tk-select-sm" data-tk-act="status" aria-label="상태 변경">' +
          statusOptions(st) + '</select></label>' +
      '</div>' +
      '<label class="tk-note-wrap"><span>결과 메모</span>' +
        '<textarea class="tk-textarea tk-note" data-tk-act="note" rows="2" maxlength="4000" placeholder="진행 상황·결과 메모">' +
        esc(t.result_note || '') + '</textarea></label>' +
      '<div class="tk-card-foot">' +
        '<span class="tk-time">등록 ' + esc(kst(t.created_at)) +
          (t.updated_at && t.updated_at !== t.created_at ? ' · 수정 ' + esc(kst(t.updated_at)) : '') + '</span>' +
        '<button type="button" class="tk-btn tk-btn-sm" data-tk-act="save-note">결과 저장</button>' +
      '</div>' +
    '</article>';
  }

  function filteredTasks() {
    return state.tasks.filter(function (t) {
      if (state.filterStatus && t.status !== state.filterStatus) return false;
      if (state.filterAssignee && t.assignee !== state.filterAssignee) return false;
      return true;
    });
  }

  function render() {
    if (!state.built) return;
    var locked = state.showConnect || !getKey();
    els.form.classList.toggle('tk-hidden', locked);
    els.filters.classList.toggle('tk-hidden', locked);
    els.list.classList.toggle('tk-hidden', locked);
    els.connect.hidden = !locked;
    els.connectErr.textContent = state.connectMsg || '';
    Array.prototype.forEach.call(els.filters.querySelectorAll('.tk-chip'), function (b) {
      b.setAttribute('aria-pressed', (b.getAttribute('data-tk-status') || '') === state.filterStatus ? 'true' : 'false');
    });
    els.assigneeFilter.value = state.filterAssignee;
    if (locked) { els.list.innerHTML = ''; return; }

    if (state.loading && !state.tasks.length) {
      els.list.innerHTML = '<div class="tk-empty">업무지시를 불러오는 중…</div>';
      return;
    }
    var items = filteredTasks();
    if (!items.length) {
      els.list.innerHTML = '<div class="tk-empty">' + (state.tasks.length
        ? '이 필터에 맞는 업무지시가 없습니다.'
        : '아직 업무지시가 없습니다.<br>위에 첫 업무지시를 등록해 보세요.') + '</div>';
      return;
    }
    els.list.innerHTML = items.map(cardHtml).join('');
  }

  function replaceTask(task) {
    if (!task) return;
    for (var i = 0; i < state.tasks.length; i++) {
      if (String(state.tasks[i].id) === String(task.id)) { state.tasks[i] = task; return; }
    }
    state.tasks.unshift(task);
  }

  function load() {
    if (!getKey()) { state.showConnect = true; state.connectMsg = ''; render(); return Promise.resolve(); }
    state.loading = true;
    render();
    return request('/api/tasks').then(function (d) {
      state.loading = false;
      state.showConnect = false;
      state.connectMsg = '';
      state.tasks = d.tasks || [];
      render();
    }).catch(function (err) {
      state.loading = false;
      if (err && (err.status === 401 || err.status === 403)) {
        state.showConnect = true;
        state.connectMsg = '회의실 비밀번호를 입력하면 연결됩니다.';
        render();
      } else {
        render();
        note('업무지시를 불러오지 못했습니다. ' + ((err && err.message) || ''), true);
      }
    });
  }

  function onSubmit(e) {
    e.preventDefault();
    if (state.saving) return;
    var title = els.title.value.trim();
    if (!title) { note('업무 제목을 입력해 주세요.', true); els.title.focus(); return; }
    state.saving = true;
    els.submit.disabled = true;
    els.submit.textContent = '등록 중…';
    request('/api/tasks', {
      method: 'POST',
      body: JSON.stringify({
        title: title,
        description: els.desc.value.trim(),
        assignee: els.assignee.value,
        priority: els.priority.value
      })
    }).then(function (d) {
      state.saving = false;
      els.submit.disabled = false;
      els.submit.textContent = '업무지시 등록';
      els.title.value = '';
      els.desc.value = '';
      els.title.focus();
      return load().then(function () { note('업무지시를 등록했습니다.'); });
    }).catch(function (err) {
      state.saving = false;
      els.submit.disabled = false;
      els.submit.textContent = '업무지시 등록';
      note('등록하지 못했습니다. ' + ((err && err.message) || ''), true);
    });
  }

  function onListChange(e) {
    var t = e.target;
    var act = t && t.getAttribute && t.getAttribute('data-tk-act');
    if (act !== 'status' && act !== 'assignee') return;
    var card = t.closest ? t.closest('.tk-card') : null;
    if (!card) return;
    var id = card.getAttribute('data-id');
    var val = t.value;
    var patch = {};
    patch[act] = val;
    t.disabled = true;
    request('/api/tasks/' + encodeURIComponent(id), { method: 'PATCH', body: JSON.stringify(patch) })
      .then(function (d) {
        replaceTask(d.task);
        render();
        note(act === 'status' ? '상태를 "' + STATUS_LABELS[val] + '"(으)로 바꿨습니다.' : '담당을 바꿨습니다.');
      })
      .catch(function (err) {
        render();
        note('저장하지 못했습니다. ' + ((err && err.message) || ''), true);
      });
  }

  function onListClick(e) {
    var btn = e.target && e.target.closest ? e.target.closest('[data-tk-act]') : null;
    if (!btn) return;
    var act = btn.getAttribute('data-tk-act');
    if (act !== 'delete' && act !== 'save-note') return;
    var card = btn.closest('.tk-card');
    if (!card) return;
    var id = card.getAttribute('data-id');

    if (act === 'delete') {
      if (!window.confirm('이 업무지시를 삭제할까요?\n되돌릴 수 없습니다.')) return;
      request('/api/tasks/' + encodeURIComponent(id), { method: 'DELETE' }).then(function () {
        state.tasks = state.tasks.filter(function (t) { return String(t.id) !== String(id); });
        render();
        note('업무지시를 삭제했습니다.');
      }).catch(function (err) {
        note('삭제하지 못했습니다. ' + ((err && err.message) || ''), true);
      });
      return;
    }

    var ta = card.querySelector('[data-tk-act="note"]');
    var val = ta ? ta.value : '';
    btn.disabled = true;
    btn.textContent = '저장 중…';
    request('/api/tasks/' + encodeURIComponent(id), { method: 'PATCH', body: JSON.stringify({ result_note: val }) })
      .then(function (d) {
        replaceTask(d.task);
        render();
        note('결과 메모를 저장했습니다.');
      })
      .catch(function (err) {
        btn.disabled = false;
        btn.textContent = '결과 저장';
        note('저장하지 못했습니다. ' + ((err && err.message) || ''), true);
      });
  }

  function onConnect() {
    var v = els.connectKey.value.trim();
    if (!v) { els.connectErr.textContent = '비밀번호를 입력하세요.'; return; }
    els.connectErr.textContent = '확인 중…';
    els.connectBtn.disabled = true;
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
      els.connectBtn.disabled = false;
      if (!out.ok) {
        els.connectErr.textContent = out.status === 401 ? '비밀번호가 맞지 않습니다.' : '연결할 수 없습니다.';
        return;
      }
      setKey(v);
      els.connectKey.value = '';
      state.showConnect = false;
      state.connectMsg = '';
      load();
    }).catch(function () {
      els.connectBtn.disabled = false;
      els.connectErr.textContent = '연결할 수 없습니다. 잠시 후 다시 시도하세요.';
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
    els.backdrop.hidden = false;
    document.documentElement.style.overflow = 'hidden';
    document.addEventListener('keydown', onKeyDown);
    setTimeout(function () { try { els.title.focus(); } catch (e) { /* ignore */ } }, 60);
    note('');
    load();
  }

  function close() {
    if (!els.backdrop) return;
    els.backdrop.hidden = true;
    document.removeEventListener('keydown', onKeyDown);
    document.documentElement.style.overflow = state.prevOverflow || '';
  }

  document.addEventListener('click', function (e) {
    var t = e.target && e.target.closest ? e.target.closest('[data-tasks-open]') : null;
    if (!t) return;
    e.preventDefault();
    open();
  });

  window.KusariTasks = { open: open, close: close, reload: load };
})();
