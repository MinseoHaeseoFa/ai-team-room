/**
 * 코랩스페이스 (Co-Lab Space) 2.5D 무대 — 김실장 비서실장 중앙 총괄석
 *   이름: '함께 일하다(Collaborate)' + '실험실(Lab)'
 *
 * 미니어처 사무실 사진(office-sylvanian.webp) 한 장을 무대로 삼아,
 * 그 위에 캐릭터 이름표·상태 점·두 부서 현판·실시간 벽시계·라운지 핫스팟을
 * 같은 좌표계(이미지 %)로 얹습니다. Three.js 없이 DOM/CSS 만 씁니다.
 *
 *   [비서실 현판]  ｜ 꼬붕이 · 똑순이 ｜ **김실장(중앙)** ｜ 곰곰이(팀장) · 제민이 ｜ [폴리코드팀 현판]
 *   (껄렁이 · 댕댕이 팀원은 무대 캐릭터 없이 폴리코드팀 현황판 명단·상태에 표시)
 *                                  (앞쪽 중앙)  회의·휴게공간(찻상·라운지)
 *
 * 이 파일은 '그리는 일' 만 합니다. 회의실 데이터·상태 판단은 office.js 가 하고,
 * applyData() 로 상태(작업 중/대기/휴가 중)와 두 현황판 내용을 받아 화면에 반영합니다.
 *
 * 시점·확대·기울임은 전부 CSS transform 하나로 처리합니다.
 *   이미지 좌표(px) → 화면 좌표 = view.tx + view.s * base * imgX
 */

const IMG = {
  w: 1536,
  h: 1024,
  src: './office-sylvanian.webp',
  srcSmall: './office-sylvanian-1280.webp',
  alt: '코랩스페이스 (Co-Lab Space) — 가운데 김실장 비서실장 총괄석, 왼쪽 비서실(꼬붕이·똑순이), 오른쪽 폴리코드팀(곰곰이·제민이), 앞쪽 회의·휴게공간',
};

/** 캐릭터 — key 는 office.js 의 PEOPLE 과 맞춥니다. 좌표는 이미지 대비 비율. */
const PEOPLE = [
  { key: 'kkobung',  name: '꼬붕이',   box: [0.019, 0.444, 0.131, 0.334], anchor: [0.0795, 0.446] },
  { key: 'ttoksuni', name: '똑순이',   box: [0.180, 0.386, 0.116, 0.300], anchor: [0.2365, 0.389] },
  { key: 'kim',      name: '김실장',   box: [0.428, 0.293, 0.136, 0.352], anchor: [0.4965, 0.296] },
  { key: 'gomgomi',  name: '곰곰이',   box: [0.673, 0.376, 0.096, 0.270], anchor: [0.7215, 0.379] },
  { key: 'jaemin',   name: '제민이',   box: [0.824, 0.425, 0.133, 0.281], anchor: [0.8905, 0.428] },
];

/** 부서 현판 — 벽면 상단, 벽시계와 같은 높이에 나란히. */
const SIGNS = [
  {
    key: 'secretariat', name: '비서실', sub: '실시간 현황판',
    x: 0.1400, y: 0.1930, icon: 'folder',
    label: '비서실 현황판 열기',
  },
  {
    key: 'poly', name: '폴리코드팀', sub: '실시간 현황판',
    x: 0.7920, y: 0.1930, icon: 'code',
    label: '폴리코드팀 현황판 열기',
  },
];

/** 벽시계 — 사진 속 원형 시계(중심 740,194.5 / 지름 111px)에 정확히 겹칩니다. */
const CLOCK = { x: 740 / IMG.w, y: 194.5 / IMG.h, size: 111 / IMG.w };

/** 앞쪽 중앙 회의·휴게공간 (찻상 + 라운지) */
const LOUNGE = { box: [0.286, 0.752, 0.330, 0.238], anchor: [0.468, 0.748] };

/** 시점 프리셋 — 이미지 안에서 화면에 담고 싶은 사각형(비율). */
const VIEWS = {
  all: null,
  kim: { rect: [0.340, 0.195, 0.320, 0.620], min: 1.3 },
  secretariat: { rect: [0.004, 0.308, 0.312, 0.552], min: 1.2 },
  poly: { rect: [0.648, 0.308, 0.352, 0.552], min: 1.2 },
  common: { rect: [0.255, 0.585, 0.500, 0.415], min: 1.2 },
};

const MAX_TILT_Y = 9;   // 좌우 기울임 최대 ±9도
const MAX_TILT_X = 8;   // 앞뒤 기울임 최대 ±8도
const TILT_RANGE = 240; // 이만큼 끌면 최대 기울기

/* ------------------------------------------------------------------ */
/* 작은 도우미                                                         */
/* ------------------------------------------------------------------ */

function el(tag, cls) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  return n;
}
function clamp(v, a, b) { return v < a ? a : (v > b ? b : v); }
function easeOut(t) { return 1 - Math.pow(1 - t, 3); }

function iconSvg(kind) {
  if (kind === 'code') {
    return '<svg viewBox="0 0 24 24" fill="none" stroke="#7a4f28" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<rect x="2.6" y="4.4" width="18.8" height="12.4" rx="2.2"/>' +
      '<path d="M8.6 20h6.8M12 16.8V20"/>' +
      '<path d="M9.6 8.6 7.4 10.6l2.2 2M14.4 8.6l2.2 2-2.2 2"/></svg>';
  }
  return '<svg viewBox="0 0 24 24" fill="none" stroke="#7a4f28" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<path d="M6.4 3.4h7.2l4 4v13.2H6.4z"/>' +
    '<path d="M13.6 3.4v4h4"/>' +
    '<path d="M9.2 12.2h5.6M9.2 15.2h5.6M9.2 18.2h3.6"/></svg>';
}

function clockMarkup() {
  return '<svg viewBox="0 0 100 100" aria-hidden="true" focusable="false">' +
    '<g class="sy-hands">' +
    '<line class="sy-hand-h" x1="50" y1="54.5" x2="50" y2="31"/>' +
    '<line class="sy-hand-m" x1="50" y1="56.5" x2="50" y2="21.5"/>' +
    '<line class="sy-hand-s" x1="50" y1="59" x2="50" y2="17"/>' +
    '<circle class="sy-pin" cx="50" cy="50" r="3.1"/>' +
    '<circle class="sy-pin2" cx="50" cy="50" r="1.15"/>' +
    '</g></svg>';
}

/* 한국 시간 조각 */
function kstParts(date) {
  try {
    const fmt = new Intl.DateTimeFormat('ko-KR', {
      timeZone: 'Asia/Seoul',
      hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
    });
    const o = {};
    fmt.formatToParts(date).forEach(function (p) { o[p.type] = p.value; });
    return {
      h: Number(o.hour) % 24,
      m: Number(o.minute),
      s: Number(o.second),
      text: o.hour + ':' + o.minute + ':' + o.second,
    };
  } catch (e) {
    return { h: date.getHours(), m: date.getMinutes(), s: date.getSeconds(), text: '' };
  }
}

/* ------------------------------------------------------------------ */
/* 무대                                                                */
/* ------------------------------------------------------------------ */

export function createOffice(mount, options) {
  const opts = options || {};
  const pickHandler = typeof opts.onPick === 'function' ? opts.onPick : function () {};
  const bubbleLayer = opts.bubbleLayer || document.body;

  mount.textContent = '';
  mount.classList.add('sy-stage');

  /* ---------- 층 ---------- */
  const bg = el('div', 'sy-bg');
  bg.style.backgroundImage = 'url("' + IMG.src + '")';
  mount.appendChild(bg);

  const arena = el('div', 'sy-arena');
  const world = el('div', 'sy-world');
  const tiltBox = el('div', 'sy-tilt');
  world.appendChild(tiltBox);
  arena.appendChild(world);
  mount.appendChild(arena);

  const plate = document.createElement('img');
  plate.className = 'sy-plate';
  plate.alt = IMG.alt;
  plate.decoding = 'async';
  plate.draggable = false;
  plate.srcset = IMG.srcSmall + ' 1280w, ' + IMG.src + ' 1536w';
  plate.sizes = '100vw';
  plate.addEventListener('load', function () { plate.classList.add('is-ready'); });
  plate.addEventListener('error', function () {
    const n = document.getElementById('noimg');
    if (n) n.classList.add('show');
  });
  plate.src = IMG.src;
  if (plate.complete && plate.naturalWidth) plate.classList.add('is-ready');
  tiltBox.appendChild(plate);

  const shade = el('div', 'sy-shade');
  shade.setAttribute('aria-hidden', 'true');
  tiltBox.appendChild(shade);

  /* ---------- 벽시계 ---------- */
  const clock = el('div', 'sy-clock');
  clock.style.left = (CLOCK.x * 100).toFixed(4) + '%';
  clock.style.top = (CLOCK.y * 100).toFixed(4) + '%';
  clock.style.width = (CLOCK.size * 100).toFixed(4) + '%';
  clock.setAttribute('role', 'img');
  clock.setAttribute('aria-label', '한국 시간 실시간 벽시계');
  clock.innerHTML = clockMarkup();
  tiltBox.appendChild(clock);

  const handH = clock.querySelector('.sy-hand-h');
  const handM = clock.querySelector('.sy-hand-m');
  const handS = clock.querySelector('.sy-hand-s');

  function tickClock() {
    const t = kstParts(new Date());
    const sec = t.s;
    const min = t.m + sec / 60;
    const hr = (t.h % 12) + min / 60;
    handS.setAttribute('transform', 'rotate(' + (sec * 6).toFixed(2) + ' 50 50)');
    handM.setAttribute('transform', 'rotate(' + (min * 6).toFixed(2) + ' 50 50)');
    handH.setAttribute('transform', 'rotate(' + (hr * 30).toFixed(2) + ' 50 50)');
    clock.setAttribute('aria-label', '한국 시간 실시간 벽시계 ' + (t.text || ''));
  }
  tickClock();
  const clockTimer = setInterval(tickClock, 1000);

  /* ---------- 부서 현판 ---------- */
  const signEls = {};
  SIGNS.forEach(function (s) {
    const b = el('button', 'sy-sign');
    b.type = 'button';
    b.style.left = (s.x * 100).toFixed(4) + '%';
    b.style.top = (s.y * 100).toFixed(4) + '%';
    b.setAttribute('data-sign', s.key);
    b.setAttribute('aria-label', s.label);

    const board = el('span', 'sy-sign-board');
    const face = el('span', 'sy-sign-face');
    const ico = el('span', 'sy-sign-ico');
    ico.innerHTML = iconSvg(s.icon);
    const txt = el('span', 'sy-sign-txt');
    const nm = el('span', 'sy-sign-nm');
    nm.textContent = s.name;
    const sub = el('span', 'sy-sign-sub');
    sub.textContent = s.sub;
    txt.appendChild(nm);
    txt.appendChild(sub);
    face.appendChild(ico);
    face.appendChild(txt);
    board.appendChild(face);
    const tip = el('span', 'sy-sign-tip');
    tip.textContent = '현황판 열기 →';
    b.appendChild(board);
    b.appendChild(tip);

    b.addEventListener('click', function (e) {
      e.preventDefault();
      pickHandler('board', s.key);
    });

    tiltBox.appendChild(b);
    signEls[s.key] = b;
  });

  /* ---------- 캐릭터 클릭 영역 ---------- */
  const hitEls = {};
  PEOPLE.forEach(function (p) {
    const b = el('button', 'sy-hit');
    b.type = 'button';
    b.style.left = (p.box[0] * 100).toFixed(3) + '%';
    b.style.top = (p.box[1] * 100).toFixed(3) + '%';
    b.style.width = (p.box[2] * 100).toFixed(3) + '%';
    b.style.height = (p.box[3] * 100).toFixed(3) + '%';
    b.setAttribute('data-person', p.key);
    b.setAttribute('aria-label', p.name + ' 정보 보기');
    b.addEventListener('click', function (e) {
      e.preventDefault();
      pickHandler('person', p.key);
    });
    tiltBox.appendChild(b);
    hitEls[p.key] = b;
  });

  /* ---------- 회의·휴게공간 클릭 영역 ---------- */
  const loungeHit = el('button', 'sy-hit sy-lounge');
  loungeHit.type = 'button';
  loungeHit.style.left = (LOUNGE.box[0] * 100).toFixed(3) + '%';
  loungeHit.style.top = (LOUNGE.box[1] * 100).toFixed(3) + '%';
  loungeHit.style.width = (LOUNGE.box[2] * 100).toFixed(3) + '%';
  loungeHit.style.height = (LOUNGE.box[3] * 100).toFixed(3) + '%';
  loungeHit.setAttribute('aria-label', '회의·휴게공간 정보 보기');
  loungeHit.addEventListener('click', function (e) {
    e.preventDefault();
    pickHandler('lounge', 'lounge');
  });
  tiltBox.appendChild(loungeHit);

  /* ---------- 화면 고정 이름표 ---------- */
  const labelLayer = el('div', 'sy-labels');
  labelLayer.setAttribute('aria-hidden', 'false');
  mount.appendChild(labelLayer);


  /* 현판이 화면에서 작아졌을 때를 위한 44px 손잡이 (보이지 않음) */
  const signPads = {};
  SIGNS.forEach(function (s) {
    const pad = el('button', 'sy-pad');
    pad.type = 'button';
    pad.tabIndex = -1;
    pad.setAttribute('aria-hidden', 'true');
    pad.style.display = 'none';
    pad.addEventListener('click', function (e) {
      e.preventDefault();
      pickHandler('board', s.key);
    });
    labelLayer.appendChild(pad);
    signPads[s.key] = pad;
  });

  const labels = [];
  PEOPLE.forEach(function (p) {
    const wrap = el('div', 'sy-labelwrap');
    const b = el('button', 'sy-label');
    b.type = 'button';
    b.setAttribute('data-person', p.key);
    const dot = el('span', 'sy-dot');
    dot.setAttribute('aria-hidden', 'true');
    const nm = el('b', 'sy-nm');
    nm.textContent = p.name;
    const st = el('em', 'sy-st');
    st.textContent = '';
    b.appendChild(dot);
    b.appendChild(nm);
    b.appendChild(st);
    b.addEventListener('click', function (e) {
      e.preventDefault();
      pickHandler('person', p.key);
    });
    wrap.appendChild(b);
    labelLayer.appendChild(wrap);
    labels.push({ cfg: p, wrap: wrap, el: b, st: st });
  });
  const loungeLabelWrap = el('div', 'sy-labelwrap');
  const loungeLabel = el('button', 'sy-label sy-label--lounge');
  loungeLabel.type = 'button';
  const lDot = el('span', 'sy-dot');
  lDot.setAttribute('aria-hidden', 'true');
  const lNm = el('b', 'sy-nm');
  lNm.textContent = '☕ 회의·휴게공간';
  loungeLabel.appendChild(lDot);
  loungeLabel.appendChild(lNm);
  loungeLabel.addEventListener('click', function (e) {
    e.preventDefault();
    pickHandler('lounge', 'lounge');
  });
  loungeLabelWrap.appendChild(loungeLabel);
  labelLayer.appendChild(loungeLabelWrap);

  /* ---------- 시점 상태 ---------- */
  let vw = 1, vh = 1;
  let base = 1;                 // 이미지 1px → 화면 px (기본 맞춤)
  const view = { s: 1, tx: 0, ty: 0 };
  let presetName = 'all';
  let tween = null;
  let dirty = true;

  /* 기울임 */
  const tilt = { x: 0, y: 0 };
  const tiltTo = { x: 0, y: 0 };
  let tiltSpring = false;       // 손을 뗀 뒤 0으로 복귀

  function layoutBase() {
    const vwNow = window.innerWidth || 1;
    const vhNow = window.innerHeight || 1;
    vw = vwNow; vh = vhNow;
    const contain = Math.min(vw / IMG.w, vh / IMG.h);
    const cover = Math.max(vw / IMG.w, vh / IMG.h);
    // 세로로 긴 화면에서도 좌우 가장자리(꼬붕이·제민이)가 잘리지 않게 3%까지만 채웁니다.
    base = Math.min(cover, contain * 1.06);
    const bw = IMG.w * base;
    const bh = IMG.h * base;
    world.style.width = bw.toFixed(2) + 'px';
    world.style.height = bh.toFixed(2) + 'px';
    world.style.fontSize = (bw / 100).toFixed(4) + 'px'; // 1em = 이미지 폭 1%
  }

  function clampView(v) {
    const w = v.s * base * IMG.w;
    const h = v.s * base * IMG.h;
    if (w <= vw) v.tx = (vw - w) / 2;
    else v.tx = clamp(v.tx, vw - w, 0);
    if (h <= vh) v.ty = (vh - h) / 2;
    else v.ty = clamp(v.ty, vh - h, 0);
    return v;
  }

  function currentBaseView() {
    const v = { s: 1, tx: 0, ty: 0 };
    return clampView(v);
  }

  function viewFor(name) {
    const cfg = VIEWS[name];
    if (!cfg || !cfg.rect) return currentBaseView();
    const r = cfg.rect;
    const k = Math.min(vw / (r[2] * IMG.w), vh / (r[3] * IMG.h)) * 0.98;
    let s = k / base;
    s = clamp(s, cfg.min || 1.15, 2.1);
    const cx = (r[0] + r[2] / 2) * IMG.w;
    const cy = (r[1] + r[3] / 2) * IMG.h;
    const v = { s: s, tx: vw / 2 - s * base * cx, ty: vh / 2 - s * base * cy };
    return clampView(v);
  }

  function setView(name, instant) {
    const key = VIEWS[name] ? name : 'all';
    presetName = key;
    const target = viewFor(key);
    if (instant) {
      view.s = target.s; view.tx = target.tx; view.ty = target.ty;
      tween = null;
      dirty = true;
    } else {
      tween = {
        t0: performance.now(),
        dur: 780,
        from: { s: view.s, tx: view.tx, ty: view.ty },
        to: { s: target.s, tx: target.tx, ty: target.ty },
      };
    }
    return key;
  }

  /* ---------- 화면 반영 ---------- */
  function applyTransform() {
    world.style.transform = 'translate3d(' + view.tx.toFixed(2) + 'px,' + view.ty.toFixed(2) + 'px,0) scale(' + view.s.toFixed(5) + ')';
    tiltBox.style.transform = 'rotateX(' + tilt.x.toFixed(2) + 'deg) rotateY(' + tilt.y.toFixed(2) + 'deg)';
    const bgx = (-tilt.y * 1.6).toFixed(2);
    const bgy = (tilt.x * 1.2).toFixed(2);
    bg.style.setProperty('--bgx', bgx + 'px');
    bg.style.setProperty('--bgy', bgy + 'px');
    updateLabels();
  }

  function projectPoint(fx, fy) {
    const k = view.s * base;           // 이미지 px → 화면 px
    return { x: view.tx + k * IMG.w * fx, y: view.ty + k * IMG.h * fy };
  }

  function updateLabels() {
    const k = view.s * base;
    const compact = k * IMG.w < 780;
    /* 현판 글자는 무대 확대·화면 크기와 무관하게 화면에서 같은 크기로 보이게 합니다.
       (무대는 view.s 로 확대되므로 화면 목표 px 을 view.s 로 나눠 넣습니다) */
    const signFont = clamp(vw * 0.03, 11.5, 15.5);
    const signRects = [];
    SIGNS.forEach(function (s) {
      const e = signEls[s.key];
      if (!e) return;
      e.style.fontSize = (signFont / view.s).toFixed(3) + 'px';
      const r = e.getBoundingClientRect();
      if (r.width && r.bottom > 0 && r.top < vh) {
        signRects.push({ x: r.left, y: r.top, w: r.width, h: r.height });
      }
    });
    const placed = [];
    labels.forEach(function (l) {
      const p = projectPoint(l.cfg.anchor[0], l.cfg.anchor[1]);
      const inside = p.x > -80 && p.x < vw + 80 && p.y > -40 && p.y < vh + 60;
      l.wrap.style.display = inside ? '' : 'none';
      if (!inside) return;
      if (compact !== l.el.classList.contains('is-compact')) l.el.classList.toggle('is-compact', compact);
      const w = l.el.offsetWidth || 60;
      const half = w / 2 + 6;
      const lx = clamp(p.x, half, vw - half);
      let ly = p.y - 4;
      // 이름표끼리 겹치면 한 칸씩 위로 올립니다 (좁은 화면 대응)
      // 좁은 화면에서는 벽 현판과 겹치지 않게 현판 위로도 비켜 줍니다.
      for (let guard = 0; guard < 4; guard++) {
        const underSign = signRects.filter(function (q) {
          return lx + w / 2 > q.x - 6 && lx - w / 2 < q.x + q.w + 6 && ly > q.y - 2 && ly - 34 < q.y + q.h;
        })[0];
        if (underSign) { ly = underSign.y - 6; continue; }
        const hit = placed.filter(function (q) {
          return Math.abs(q.x - lx) < (q.w + w) / 2 + 2 && Math.abs(q.y - ly) < 34;
        })[0];
        if (!hit) break;
        ly = hit.y - 34;
      }
      placed.push({ x: lx, y: ly, w: w });
      l.wrap.style.transform = 'translate3d(' + lx.toFixed(1) + 'px,' + ly.toFixed(1) + 'px,0)';
    });
    const lp = projectPoint(LOUNGE.anchor[0], LOUNGE.anchor[1]);
    const lInside = lp.x > -80 && lp.x < vw + 80 && lp.y > -40 && lp.y < vh + 60;
    loungeLabelWrap.style.display = lInside ? '' : 'none';
    if (lInside) {
      const lhalf = (loungeLabel.offsetWidth || 120) / 2 + 6;
      const lx2 = clamp(lp.x, lhalf, vw - lhalf);
      loungeLabelWrap.style.transform = 'translate3d(' + lx2.toFixed(1) + 'px,' + lp.y.toFixed(1) + 'px,0)';
      loungeLabel.classList.toggle('is-compact', compact);
    }
    SIGNS.forEach(function (s) {
      const el2 = signEls[s.key];
      const pad = signPads[s.key];
      if (!el2 || !pad) return;
      const r = el2.getBoundingClientRect();
      const small = r.height < 44 || r.width < 44;
      const shown = r.bottom > 0 && r.top < vh && r.right > 0 && r.left < vw;
      if (!small || !shown) {
        if (pad.style.display !== 'none') pad.style.display = 'none';
        return;
      }
      const w = Math.max(44, r.width);
      const h = Math.max(44, r.height);
      pad.style.display = 'block';
      pad.style.width = w.toFixed(1) + 'px';
      pad.style.height = h.toFixed(1) + 'px';
      pad.style.transform = 'translate3d(' + (r.left + r.width / 2).toFixed(1) + 'px,' + (r.top + r.height / 2).toFixed(1) + 'px,0) translate(-50%,-50%)';
    });
  }

  /* ---------- 상태 반영 ---------- */
  let statuses = {};
  let selected = null;

  const SHORT_STATUS = { active: '작업 중', recent: '최근 활동', idle: '대기', vacation: '휴가 중', hiring: '채용 중' };

  function applyData(data) {
    const d = data || {};
    statuses = d.statuses || {};
    labels.forEach(function (l) {
      const st = statuses[l.cfg.key] || { code: 'idle', label: '대기' };
      let code = st.code || 'idle';
      let text = SHORT_STATUS[code] || st.label || '대기';
      if (!d.connected && code !== 'vacation') { code = 'idle'; text = '연결 전'; }
      l.el.setAttribute('data-code', code);
      l.st.textContent = text;
      l.el.title = l.cfg.name + ' · ' + text;
    });
    dirty = true;
  }

  function setSelection(kind, key) {
    selected = kind && key ? { kind: kind, key: key } : null;
    Object.keys(hitEls).forEach(function (k) {
      hitEls[k].classList.toggle('is-sel', !!selected && kind === 'person' && k === key);
    });
    loungeHit.classList.toggle('is-sel', !!selected && kind === 'lounge');
    labels.forEach(function (l) {
      l.el.classList.toggle('is-sel', !!selected && kind === 'person' && l.cfg.key === key);
    });
    loungeLabel.classList.toggle('is-sel', !!selected && kind === 'lounge');
    Object.keys(signEls).forEach(function (k) {
      signEls[k].classList.toggle('is-sel', !!selected && kind === 'board' && k === key);
    });
  }

  /* ---------- 말풍선 ---------- */
  let bubbleEl = null, bubbleKey = null, bubbleUntil = 0, bubbleHalf = 120;

  function anchorRect(key) {
    if (key === 'lounge' || key === 'meeting') return loungeLabel.getBoundingClientRect();
    if (key === 'secretariat' || key === 'poly') {
      const s = signEls[key];
      if (s) return s.getBoundingClientRect();
    }
    const l = labels.filter(function (x) { return x.cfg.key === key; })[0];
    if (l) return l.el.getBoundingClientRect();
    return null;
  }

  function projectKey(key) {
    const r = anchorRect(key);
    if (!r) return { x: vw / 2, y: vh / 2, visible: false };
    return {
      x: r.left + r.width / 2,
      y: r.top,
      visible: r.bottom > 0 && r.top < vh && r.right > 0 && r.left < vw,
    };
  }

  function bubbleTitle(key) {
    if (key === 'secretariat') return '비서실 현황판';
    if (key === 'poly') return '폴리코드팀 현황판';
    if (key === 'lounge' || key === 'meeting') return '회의·휴게공간';
    const p = PEOPLE.filter(function (x) { return x.key === key; })[0];
    return p ? p.name : '';
  }

  function say(key, text, ms) {
    if (!text) return;
    if (!bubbleEl) {
      bubbleEl = el('div', 'bubble');
      bubbleLayer.appendChild(bubbleEl);
    }
    bubbleEl.textContent = '';
    const b = el('b');
    b.textContent = bubbleTitle(key);
    const sp = el('span');
    sp.textContent = text;
    bubbleEl.appendChild(b);
    bubbleEl.appendChild(sp);
    bubbleEl.classList.add('show');
    bubbleKey = key;
    bubbleUntil = performance.now() + (ms || 5200);
    bubbleHalf = Math.min(260, bubbleEl.offsetWidth || 240) / 2;
    dirty = true;
  }

  function hideBubble() {
    if (bubbleEl) bubbleEl.classList.remove('show');
    bubbleKey = null;
  }

  function placeBubble() {
    if (!bubbleEl || !bubbleKey) return;
    if (performance.now() > bubbleUntil) { hideBubble(); return; }
    const p = projectKey(bubbleKey);
    if (!p.visible) { bubbleEl.style.visibility = 'hidden'; return; }
    bubbleEl.style.visibility = 'visible';
    const x = Math.max(bubbleHalf + 8, Math.min(vw - bubbleHalf - 8, p.x));
    bubbleEl.style.left = x + 'px';
    bubbleEl.style.top = (p.y - 10) + 'px';
  }

  /* ---------- 포인터: 기울임 · 확대 · 이동 ---------- */
  const pointers = new Map();
  let drag = null;
  let pinch = null;
  let suppressClick = false;

  function localPoint(e) {
    const r = arena.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  }

  function zoomAt(factor, cx, cy) {
    const s0 = view.s;
    const s1 = clamp(s0 * factor, 1, 2.6);
    if (Math.abs(s1 - s0) < 0.0005) return;
    view.tx = cx - (cx - view.tx) * (s1 / s0);
    view.ty = cy - (cy - view.ty) * (s1 / s0);
    view.s = s1;
    clampView(view);
    presetName = '';
    syncPresetButtons('');
    dirty = true;
  }

  arena.addEventListener('pointerdown', function (e) {
    pointers.set(e.pointerId, localPoint(e));
    if (pointers.size === 1) {
      tween = null;
      const pt = localPoint(e);
      drag = { id: e.pointerId, x0: pt.x, y0: pt.y, t0: performance.now(), used: 0 };
      tiltSpring = false;
      if (e.pointerType === 'touch') mount.classList.add('is-grabbing');
    } else if (pointers.size === 2) {
      const pts = Array.from(pointers.values());
      pinch = {
        d0: Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y),
        s0: view.s,
        mid: { x: (pts[0].x + pts[1].x) / 2, y: (pts[0].y + pts[1].y) / 2 },
        tx0: view.tx,
        ty0: view.ty,
      };
      drag = null;
      suppressClick = true;
    }
  });

  arena.addEventListener('pointermove', function (e) {
    if (!pointers.has(e.pointerId)) return;
    pointers.set(e.pointerId, localPoint(e));

    if (pinch && pointers.size >= 2) {
      const pts = Array.from(pointers.values());
      const d = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) || 1;
      const mid = { x: (pts[0].x + pts[1].x) / 2, y: (pts[0].y + pts[1].y) / 2 };
      const s1 = clamp(pinch.s0 * (d / pinch.d0), 1, 2.6);
      const ratio = s1 / pinch.s0;
      view.s = s1;
      view.tx = mid.x - ratio * (pinch.mid.x - pinch.tx0);
      view.ty = mid.y - ratio * (pinch.mid.y - pinch.ty0);
      clampView(view);
      presetName = '';
      syncPresetButtons('');
      dirty = true;
      return;
    }

    if (!drag || drag.id !== e.pointerId) return;
    const p = localPoint(e);
    const dx = p.x - drag.x0;
    const dy = p.y - drag.y0;
    drag.used = Math.max(drag.used, Math.hypot(dx, dy));
    tiltTo.y = clamp(dx / TILT_RANGE * MAX_TILT_Y, -MAX_TILT_Y, MAX_TILT_Y);
    tiltTo.x = clamp(-dy / TILT_RANGE * MAX_TILT_X, -MAX_TILT_X, MAX_TILT_X);
  });

  function endPointer(e) {
    pointers.delete(e.pointerId);
    if (pointers.size < 2) pinch = null;
    if (drag && drag.id === e.pointerId) {
      const swift = performance.now() - drag.t0 < 700;
      if (drag.used > 8) suppressClick = true;
      drag = null;
      tiltSpring = true;
      mount.classList.remove('is-grabbing');
      if (!swift) suppressClick = true;
    }
    if (pointers.size === 0) {
      tiltSpring = true;
      setTimeout(function () { suppressClick = false; }, 60);
    }
  }
  arena.addEventListener('pointerup', endPointer);
  arena.addEventListener('pointercancel', endPointer);
  arena.addEventListener('pointerleave', function (e) {
    if (e.pointerType === 'mouse' && !drag) {
      tiltTo.x = 0; tiltTo.y = 0;
    }
  });

  // 드래그로 끝난 제스처는 클릭으로 새지 않게 합니다.
  arena.addEventListener('click', function (e) {
    if (suppressClick) {
      e.preventDefault();
      e.stopPropagation();
      suppressClick = false;
    }
  }, true);

  arena.addEventListener('wheel', function (e) {
    e.preventDefault();
    const p = localPoint(e);
    const unit = e.deltaMode === 1 ? 16 : (e.deltaMode === 2 ? vh : 1);
    const factor = Math.exp(-e.deltaY * unit * 0.0016);
    zoomAt(factor, p.x, p.y);
  }, { passive: false });

  // 컨텍스트 메뉴·더블탭 확대 방지
  arena.addEventListener('contextmenu', function (e) { e.preventDefault(); });
  arena.addEventListener('dblclick', function (e) {
    if (e.target && e.target.closest && e.target.closest('button')) return;
    setView('all');
  });

  /* ---------- 프리셋 버튼 ---------- */
  function syncPresetButtons(name) {
    const btns = document.querySelectorAll('#presets button');
    Array.prototype.forEach.call(btns, function (b) {
      b.setAttribute('aria-pressed', b.getAttribute('data-view') === name ? 'true' : 'false');
    });
  }

  /* ---------- 루프 ---------- */
  let lastT = 0;
  function frame(now) {
    const dt = lastT ? Math.min(64, now - lastT) : 16;
    lastT = now;

    if (tween) {
      const k = clamp((now - tween.t0) / tween.dur, 0, 1);
      const e = easeOut(k);
      view.s = tween.from.s + (tween.to.s - tween.from.s) * e;
      view.tx = tween.from.tx + (tween.to.tx - tween.from.tx) * e;
      view.ty = tween.from.ty + (tween.to.ty - tween.from.ty) * e;
      if (k >= 1) { tween = null; clampView(view); }
      dirty = true;
    }

    const ease = 1 - Math.pow(0.001, dt / 320);
    if (tiltSpring) {
      tiltTo.x = 0; tiltTo.y = 0;
      tilt.x += (0 - tilt.x) * (1 - Math.pow(0.001, dt / 260));
      tilt.y += (0 - tilt.y) * (1 - Math.pow(0.001, dt / 260));
      if (Math.abs(tilt.x) < 0.02 && Math.abs(tilt.y) < 0.02) {
        tilt.x = 0; tilt.y = 0; tiltSpring = false;
      }
      dirty = true;
    } else {
      const nx = tilt.x + (tiltTo.x - tilt.x) * ease;
      const ny = tilt.y + (tiltTo.y - tilt.y) * ease;
      if (Math.abs(nx - tilt.x) > 0.004 || Math.abs(ny - tilt.y) > 0.004) {
        tilt.x = nx; tilt.y = ny; dirty = true;
      }
    }

    if (dirty) {
      dirty = false;
      applyTransform();
    }
    if (bubbleEl && bubbleKey) placeBubble();
    requestAnimationFrame(frame);
  }

  /* ---------- 크기 변화 ---------- */
  function resize() {
    layoutBase();
    if (presetName) {
      const v = viewFor(presetName);
      view.s = v.s; view.tx = v.tx; view.ty = v.ty;
      tween = null;
    } else {
      clampView(view);
    }
    dirty = true;
  }

  window.addEventListener('resize', resize);
  window.addEventListener('orientationchange', resize);

  /* ---------- 시작 ---------- */
  layoutBase();
  const first = currentBaseView();
  view.s = first.s; view.tx = first.tx; view.ty = first.ty;
  clampView(view);
  applyTransform();
  syncPresetButtons('all');
  requestAnimationFrame(frame);

  return {
    setView: setView,
    applyData: applyData,
    setSelection: setSelection,
    say: say,
    hideBubble: hideBubble,
    projectKey: projectKey,
    resize: resize,
    stop: function () { clearInterval(clockTimer); },
    appearance: function (key) {
      const p = PEOPLE.filter(function (x) { return x.key === key; })[0];
      return p ? { name: p.name } : null;
    },
  };
}
