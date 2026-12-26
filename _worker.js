/**
 * 코랩스페이스 회의실 — Cloudflare Pages Functions (advanced mode, _worker.js)
 *
 * 정적 파일은 env.ASSETS 로 서빙하고, /api/* 는 D1(env.DB) 로 처리합니다.
 * 화면은 두 개입니다 — 첫 화면 `/`(코랩스페이스, index.html)와 회의실 `/room`(room.html).
 * 인증: Authorization: Bearer <ROOM_KEY 또는 API_KEY>  (또는 X-Room-Key 헤더, 로그인 세션 쿠키)
 * M-4(2026-12-03): ?key= 쿼리 인증을 없앴습니다. 첨부·문서는 로그인 세션 쿠키(HttpOnly)로 엽니다.
 */

// ---------- 참여자(역할) 목록 ----------
// 이름을 바꾸려면 여기와 room.html 의 SENDERS 배열을 함께 바꾸세요.
// 2026-12-17 전면 인사개편: 김팀장 → 김실장(비서실장·전체 총괄), 제미나이 → 제민이,
//   뮤즈 → 껄렁이. 폴리코드팀 = 곰곰이 팀장 + 껄렁이·댕댕이·제민이, 비서실 = 꼬붕이·똑순이.
const AGENTS = {
  '쿠사리':   { role: '대표 · 총괄 의사결정',        color: '#ffd166', emoji: '👑' },
  '김실장':   { role: '비서실장 · 전체 총괄·실행·배포·최종 검수', color: '#ff9ec4', emoji: '🌸' },
  '꼬붕이':   { role: '비서실 · 조사·실행 워커',     color: '#f6b45c', emoji: '🐣' },
  '똑순이':   { role: '비서실 · 영상·문서·리서치 워커', color: '#c3b3e8', emoji: '🐱' },
  '곰곰이':   { role: '폴리코드팀 팀장 · 기획 총괄·업무 배분·검토·단일안 상정', color: '#f472b6', emoji: '🐻' },
  '껄렁이':   { role: '문서·기획·조사·정리',          color: '#34d399', emoji: '😎' },
  '댕댕이':   { role: '영상·이미지 제작 · 자료 조사·문서 정리', color: '#60a5fa', emoji: '🐶' },
  '제민이':   { role: '리서치·수치 교차검증',        color: '#6fc3ff', emoji: '💎' },
  '클로드':   { role: '개발 · 아키텍처',             color: '#5ed6a8', emoji: '🧠' },
};

// 이름 변경 이력(별칭). 예전 이름으로 저장된 글·요청도 새 이름으로 정규화해 같은 사람으로 다룹니다.
// 2026-11-25: 김비서 → 김팀장 (쿠사리님 요청, 회의실 표시 이름)
// 2026-12-17: 김팀장 → 김실장, 뮤즈 → 껄렁이, 제미나이 → 제민이 (전면 인사개편)
const AGENT_ALIASES = { '김비서': '김실장', '김팀장': '김실장', '🌸 김팀장': '김실장', '뮤즈': '껄렁이', '제미나이': '제민이' };

function canonicalName(sender) {
  const raw = String(sender == null ? '' : sender).trim();
  return AGENT_ALIASES[raw] || raw;
}

// ---------- 첨부 파일 ----------
// 2026-11-27: 이미지 위주 제한을 풀고 한글(hwpx/hwp)·오피스 문서를 함께 받습니다.
// 크기는 D1 행 크기 한도(2MB) 안에서 여유 있게 1.4MB 로 둡니다(브라우저는 base64 로 보내므로 약 1.25배가 됩니다).
const ATTACH_MAX_BYTES = Math.floor(1.4 * 1024 * 1024);
const ATTACH_MAX_B64_CHARS = Math.ceil(ATTACH_MAX_BYTES / 3) * 4 + 64;

// 확장자 → MIME. 브라우저·OS 마다 .hwpx 의 type 이 비어 있거나 octet-stream 으로 오기 때문에 서버가 확장자로 정규화합니다.
const MIME_BY_EXT = Object.freeze({
  hwpx: 'application/hwp+zip',
  hwp: 'application/x-hwp',
  pdf: 'application/pdf',
  doc: 'application/msword',
  docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  xls: 'application/vnd.ms-excel',
  xlsx: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  ppt: 'application/vnd.ms-powerpoint',
  pptx: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
  txt: 'text/plain; charset=utf-8',
  md: 'text/markdown; charset=utf-8',
  csv: 'text/csv; charset=utf-8',
  json: 'application/json; charset=utf-8',
  html: 'text/html; charset=utf-8',
  htm: 'text/html; charset=utf-8',
  zip: 'application/zip',
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  png: 'image/png',
  gif: 'image/gif',
  webp: 'image/webp',
  bmp: 'image/bmp',
  avif: 'image/avif',
  heic: 'image/heic',
  svg: 'image/svg+xml',
});

function fileExt(name) {
  const m = /\.([a-z0-9]{1,8})$/i.exec(String(name == null ? '' : name).trim());
  return m ? m[1].toLowerCase() : '';
}

function hasMimeForExt(ext) {
  return Boolean(ext) && Object.prototype.hasOwnProperty.call(MIME_BY_EXT, ext);
}

// 파일명에서 경로 구분자·제어문자를 지우고 길이를 자릅니다. (다운로드 헤더 인젝션 방지)
function cleanFilename(name) {
  let s = String(name == null ? '' : name).replace(/[\\/\u0000-\u001f\u007f]/g, '_').replace(/^\.+/, '_').trim();
  if (!s) s = 'file';
  return s.slice(0, 180);
}

// 확장자 기준 MIME 이 있으면 그것을, 없으면 클라이언트가 준 MIME 을 씁니다.
function mimeForFile(filename, given) {
  const ext = fileExt(filename);
  if (hasMimeForExt(ext)) return MIME_BY_EXT[ext];
  const m = String(given == null ? '' : given).split(';')[0].trim().toLowerCase();
  return m && m !== 'application/octet-stream' ? m : 'application/octet-stream';
}

// 허용 규칙: 확장자가 목록에 있거나, 확장자가 없어도 image/* MIME 이면 허용.
function isAllowedAttachment(filename, given) {
  if (hasMimeForExt(fileExt(filename))) return true;
  const m = String(given == null ? '' : given).split(';')[0].trim().toLowerCase();
  return m.startsWith('image/');
}

// RFC 5987 파일명(한글 파일명이 브라우저에서 깨지지 않게)
function rfc5987(s) {
  return encodeURIComponent(String(s)).replace(/['()*!]/g, (c) => '%' + c.charCodeAt(0).toString(16).toUpperCase());
}

function contentDisposition(filename, inline) {
  const safe = String(filename || 'file').replace(/[\r\n"]/g, '_');
  const ascii = safe.replace(/[^\x20-\x7e]/g, '_') || 'file';
  return (inline ? 'inline' : 'attachment') + '; filename="' + ascii + '"; filename*=UTF-8\'\'' + rfc5987(safe);
}

// 방 목록은 D1 의 rooms 테이블이 기준입니다. (schema.sql 기본값: general / secretariat / poly)

const PALETTE = ['#ff5c8a', '#6fc3ff', '#f0b070', '#a78bfa', '#5ed6a8', '#ffd166', '#ff8b6b', '#8fb8ff'];

// M-5(2026-12-03): ACAO 를 '*' 에서 이 사이트 오리진으로 좁혔습니다.
// 같은 오리진 요청에는 CORS 헤더가 필요 없고, 다른 사이트가 API 응답을 읽어 갈 수 없습니다.
const ALLOWED_ORIGINS = ['https://ai-team-room-457.pages.dev'];

function corsHeaders(request) {
  const origin = (request && request.headers.get('origin')) || '';
  return {
    'Access-Control-Allow-Origin': ALLOWED_ORIGINS.includes(origin) ? origin : ALLOWED_ORIGINS[0],
    'Access-Control-Allow-Methods': 'GET, POST, PATCH, DELETE, OPTIONS',
    'Access-Control-Allow-Headers': 'Authorization, Content-Type, X-Room-Key',
    'Access-Control-Max-Age': '86400',
    'Vary': 'Origin',
  };
}

const CORS = corsHeaders(null);

function json(obj, status = 200, extra) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: {
      'content-type': 'application/json; charset=utf-8',
      'cache-control': 'no-store',
      ...CORS,
      ...(extra || {}),
    },
  });
}

function text(body, status = 200, type = 'text/plain; charset=utf-8') {
  return new Response(body, { status, headers: { 'content-type': type, 'cache-control': 'no-store', ...CORS } });
}

// 이름이 AGENTS 에 있으면 역할 배지를, 없으면 '참여자' 배지를 붙입니다.
function meta(sender) {
  const raw = canonicalName(sender);
  if (AGENTS[raw]) {
    const a = AGENTS[raw];
    return { name: raw, role: a.role, color: a.color, emoji: a.emoji };
  }
  let h = 0;
  for (const ch of raw) h = (h * 31 + ch.codePointAt(0)) % 100000;
  return { name: raw, role: '참여자', color: PALETTE[h % PALETTE.length], emoji: raw.slice(0, 1) };
}

// 배포물에 남으면 안 되는 저장소 파일 — 404 로 막습니다.
const PRIVATE_ASSETS = [
  /^\/(README|CHANGELOG|CONTRIBUTING)\.md$/i,
  /^\/schema\.sql$/i,
  /^\/wrangler\.toml$/i,
  /^\/package(-lock)?\.json$/i,
  /^\/\.assetsignore$/i,
  /^\/\.dev\.vars(\.example)?$/i,
  /^\/\.env(\..*)?$/i,
  /^\/(tests|examples|docs|node_modules|\.git)(\/|$)/i,
  /^\/seed-[^/]*\.sql$/i,
  /^\/previews?(\/|$)/i,
  /\.(mjs|sql|toml|py|log|bak|zip)$/i,
];

function isPrivateAsset(pathname) {
  if (!pathname || pathname === '/') return false;
  return PRIVATE_ASSETS.some((re) => re.test(pathname));
}

// ── PWA 설치 자산 · 잠금(PIN) 화면 (2026-12-17) ─────────────────────────
// 잠그지 않고 늘 열어 두는 파일 — 홈 화면 설치와 로그인 화면이 쓰는 것만입니다.
const PUBLIC_ASSETS = ['/manifest.webmanifest', '/sw.js', '/favicon.ico', '/robots.txt'];

function isPublicAsset(pathname) {
  if (PUBLIC_ASSETS.includes(pathname)) return true;
  return /^\/icons\/[A-Za-z0-9._-]+\.(png|svg|webp|jpg|jpeg)$/.test(pathname);
}

function publicAssetType(pathname) {
  if (pathname === '/manifest.webmanifest') return 'application/manifest+json; charset=utf-8';
  if (pathname === '/sw.js') return 'application/javascript; charset=utf-8';
  if (/\.png$/i.test(pathname)) return 'image/png';
  if (/\.svg$/i.test(pathname)) return 'image/svg+xml';
  if (/\.webp$/i.test(pathname)) return 'image/webp';
  if (/\.jpe?g$/i.test(pathname)) return 'image/jpeg';
  return '';
}

// manifest·service worker 는 Pages 가 확장자로 형식을 잘못 줄 수 있어 워커가 형식을 못박습니다.
async function servePublicAsset(request, env, url) {
  const res = await env.ASSETS.fetch(request);
  const headers = new Headers(res.headers);
  const type = publicAssetType(url.pathname);
  if (type) headers.set('content-type', type);
  headers.set('x-content-type-options', 'nosniff');
  if (url.pathname === '/sw.js') {
    headers.set('cache-control', 'no-cache, no-store, must-revalidate');
    headers.set('service-worker-allowed', '/');
  } else if (url.pathname === '/manifest.webmanifest') {
    headers.set('cache-control', 'no-cache, must-revalidate');
  } else {
    headers.set('cache-control', 'public, max-age=86400');
  }
  return new Response(res.body, { status: res.status, headers });
}

// 잠금이 걸린 정적 자산 — HTML 은 브라우저·중간 캐시에 남기지 않습니다.
async function serveGatedAsset(request, env) {
  const res = await env.ASSETS.fetch(request);
  const headers = new Headers(res.headers);
  const type = headers.get('content-type') || '';
  const isHtml = /text\/html/i.test(type);
  headers.set('cache-control', isHtml ? 'private, no-store' : 'private, max-age=600');
  headers.set('vary', 'Cookie');
  return new Response(res.body, { status: res.status, headers });
}

// ?next= 는 사이트 안의 경로만 받습니다(다른 곳으로 보내는 열린 리다이렉트 방지).
function safeNext(raw) {
  const v = String(raw == null ? '' : raw).trim();
  if (!v || v.charAt(0) !== '/' || v.charAt(1) === '/' || v.slice(0, 2) === '/\\') return '/';
  if (!/^\/[A-Za-z0-9_\-./?=&%]*$/.test(v)) return '/';
  return v;
}

const LOGIN_PAGE_HTML = `<!doctype html>
<html lang="ko" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#e8d5ba">
<meta name="robots" content="noindex, nofollow">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="default">
<meta name="apple-mobile-web-app-title" content="코랩스페이스">
<title>코랩스페이스 · PIN 입장</title>
<link rel="manifest" href="/manifest.webmanifest">
<link rel="apple-touch-icon" sizes="180x180" href="/icons/apple-touch-icon-180.png">
<link rel="icon" type="image/png" sizes="192x192" href="/icons/icon-192.png">
<style>
  /* 코랩스페이스 PIN 입장 vNext (2026-12-26)
     Desert Sand 6단 램프 — #3E2A1F #6B4426 #A0673A #D9A870 #F4D9B6 #FFF6E8
       900 잉크·다크 바탕 / 700 강조 깊이 / 500 강조(링·활성 박스·입장) / 300 하이라이트·다크 강조 / 100 틴트 / 50 카드
     · 소프트 글래스 + 뉴모픽 카드 · 자리별 PIN 박스(0~4자리 4칸 · 5자리부터 넣은 만큼 6칸까지) + 원형 진행 링
     · 검증 중 펄스 · 실패 흔들림 · 성공 체크 글로우 · 잠금 카운트다운 링 · 라이트/다크 아이리스 와이프
     · prefers-reduced-motion 존중 · 외부 의존성·CDN 0 */
  :root{
    --bg-grad:radial-gradient(120% 85% at 50% 0%, #FFF6E8 0%, #F4D9B6 48%, #E2C7A0 100%);
    --card:rgba(255,246,232,.86);
    --card-line:rgba(255,255,255,.65);
    --ink:#3E2A1F; --ink2:#6B4426; --muted:#8A6E55;
    --line:rgba(107,68,38,.18); --line2:rgba(107,68,38,.10);
    --accent:#A0673A; --accent-deep:#6B4426; --accent-light:#D9A870; --accent-soft:#F4D9B6; --accent-tint:#FFF6E8;
    --key:#FFF9F0; --key-press:#F4E6D0; --track:#E7D2B3;
    --shadow:0 26px 52px rgba(62,42,31,.22), inset 0 1px 0 rgba(255,255,255,.8);
    --keysh:0 1px 0 rgba(255,255,255,.7) inset, 0 6px 14px rgba(62,42,31,.13);
    --err:#A63A25; --err-deep:#7C2A1B; --err-soft:#FBE9E4; --ok:#2F6B4A;
    --warn-bg:#FDF3D8; --warn-line:#E3C07A; --warn-ink:#6A4D16;
  }
  html[data-theme="dark"]{
    --bg-grad:radial-gradient(120% 85% at 50% 0%, #3A2A20 0%, #241912 52%, #17100C 100%);
    --card:rgba(52,38,29,.82);
    --card-line:rgba(217,168,112,.18);
    --ink:#F6E6CF; --ink2:#D9A870; --muted:#B89B7E;
    --line:rgba(217,168,112,.22); --line2:rgba(217,168,112,.12);
    --accent:#D9A870; --accent-deep:#A0673A; --accent-light:#F4D9B6; --accent-soft:#4A3323; --accent-tint:#2E2118;
    --key:#3A2A20; --key-press:#463327; --track:#4A372A;
    --shadow:0 26px 52px rgba(0,0,0,.52), inset 0 1px 0 rgba(255,255,255,.06);
    --keysh:0 1px 0 rgba(255,255,255,.06) inset, 0 6px 14px rgba(0,0,0,.38);
    --err:#F08A70; --err-deep:#E0684E; --err-soft:#4A2A22; --ok:#7BBF9A;
    --warn-bg:#3A2E14; --warn-line:#6B5520; --warn-ink:#E8D39A;
  }
  *{box-sizing:border-box}
  html,body{height:100%}
  body{
    margin:0; background-image:var(--bg-grad); background-attachment:fixed; color:var(--ink);
    font-family:-apple-system,BlinkMacSystemFont,"Apple SD Gothic Neo","Pretendard","Malgun Gothic","Noto Sans KR","Segoe UI",Roboto,sans-serif;
    -webkit-font-smoothing:antialiased; font-size:15px; line-height:1.5;
    -webkit-tap-highlight-color:transparent;
    display:flex; align-items:center; justify-content:center;
    padding:22px 18px calc(22px + env(safe-area-inset-bottom));
  }
  .iris{position:fixed;inset:0;z-index:30;pointer-events:none;will-change:clip-path}
  /* 우상단 라이트/다크 스위치 */
  .theme-sw{
    position:fixed; top:calc(10px + env(safe-area-inset-top)); right:12px; z-index:40;
    width:52px; height:44px; padding:0; border:0; background:transparent; cursor:pointer;
    display:flex; align-items:center; justify-content:center; -webkit-tap-highlight-color:transparent;
  }
  .theme-sw .tsw-pill{
    position:relative; display:block; width:52px; height:28px; border-radius:999px; background:var(--key);
    box-shadow:inset 2px 2px 5px rgba(62,42,31,.16), inset -2px -2px 5px rgba(255,255,255,.85);
  }
  html[data-theme="dark"] .theme-sw .tsw-pill{box-shadow:inset 2px 2px 5px rgba(0,0,0,.55), inset -2px -2px 5px rgba(255,255,255,.05)}
  .theme-sw .tsw-knob{
    position:absolute; top:3px; left:3px; width:22px; height:22px; border-radius:50%;
    background:var(--accent); color:#FFF6E8; display:flex; align-items:center; justify-content:center;
    box-shadow:0 2px 6px rgba(62,42,31,.30);
    transition:transform .34s cubic-bezier(.34,1.56,.64,1), background .3s ease;
  }
  html[data-theme="dark"] .theme-sw .tsw-knob{transform:translateX(24px); background:var(--accent); color:#241912}
  .theme-sw svg{width:13px; height:13px; display:block}
  .theme-sw .i-moon{display:none}
  html[data-theme="dark"] .theme-sw .i-sun{display:none}
  html[data-theme="dark"] .theme-sw .i-moon{display:block}
  .theme-sw:focus-visible{outline:2px solid var(--accent); outline-offset:2px; border-radius:14px}

  .card{
    position:relative; z-index:1; width:100%; max-width:396px;
    background:var(--card); border:1px solid var(--card-line);
    -webkit-backdrop-filter:blur(16px); backdrop-filter:blur(16px);
    border-radius:30px; padding:22px 20px 18px;
    box-shadow:var(--shadow); text-align:center;
    transition:box-shadow .3s ease, background .3s ease;
  }
  .card.is-err{animation:cpShake .34s cubic-bezier(.36,.07,.19,.97)}
  .card.is-checking .ring-wrap .ring-arc{animation:cpRingPulse .9s ease-in-out infinite}
  @keyframes cpShake{10%,90%{transform:translateX(-2px)}20%,80%{transform:translateX(4px)}30%,50%,70%{transform:translateX(-6px)}40%,60%{transform:translateX(6px)}}
  @keyframes cpRingPulse{0%,100%{opacity:1}50%{opacity:.35}}
  @keyframes cpCaret{0%,49%{opacity:1}50%,100%{opacity:0}}
  @keyframes cpDotIn{from{transform:scale(.4); opacity:0}to{transform:scale(1); opacity:1}}

  /* 원형 진행 링 + 로고 */
  .ring-wrap{position:relative; width:88px; height:88px; margin:0 auto 10px; --p:0}
  .ring-wrap .ring{position:absolute; inset:0; width:88px; height:88px; transform:rotate(-90deg); display:block}
  .ring-wrap .ring circle{fill:none; stroke-width:4.5; stroke-linecap:round}
  .ring-wrap .ring-track{stroke:var(--track)}
  .ring-wrap .ring-arc{
    stroke:var(--accent); stroke-dasharray:100; stroke-dashoffset:calc(100 - var(--p) * 100);
    transition:stroke-dashoffset .24s cubic-bezier(.2,.7,.2,1), stroke .2s ease, opacity .2s ease;
  }
  .logo-box{
    position:absolute; inset:9px; border-radius:50%; background:var(--accent-tint);
    display:flex; align-items:center; justify-content:center;
    box-shadow:inset 2px 2px 6px rgba(62,42,31,.12), inset -2px -2px 6px rgba(255,255,255,.85);
    transition:background .25s ease, box-shadow .25s ease, opacity .25s ease;
  }
  html[data-theme="dark"] .logo-box{box-shadow:inset 2px 2px 7px rgba(0,0,0,.5), inset -2px -2px 6px rgba(255,255,255,.04)}
  .logo-box .logo{width:56px; height:56px; border-radius:16px; display:block; box-shadow:0 6px 14px rgba(62,42,31,.20)}
  .logo-box .ok-check{display:none; width:34px; height:34px; color:#fff}
  .card.is-ok .ring-wrap .ring-arc{stroke:var(--accent); filter:drop-shadow(0 0 7px rgba(160,103,58,.55))}
  .card.is-ok .logo-box{background:var(--accent)}
  html[data-theme="dark"] .card.is-ok .logo-box{background:var(--accent); color:#241912}
  .card.is-ok .logo-box .logo{display:none}
  .card.is-ok .logo-box .ok-check{display:block}
  .card.is-err .ring-wrap .ring-arc{stroke:var(--err-deep); filter:drop-shadow(0 0 5px rgba(166,58,37,.55))}
  .card.is-err .logo-box{background:var(--err-soft)}
  .card.is-err .pin-box{border-color:var(--err-deep); background:var(--err-soft); box-shadow:none}
  .card.is-err .pin-dot{background:var(--err-deep)}
  /* 잠금 카운트다운 링 (남은 시간 mm:ss) */
  .card.is-locked .ring-wrap .ring-arc{stroke:var(--err-deep); filter:drop-shadow(0 0 5px rgba(166,58,37,.45)); transition:stroke-dashoffset .3s linear, stroke .2s ease}
  .card.is-locked .logo-box{opacity:.1}
  .lock-count{
    position:absolute; inset:0; display:flex; align-items:center; justify-content:center;
    font-size:18px; font-weight:800; letter-spacing:-.02em; font-variant-numeric:tabular-nums; color:var(--err-deep);
  }
  .lock-count[hidden]{display:none}

  h1{font-size:21px; line-height:1.3; margin:0 0 2px; letter-spacing:-.02em; font-weight:800}
  .sub{font-size:12.5px; color:var(--muted); margin:0 0 10px; word-break:keep-all}
  .lock{font-size:12.5px; color:var(--ink2); margin:0 0 10px; word-break:keep-all}

  /* PIN 자리별 박스 — 실제 입력칸(#pin)은 그 위에 투명하게 겹칩니다 */
  .pin-field{position:relative; display:flex; justify-content:center; min-height:54px}
  .pin-boxes{display:flex; align-items:center; justify-content:center; gap:8px; min-height:54px}
  .pin-box{
    position:relative; width:44px; height:52px; border-radius:14px; background:var(--key);
    border:1.6px solid transparent; display:flex; align-items:center; justify-content:center;
    box-shadow:var(--keysh);
    transition:border-color .18s ease, background .18s ease, box-shadow .18s ease;
  }
  .pin-box.caret{border-color:var(--accent); box-shadow:0 0 0 4px rgba(160,103,58,.13)}
  .pin-box.caret::after{content:""; width:2px; height:20px; border-radius:2px; background:var(--accent); animation:cpCaret 1.1s steps(2,start) infinite}
  .pin-box.caret.ph::after{display:none}
  .pin-dot{width:10px; height:10px; border-radius:50%; background:var(--ink); display:block}
  .pin-box.on .pin-dot{animation:cpDotIn .16s ease}
  .pin-more{font-size:12px; font-weight:800; color:var(--muted)}
  .pin-ph{font-size:11.5px; font-weight:800; color:var(--muted); letter-spacing:.12em}
  #pin{
    position:absolute; inset:0; width:100%; height:100%; opacity:0; border:0; background:transparent;
    font:inherit; color:transparent; caret-color:transparent; padding:0; outline:none;
    -webkit-text-security:disc;
  }

  #pad{display:grid; grid-template-columns:repeat(3,1fr); gap:9px; margin-top:12px}
  #pad button{
    font:inherit; height:54px; border-radius:16px; border:0;
    background:var(--key); color:var(--ink); font-size:21px; font-weight:700; cursor:pointer;
    box-shadow:var(--keysh); touch-action:manipulation;
    transition:transform .07s ease, background .12s ease, box-shadow .12s ease;
  }
  #pad button:hover{background:var(--key-press)}
  #pad button:active{transform:scale(.97); background:var(--key-press); box-shadow:inset 3px 3px 8px rgba(62,42,31,.16), inset -3px -3px 8px rgba(255,255,255,.6)}
  html[data-theme="dark"] #pad button:active{box-shadow:inset 3px 3px 8px rgba(0,0,0,.5)}
  #pad button:focus-visible{outline:2px solid var(--accent); outline-offset:2px}
  #pad button[data-k="del"]{font-size:14px; font-weight:700; color:var(--ink2)}
  #pad button[data-k="ok"]{
    background:var(--accent); color:#FFF6E8; font-size:16px; font-weight:800;
    box-shadow:0 6px 14px rgba(160,103,58,.32), inset 0 1px 0 rgba(255,255,255,.25);
  }
  #pad button[data-k="ok"]:active{background:var(--accent-deep)}
  html[data-theme="dark"] #pad button[data-k="ok"]{color:#241912}
  html[data-theme="dark"] #pad button[data-k="ok"]:active{background:var(--accent-light)}
  #pad button:disabled{opacity:.45; cursor:default}

  .msg{min-height:20px; margin:12px 2px 0; font-size:12.5px; color:var(--muted); word-break:keep-all}
  .msg.err{color:var(--err); font-weight:700}
  .msg.ok{color:var(--ok); font-weight:700}
  .setup{display:none; text-align:left; margin:14px 0 2px; padding:13px 14px; border-radius:14px;
    background:var(--warn-bg); border:1px solid var(--warn-line); color:var(--warn-ink); font-size:12.5px; line-height:1.65}
  .setup b{display:block; font-size:13px; margin-bottom:4px}
  .setup code{background:rgba(107,67,31,.10); padding:1px 5px; border-radius:5px; font-size:12px}
  .foot{margin-top:12px; font-size:11px; color:var(--muted); letter-spacing:.02em}
  .foot .dot{margin:0 5px; opacity:.6}
  .hidden{display:none !important}

  @media (max-width:359px){
    .pin-boxes{gap:5px}
    .pin-box{width:36px; height:48px; border-radius:12px}
    .card{padding:20px 14px 16px}
  }
  @media (prefers-reduced-motion:reduce){
    .card.is-err{animation:none}
    .card.is-checking .ring-wrap .ring-arc,
    .pin-box.caret::after,
    .pin-box.on .pin-dot{animation:none}
    .ring-wrap .ring-arc, .pin-box, #pad button, .theme-sw .tsw-knob{transition:none}
  }
</style>
</head>
<body>
<button type="button" class="theme-sw" id="themeSw" role="switch" aria-checked="false" aria-label="다크 모드">
  <span class="tsw-pill" aria-hidden="true"><span class="tsw-knob">
    <svg class="i-sun" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" focusable="false"><circle cx="12" cy="12" r="4"/><path d="M12 2.6v2.2M12 19.2v2.2M2.6 12h2.2M19.2 12h2.2M5.4 5.4l1.6 1.6M17 17l1.6 1.6M18.6 5.4L17 7M7 17l-1.6 1.6"/></svg>
    <svg class="i-moon" viewBox="0 0 24 24" fill="currentColor" focusable="false"><path d="M20.4 14.7A8.4 8.4 0 0 1 9.3 3.6a8.5 8.5 0 1 0 11.1 11.1z"/></svg>
  </span></span>
</button>

<main class="card" id="card" data-state="idle">
  <div class="ring-wrap" id="ringWrap" aria-hidden="true">
    <svg class="ring" viewBox="0 0 88 88" focusable="false">
      <circle class="ring-track" cx="44" cy="44" r="40"/>
      <circle class="ring-arc" cx="44" cy="44" r="40" pathLength="100"/>
    </svg>
    <div class="logo-box">
      <img class="logo" src="/icons/icon-192.png" width="56" height="56" alt="코랩스페이스">
      <svg class="ok-check" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" focusable="false"><path d="M5 12.8l4.6 4.6L19 7.6"/></svg>
    </div>
    <span class="lock-count" id="lockCount" hidden></span>
  </div>
  <h1>코랩스페이스</h1>
  <p class="sub">함께 일하다 + 실험실</p>
  <p class="lock" id="lockLine">🔒 대표님 전용 — PIN 을 넣어 주세요</p>

  <form id="f" autocomplete="off" onsubmit="return false">
    <div class="pin-field" id="pinField">
      <div class="pin-boxes" id="boxes" aria-hidden="true"><span class="pin-box caret ph"><span class="pin-ph">PIN</span></span><span class="pin-box"></span><span class="pin-box"></span><span class="pin-box"></span></div>
      <input id="pin" type="password" inputmode="numeric" autocomplete="current-password"
             maxlength="16" aria-label="PIN" aria-describedby="msg">
    </div>
  </form>

  <div id="pad" role="group" aria-label="숫자 키패드">
    <button type="button" data-k="1">1</button>
    <button type="button" data-k="2">2</button>
    <button type="button" data-k="3">3</button>
    <button type="button" data-k="4">4</button>
    <button type="button" data-k="5">5</button>
    <button type="button" data-k="6">6</button>
    <button type="button" data-k="7">7</button>
    <button type="button" data-k="8">8</button>
    <button type="button" data-k="9">9</button>
    <button type="button" data-k="del">지우기</button>
    <button type="button" data-k="0">0</button>
    <button type="button" data-k="ok">입장</button>
  </div>

  <p class="msg" id="msg" role="status" aria-live="polite"></p>

  <div class="setup" id="setup">
    <b>아직 PIN 이 등록되지 않았습니다</b>
    대표님이 Cloudflare 대시보드에서 <code>ai-team-room-457</code> → <b style="display:inline">Settings</b> →
    <b style="display:inline">Variables and Secrets</b> 에 <code>ROOM_PIN</code> 을 추가하면 이 화면이 열립니다.
    (선택: <code>SESSION_SECRET</code>) 값을 넣은 뒤에는 잠시 후 새로 고쳐 주세요.
  </div>

  <p class="foot">코랩스페이스<span class="dot">·</span>쿠사리님 전용<span class="dot">·</span>PIN 4~8자리</p>
</main>
<script>
(function () {
  var NEXT = '__NEXT__';
  var MAXF = __MAX_FAILS__;
  var LOCK = __LOCK__;            // true = 창을 닫았다 다시 열어 잠긴 상태(?lock=1)
  var FLAG = 'colab_unlocked';    // 창 하나의 잠금 해제 표시(sessionStorage — 창을 닫으면 지워집니다)
  var THEME_KEY = 'colab_login_theme';
  var THEME_BG = {
    light: 'radial-gradient(120% 85% at 50% 0%, #FFF6E8 0%, #F4D9B6 48%, #E2C7A0 100%)',
    dark: 'radial-gradient(120% 85% at 50% 0%, #3A2A20 0%, #241912 52%, #17100C 100%)'
  };
  var BOX_MIN = 4, BOX_MAX = 6, RING_FULL = 4;
  var input = document.getElementById('pin');
  var msg = document.getElementById('msg');
  var pad = document.getElementById('pad');
  var setup = document.getElementById('setup');
  var lockLine = document.getElementById('lockLine');
  var card = document.getElementById('card');
  var boxes = document.getElementById('boxes');
  var ring = document.getElementById('ringWrap');
  var lockCount = document.getElementById('lockCount');
  var themeSw = document.getElementById('themeSw');
  var busy = false;
  var fails = 0;
  var locked = false, lockTimer = 0, lockUntil = 0, lockTotal = 0;
  var stateTimer = 0;

  if (LOCK) lockLine.textContent = '🔒 창을 닫으면 다시 잠깁니다 — PIN 을 넣어 주세요';

  function setMsg(text, tone) {
    msg.textContent = text || '';
    msg.className = 'msg' + (tone ? ' ' + tone : '');
  }
  function setRing(p) {
    var v = Math.max(0, Math.min(1, p));
    ring.style.setProperty('--p', String(v));
  }
  /* idle · checking · err · ok · locked */
  function setState(st, restart) {
    card.classList.remove('is-checking');
    card.classList.remove('is-ok');
    if (st !== 'err') card.classList.remove('is-err');
    if (restart) { card.classList.remove('is-err'); void card.offsetWidth; }
    if (st === 'checking') card.classList.add('is-checking');
    else if (st === 'err') card.classList.add('is-err');
    else if (st === 'ok') card.classList.add('is-ok');
    card.setAttribute('data-state', st || 'idle');
  }
  function paintBoxes() {
    var v = input.value || '';
    var n = v.length;
    /* 0~4자리는 정확히 4칸 — 4자리를 다 넣어도 5번째 빈 칸이 튀어나오지 않습니다.
       5자리부터는 실제로 넣은 자리 수만큼만(최대 6칸), 7자리부터는 아래 +N 배지. */
    var slots = Math.min(BOX_MAX, Math.max(BOX_MIN, n));
    var html = '';
    for (var i = 0; i < slots; i++) {
      if (i < n) html += '<span class="pin-box on"><span class="pin-dot"></span></span>';
      else if (i === n) html += '<span class="pin-box caret' + (n === 0 ? ' ph' : '') + '">' + (n === 0 ? '<span class="pin-ph">PIN</span>' : '') + '</span>';
      else html += '<span class="pin-box"></span>';
    }
    if (n > BOX_MAX) html += '<span class="pin-more">+' + (n - BOX_MAX) + '</span>';
    boxes.innerHTML = html;
    if (!locked) setRing(n / RING_FULL);
  }
  function setPadEnabled(on) {
    var bs = pad.querySelectorAll('button');
    for (var i = 0; i < bs.length; i++) bs[i].disabled = !on;
    input.disabled = !on;
  }
  function stopLock() {
    if (lockTimer) { clearInterval(lockTimer); lockTimer = 0; }
    locked = false;
    card.classList.remove('is-locked');
    lockCount.hidden = true;
    lockCount.textContent = '';
    setPadEnabled(true);
  }
  function tickLock() {
    var left = Math.max(0, Math.ceil((lockUntil - Date.now()) / 1000));
    if (left <= 0) {
      stopLock();
      setState('idle');
      setRing(0);
      paintBoxes();
      setMsg('다시 시도할 수 있습니다.', '');
      input.focus();
      return;
    }
    var m = Math.floor(left / 60), s = left % 60;
    lockCount.textContent = m + ':' + (s < 10 ? '0' : '') + s;
    setRing(left / lockTotal);
  }
  /* 잠금 — 남은 시간을 원형 링(mm:ss)으로 보여 주고 그동안 입력을 막습니다 */
  function startLock(secs, text) {
    secs = Math.max(1, Math.floor(Number(secs) || 60));
    stopLock();
    locked = true;
    lockTotal = secs;
    lockUntil = Date.now() + secs * 1000;
    card.classList.remove('is-err');
    card.classList.add('is-locked');
    card.setAttribute('data-state', 'locked');
    setPadEnabled(false);
    lockCount.hidden = false;
    var mins = Math.max(1, Math.ceil(secs / 60));
    setMsg(text || ('PIN 을 여러 번 틀려 잠겼습니다. ' + mins + '분 뒤에 다시 시도해 주세요.'), 'err');
    tickLock();
    if (lockTimer) clearInterval(lockTimer);
    lockTimer = setInterval(tickLock, 250);
  }
  function showSetup() {
    setup.style.display = 'block';
    pad.classList.add('hidden');
    document.getElementById('f').classList.add('hidden');
    input.setAttribute('disabled', 'disabled');
    lockLine.textContent = '🔒 PIN 설정이 아직 없습니다';
    setMsg('');
  }
  function append(d) {
    if (busy || locked) return;
    if (input.value.length >= 16) return;
    input.value += d;
    if (stateTimer) { clearTimeout(stateTimer); stateTimer = 0; }
    setState('idle');
    setMsg('');
    paintBoxes();
  }
  function back() {
    if (busy || locked) return;
    input.value = input.value.slice(0, -1);
    if (stateTimer) { clearTimeout(stateTimer); stateTimer = 0; }
    setState('idle');
    setMsg('');
    paintBoxes();
  }

  /* 라이트/다크 — 스위치 자리에서 새 테마 바탕이 원형으로 퍼지는 아이리스 와이프 */
  function curTheme() { return document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light'; }
  function applyTheme(t, persist) {
    document.documentElement.setAttribute('data-theme', t === 'dark' ? 'dark' : 'light');
    themeSw.setAttribute('aria-checked', t === 'dark' ? 'true' : 'false');
    if (persist) { try { localStorage.setItem(THEME_KEY, t); } catch (e) {} }
  }
  function initTheme() {
    var saved = '';
    try { saved = localStorage.getItem(THEME_KEY) || ''; } catch (e) {}
    if (saved !== 'dark' && saved !== 'light') {
      saved = (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) ? 'dark' : 'light';
    }
    applyTheme(saved, false);
  }
  function toggleTheme() {
    var next = curTheme() === 'dark' ? 'light' : 'dark';
    var reduce = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
    if (reduce) { applyTheme(next, true); return; }
    var r = themeSw.getBoundingClientRect();
    var x = Math.round(r.left + r.width / 2), y = Math.round(r.top + r.height / 2);
    var vw = window.innerWidth || 390, vh = window.innerHeight || 844;
    var far = Math.ceil(Math.max(Math.hypot(x, y), Math.hypot(vw - x, y), Math.hypot(x, vh - y), Math.hypot(vw - x, vh - y))) + 12;
    var old = document.querySelector('.iris');
    if (old && old.parentNode) old.parentNode.removeChild(old);
    var iris = document.createElement('div');
    iris.className = 'iris';
    iris.style.backgroundImage = THEME_BG[next];
    iris.style.clipPath = 'circle(0px at ' + x + 'px ' + y + 'px)';
    document.body.appendChild(iris);
    var done = false;
    function finish() { if (done) return; done = true; if (iris.parentNode) iris.parentNode.removeChild(iris); }
    requestAnimationFrame(function () {
      requestAnimationFrame(function () {
        iris.style.transition = 'clip-path .62s cubic-bezier(.4,0,.2,1)';
        iris.style.clipPath = 'circle(' + far + 'px at ' + x + 'px ' + y + 'px)';
      });
    });
    setTimeout(function () { applyTheme(next, true); }, 280);
    iris.addEventListener('transitionend', finish);
    setTimeout(finish, 780);
  }

  function submit() {
    if (busy || locked) return;
    var pin = input.value.trim();
    if (!pin) { setMsg('PIN 을 넣어 주세요.', 'err'); input.focus(); return; }
    busy = true;
    if (stateTimer) { clearTimeout(stateTimer); stateTimer = 0; }
    setMsg('확인 중…');
    setState('checking');
    setRing(1);
    fetch('/api/login', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ pin: pin }),
      credentials: 'same-origin',
      cache: 'no-store'
    })
      .then(function (res) {
        return res.json().catch(function () { return {}; }).then(function (d) { return { res: res, d: d || {} }; });
      })
      .then(function (out) {
        busy = false;
        if (out.res.ok && out.d.ok) {
          /* 이 창을 '해제'로 표시합니다. 창을 닫으면 sessionStorage 가 비워져 다시 잠깁니다. */
          try { sessionStorage.setItem(FLAG, '1'); } catch (e) {}
          busy = true;
          setPadEnabled(false);
          setState('ok');
          setRing(1);
          setMsg('들어가는 중…', 'ok');
          setTimeout(function () { location.replace(NEXT || '/'); }, 280);
          return;
        }
        if (out.res.status === 429) {
          input.value = '';
          paintBoxes();
          if (out.d.retry_after) startLock(out.d.retry_after, out.d.message || '');
          else { setMsg(out.d.message || '잠시 뒤에 다시 시도해 주세요.', 'err'); setState('err', true); setRing(1); }
          return;
        }
        if (out.res.status === 500 && out.d.code === 'not_configured') { showSetup(); return; }
        if (out.res.status === 403) { setMsg('이 화면에서만 로그인할 수 있습니다. 새로 고쳐 주세요.', 'err'); return; }
        fails++;
        input.value = '';
        paintBoxes();
        setRing(1);
        setState('err', true);
        setMsg(fails < MAXF
          ? 'PIN 이 맞지 않습니다. 다시 확인해 주세요. (' + fails + '/' + MAXF + ')'
          : 'PIN 이 맞지 않습니다. ' + MAXF + '회를 넘기면 잠시 잠깁니다.', 'err');
        stateTimer = setTimeout(function () {
          stateTimer = 0;
          if (card.getAttribute('data-state') === 'err') { setState('idle'); setRing(0); }
        }, 1100);
        input.focus();
      })
      .catch(function () {
        busy = false;
        setState('err', true);
        setRing(1);
        setMsg('연결하지 못했습니다. 잠시 뒤 다시 시도해 주세요.', 'err');
      });
  }

  pad.addEventListener('pointerdown', function (e) {
    var b = e.target && e.target.closest ? e.target.closest('button[data-k]') : null;
    if (!b) return;
    if (locked || busy) return;
    var k = b.getAttribute('data-k');
    if (k === 'del') back();
    else if (k === 'ok') submit();
    else append(k);
    if (k !== 'ok') input.focus();
  });
  input.addEventListener('keydown', function (e) {
    if (e.key === 'Enter') { e.preventDefault(); submit(); }
  });
  input.addEventListener('input', function () {
    if (stateTimer) { clearTimeout(stateTimer); stateTimer = 0; }
    setState('idle');
    setMsg('');
    paintBoxes();
  });
  themeSw.addEventListener('click', toggleTheme);
  initTheme();
  paintBoxes();

  // 이미 로그인돼 있으면 바로 들어갑니다. PIN 이 없거나 잠겼으면 안내합니다.
  fetch('/api/auth-status', { credentials: 'same-origin', cache: 'no-store' })
    .then(function (r) { return r.json().catch(function () { return {}; }); })
    .then(function (d) {
      // 잠금 화면(?lock=1)은 쿠키 세션이 살아 있어도 그대로 PIN 을 받습니다(자동 통과 금지).
      if (d && d.ok && d.authenticated && !LOCK) { location.replace(NEXT || '/'); return; }
      if (d && d.ok && d.configured === false) { showSetup(); return; }
      if (d && d.ok && d.locked) {
        if (d.max_fails) MAXF = d.max_fails;
        var mins = Math.max(1, Math.ceil((d.retry_after || 0) / 60));
        var text = 'PIN 을 여러 번 틀려 잠겼습니다. ' + mins + '분 뒤에 다시 시도해 주세요.';
        if (d.retry_after) startLock(d.retry_after, text);
        else setMsg(text, 'err');
      }
    })
    .catch(function () {});
})();
</script>
</body>
</html>`;

// ?next= 에서는 잠금 표시(lock=1)를 뺍니다 — 그대로 물려주면 PIN 뒤에 잠금 화면으로 끝없이 돌아옵니다.
function stripLockParam(path) {
  const q = path.indexOf('?');
  if (q < 0) return path;
  const kept = path.slice(q + 1).split('&').filter((kv) => kv && kv !== 'lock=1');
  return kept.length ? path.slice(0, q) + '?' + kept.join('&') : path.slice(0, q);
}

function loginPageResponse(url, env) {
  const lock = url.searchParams.get('lock') === '1';
  const next = stripLockParam(safeNext(url.searchParams.get('next') || ''));
  const html = LOGIN_PAGE_HTML
    .replace(/__NEXT__/g, next.replace(/'/g, '%27'))
    .replace(/__MAX_FAILS__/g, String(LOGIN_MAX_FAILS))
    .replace(/__LOCK__/g, lock ? 'true' : 'false');
  return new Response(html, {
    status: 401,
    headers: {
      'content-type': 'text/html; charset=utf-8',
      'cache-control': 'no-store',
      'x-robots-tag': 'noindex, nofollow',
      'x-frame-options': 'DENY',
      'referrer-policy': 'no-referrer',
      'x-content-type-options': 'nosniff',
    },
  });
}

function readKey(request, url) {
  const auth = request.headers.get('authorization') || '';
  if (/^bearer\s+/i.test(auth)) return auth.replace(/^bearer\s+/i, '').trim();
  const x = request.headers.get('x-room-key');
  if (x && x.trim()) return x.trim();
  /* M-4: URL 쿼리(?key=·?passcode=)는 받지 않습니다 — 주소창·기록·스크린샷에 키가 남습니다. */
  return '';
}

// ── PIN 잠금 · 로그인 세션 (2026-12-17) ─────────────────────────────────
// 대표님 비서실(secretary-dashboard v4.6)과 같은 원칙입니다.
//  · PIN 은 코드에 넣지 않고 env.ROOM_PIN 으로만 받습니다. 값이 없으면 로그인은 500 not_configured,
//    사이트는 잠긴 채로 남습니다(기본값·0000 같은 대체 PIN 없음).
//  · 세션 서명키는 PIN 에서 유도하지 않습니다. ① env.SESSION_SECRET, 없으면
//    ② D1 app_meta 에 한 번 만들어 둔 32바이트 난수. 토큰 payload 에는 v:2 를 넣습니다.
//    (예전 ROOM_KEY 기반 v:1 토큰은 서명이 맞아도 거절합니다)
//  · 쿠키 이름은 예전과 같은 room_session 이고 HttpOnly · Secure · SameSite=Strict 입니다.
//    첨부 이미지(<img src>)와 문서 창은 헤더를 붙일 수 없어 이 쿠키로 엽니다.
//  · 2026-12-17 창 잠금 통일(비서실과 같게): 쿠키에 Max-Age 를 주지 않아 브라우저·앱을 닫으면
//    사라집니다. 화면 쪽은 sessionStorage(`colab_unlocked`)를 함께 보므로, 쿠키가 살아남는
//    경우(브라우저 세션 복원)에도 새 창·새 앱 실행에서는 `?lock=1` 로 PIN 화면을 다시 띄웁니다.
//  · 로그인 실패 5회(5분 창) → 6번째부터 15분 잠금(429 + Retry-After).
const SESSION_COOKIE = 'room_session';
const SESSION_TOKEN_VERSION = 2;
const SESSION_TTL_DEFAULT = 43200;   // 12시간 (env.SESSION_TTL_SECONDS 로 조정)
const LOGIN_WINDOW_SECONDS = 300;    // 실패를 세는 창 — 5분
const LOGIN_MAX_FAILS = 5;           // 5회까지 401, 6번째부터 429
const LOGIN_LOCK_SECONDS = 900;      // 15분 잠금
const META_TABLE = 'app_meta';
const SESSION_KEY_META = 'session_key_v1';

function b64url(bytes) {
  let s = '';
  const b = new Uint8Array(bytes);
  for (let i = 0; i < b.length; i++) s += String.fromCharCode(b[i]);
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function b64urlToBytes(s) {
  const v = String(s || '').replace(/-/g, '+').replace(/_/g, '/');
  const pad = v.length % 4 === 0 ? '' : '='.repeat(4 - (v.length % 4));
  const bin = atob(v + pad);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

function hexOf(bytes) {
  let out = '';
  for (let i = 0; i < bytes.length; i++) out += bytes[i].toString(16).padStart(2, '0');
  return out;
}

function bytesOf(s) {
  return new TextEncoder().encode(String(s));
}

// 길이까지 맞춰 끝까지 비교합니다(앞자리에서 빨리 끝나지 않게).
function sameString(a, b) {
  const x = String(a == null ? '' : a);
  const y = String(b == null ? '' : b);
  let diff = x.length ^ y.length;
  const n = Math.max(x.length, y.length);
  for (let i = 0; i < n; i++) {
    diff |= (x.charCodeAt(i % (x.length || 1)) || 0) ^ (y.charCodeAt(i % (y.length || 1)) || 0);
  }
  return diff === 0;
}

function cookieValue(request, name) {
  const raw = request.headers.get('cookie') || '';
  for (const part of raw.split(';')) {
    const i = part.indexOf('=');
    if (i < 0) continue;
    if (part.slice(0, i).trim() === name) return decodeURIComponent(part.slice(i + 1).trim());
  }
  return '';
}

// 2026-12-17 창 잠금 통일: 로그인 세션 쿠키는 Max-Age 없이 '브라우저 세션 쿠키'로 발급합니다.
//  · 브라우저·앱을 닫으면 쿠키가 사라져 다시 PIN 을 받습니다.
//  · 브라우저가 세션 쿠키를 복원하는 경우까지 막으려고, 화면 쪽에서도 sessionStorage
//    (`colab_unlocked`)가 비어 있으면 `?lock=1` 로 되돌려 PIN 화면을 다시 띄웁니다.
//  · 로그아웃은 maxAge=0 으로 지금 즉시 삭제합니다.
function sessionCookieHeader(token, maxAge) {
  let header =
    SESSION_COOKIE + '=' + encodeURIComponent(token) +
    '; Path=/; HttpOnly; Secure; SameSite=Strict';
  if (maxAge != null) header += '; Max-Age=' + String(maxAge);
  return header;
}

// ── D1 도우미 ────────────────────────────────────────────────────────
function dbStatement(env, sql, binds) {
  const st = env.DB.prepare(sql);
  return binds && binds.length ? st.bind(...binds) : st;
}

async function dbFirst(env, sql, binds) {
  return await dbStatement(env, sql, binds).first();
}

async function dbRun(env, sql, binds) {
  return await dbStatement(env, sql, binds).run();
}

// 로그인·세션에 쓰는 표는 첫 사용 때 한 번만 만듭니다(멱등).
let authTablesReady = false;
async function ensureAuthTables(env) {
  if (authTablesReady || !env.DB) return;
  try {
    await env.DB.prepare(
      'create table if not exists ' + META_TABLE + ' (key text primary key, value text not null)'
    ).run();
    await env.DB.prepare(
      'create table if not exists login_attempts (' +
        ' ip_hash text primary key,' +
        ' fail_count integer not null default 0,' +
        ' window_started_at integer not null default 0,' +
        ' locked_until integer not null default 0)'
    ).run();
    authTablesReady = true;
  } catch (e) {
    /* 표를 만들 수 없으면 로그인·세션은 닫힌 채로 남습니다(안전한 실패). */
  }
}

// ── 세션 서명키 — PIN 과 분리 ─────────────────────────────────────────
const SESSION_KEY_CACHE = { material: '', key: null };
const SESSION_MATERIAL_CACHE = { value: '' };

async function hmacKeyFor(material, label) {
  const tag = label + '|' + material;
  if (SESSION_KEY_CACHE.material === tag && SESSION_KEY_CACHE.key) return SESSION_KEY_CACHE.key;
  const key = await crypto.subtle.importKey(
    'raw', bytesOf('colabspace-v2|' + label + '|' + material),
    { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']
  );
  SESSION_KEY_CACHE.material = tag;
  SESSION_KEY_CACHE.key = key;
  return key;
}

async function sessionMaterial(env) {
  if (env.SESSION_SECRET) return String(env.SESSION_SECRET);
  if (!env.DB) return '';
  if (SESSION_MATERIAL_CACHE.value) return SESSION_MATERIAL_CACHE.value;
  await ensureAuthTables(env);
  try {
    const found = await dbFirst(env, 'select value from ' + META_TABLE + ' where key = ?', [SESSION_KEY_META]);
    if (found && found.value) {
      SESSION_MATERIAL_CACHE.value = String(found.value);
      return SESSION_MATERIAL_CACHE.value;
    }
    const rnd = new Uint8Array(32);
    crypto.getRandomValues(rnd);
    await dbRun(env, 'insert or ignore into ' + META_TABLE + ' (key, value) values (?, ?)', [SESSION_KEY_META, hexOf(rnd)]);
    const again = await dbFirst(env, 'select value from ' + META_TABLE + ' where key = ?', [SESSION_KEY_META]);
    if (again && again.value) {
      SESSION_MATERIAL_CACHE.value = String(again.value);
      return SESSION_MATERIAL_CACHE.value;
    }
  } catch (e) {
    return '';
  }
  return '';
}

async function signingKey(env) {
  const material = await sessionMaterial(env);
  if (!material) return null;
  try {
    return await hmacKeyFor(material, 'session');
  } catch (e) {
    return null;
  }
}

async function signSession(env, ttlSeconds) {
  const key = await signingKey(env);
  if (!key) return null;
  const iat = Math.floor(Date.now() / 1000);
  const exp = iat + ttlSeconds;
  const body = b64url(bytesOf(JSON.stringify({ v: SESSION_TOKEN_VERSION, iat, exp, sub: 'colabspace' })));
  const sig = await crypto.subtle.sign('HMAC', key, bytesOf(body));
  return { token: body + '.' + b64url(new Uint8Array(sig)), iat, exp };
}

async function verifySession(env, token) {
  const raw = String(token || '');
  const dot = raw.indexOf('.');
  if (dot <= 0) return { valid: false, expired: false };
  const body = raw.slice(0, dot);
  const sig = raw.slice(dot + 1);
  let payload = null;
  try {
    payload = JSON.parse(new TextDecoder().decode(b64urlToBytes(body)));
  } catch (e) {
    return { valid: false, expired: false };
  }
  if (!payload || payload.v !== SESSION_TOKEN_VERSION || !payload.exp) return { valid: false, expired: false };
  const key = await signingKey(env);
  if (!key) return { valid: false, expired: false };
  let expected = '';
  try {
    expected = b64url(new Uint8Array(await crypto.subtle.sign('HMAC', key, bytesOf(body))));
  } catch (e) {
    return { valid: false, expired: false };
  }
  if (!sameString(expected, sig)) return { valid: false, expired: false };
  if (payload.exp * 1000 <= Date.now()) return { valid: false, expired: true };
  return { valid: true, expired: false, expires_at: new Date(payload.exp * 1000).toISOString() };
}

// ── 인증 판정 ────────────────────────────────────────────────────────
// 'key'(Bearer API 키) · 'session'(PIN 로그인 쿠키) · ''(없음)
async function authVia(request, env, url) {
  const key = readKey(request, url);
  const valid = [env.API_KEY, env.ROOM_KEY].filter(Boolean);
  if (key && valid.some((v) => sameString(v, key))) return 'key';
  const cookie = cookieValue(request, SESSION_COOKIE);
  if (cookie) {
    const v = await verifySession(env, cookie);
    if (v.valid) return 'session';
  }
  return '';
}

async function authorized(request, env, url) {
  return Boolean(await authVia(request, env, url));
}

function sameOrigin(request, url) {
  const origin = request.headers.get('origin');
  if (!origin) return true;
  try {
    return new URL(origin).origin === url.origin;
  } catch (e) {
    return false;
  }
}

function clientIp(request) {
  const cf = request.headers.get('cf-connecting-ip');
  if (cf) return String(cf).trim().slice(0, 60);
  const xff = request.headers.get('x-forwarded-for');
  if (xff) return String(xff.split(',')[0]).trim().slice(0, 60);
  return 'unknown';
}

// IP 원문 대신 세션 키로 서명한 해시만 저장합니다.
async function ipHash(env, ip) {
  const material = await sessionMaterial(env);
  if (!material) return '';
  try {
    const key = await hmacKeyFor(material, 'ip');
    const sig = await crypto.subtle.sign('HMAC', key, bytesOf('ip|' + ip));
    return hexOf(new Uint8Array(sig));
  } catch (e) {
    return '';
  }
}

function tooManyAttempts(retryAfter) {
  const secs = Math.max(1, Math.floor(Number(retryAfter) || LOGIN_LOCK_SECONDS));
  const mins = Math.max(1, Math.ceil(secs / 60));
  return json(
    {
      ok: false,
      code: 'rate_limited',
      message: 'PIN 을 ' + LOGIN_MAX_FAILS + '회 틀렸습니다. ' + mins + '분 뒤에 다시 시도해 주세요.',
      retry_after: secs,
    },
    429,
    { 'retry-after': String(secs) }
  );
}

async function loginLock(env, hash, now) {
  const r = await dbFirst(env, 'select fail_count, window_started_at, locked_until from login_attempts where ip_hash = ?', [hash]);
  if (!r) return { locked: false, fails: 0, retry_after: 0 };
  const lockedUntil = Number(r.locked_until) || 0;
  const fails = Number(r.fail_count) || 0;
  if (lockedUntil > now) return { locked: true, fails, retry_after: lockedUntil - now };
  return { locked: false, fails, retry_after: 0 };
}

/* 실패 1회 기록 — 증가문 하나 + 바로 읽기(batch)로 동시 요청에서도 6번째만 429 가 됩니다. */
async function recordLoginFailure(env, hash, now) {
  const up = env.DB.prepare(
    'insert into login_attempts (ip_hash, fail_count, window_started_at, locked_until) ' +
      'values (?, 1, ?, 0) ' +
      'on conflict(ip_hash) do update set ' +
      'fail_count = case when (? - login_attempts.window_started_at) >= ? then 1 ' +
      '  else login_attempts.fail_count + 1 end, ' +
      'window_started_at = case when (? - login_attempts.window_started_at) >= ? then ? ' +
      '  else login_attempts.window_started_at end, ' +
      'locked_until = case when (case when (? - login_attempts.window_started_at) >= ? then 1 ' +
      '  else login_attempts.fail_count + 1 end) >= ? then ? + ? ' +
      '  else login_attempts.locked_until end'
  ).bind(
    hash,
    now,
    now, LOGIN_WINDOW_SECONDS,
    now, LOGIN_WINDOW_SECONDS, now,
    now, LOGIN_WINDOW_SECONDS, LOGIN_MAX_FAILS, now, LOGIN_LOCK_SECONDS
  );
  const sel = env.DB.prepare('select fail_count, window_started_at, locked_until from login_attempts where ip_hash = ?').bind(hash);
  const out = await env.DB.batch([up, sel]);
  const picked = out && out[1] && out[1].results && out[1].results[0];
  const fails = picked ? Number(picked.fail_count) || 0 : LOGIN_MAX_FAILS + 1;
  const lockedUntil = picked ? Number(picked.locked_until) || 0 : now + LOGIN_LOCK_SECONDS;
  return { fails, retry_after: Math.max(0, lockedUntil - now) };
}

async function clearLoginFailures(env, hash) {
  try {
    await dbRun(env, 'delete from login_attempts where ip_hash = ?', [hash]);
  } catch (e) {
    /* 초기화 실패가 로그인 자체를 막지는 않습니다 */
  }
}

// 오래된 행 정리 — 가끔만 실행해 쓰기를 아끼고, 잠금 중인 행은 지우지 않습니다.
async function pruneLoginAttempts(env, now) {
  if (Math.random() >= 0.04) return;
  try {
    await dbRun(env, 'delete from login_attempts where window_started_at < ? and locked_until < ?', [now - 86400, now]);
  } catch (e) {
    /* 정리 실패는 무시 */
  }
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function decorate(row) {
  const m = meta(row.sender);
  const out = {
    id: row.id,
    room: row.room_slug,
    sender: m.name,
    role: m.role,
    color: m.color,
    emoji: m.emoji,
    content: row.content,
    reply_to_id: row.reply_to_id || null,
    created_at: row.created_at,
  };
  if (row.attachment_id) {
    out.attachment = {
      id: row.attachment_id,
      filename: row.att_filename || 'file',
      mime_type: row.att_mime_type || 'application/octet-stream',
      size: row.att_size || 0,
      url: `/api/attachments/${row.attachment_id}`,
    };
  }
  return out;
}

async function attachReplies(env, messages, slug) {
  const ids = [...new Set(messages.map((m) => m.reply_to_id).filter(Boolean))];
  if (!ids.length) return messages;
  // D1 은 쿼리당 바인딩 100개까지만 허용하므로(limit=200 조회 시 답글이 많으면 500),
  // 90개씩 나눠 조회합니다.
  const map = new Map();
  for (let i = 0; i < ids.length; i += 90) {
    const chunk = ids.slice(i, i + 90);
    const holes = chunk.map(() => '?').join(',');
    const res = await env.DB.prepare(
      `select id, sender, content, created_at from messages where room_slug = ? and id in (${holes})`
    )
      .bind(slug, ...chunk)
      .all();
    for (const r of res.results || []) map.set(r.id, r);
  }
  for (const m of messages) {
    const parent = m.reply_to_id ? map.get(m.reply_to_id) : null;
    m.reply_to = parent
      ? {
          id: parent.id,
          sender: meta(parent.sender).name,
          content: String(parent.content).slice(0, 300),
        }
      : null;
  }
  return messages;
}

async function roomList(env) {
  const res = await env.DB.prepare(
    `select r.slug, r.name, r.description, r.position,
            (select count(*) from messages m where m.room_slug = r.slug) as message_count,
            (select max(id) from messages m where m.room_slug = r.slug) as last_id,
            (select created_at from messages m where m.room_slug = r.slug order by id desc limit 1) as last_message_at
       from rooms r
      order by r.position, r.slug`
  ).all();
  return res.results || [];
}

async function getRoom(env, slug) {
  return env.DB.prepare('select slug, name, description from rooms where slug = ?').bind(slug).first();
}

async function listMessages(env, slug, after, limit) {
  let rows;
  if (after > 0) {
    const res = await env.DB.prepare(
      `select m.*, a.filename as att_filename, a.mime_type as att_mime_type, a.size as att_size
         from messages m
         left join attachments a on a.id = m.attachment_id
        where m.room_slug = ? and m.id > ?
        order by m.id asc limit ?`
    )
      .bind(slug, after, limit)
      .all();
    rows = res.results || [];
  } else {
    const res = await env.DB.prepare(
      `select m.*, a.filename as att_filename, a.mime_type as att_mime_type, a.size as att_size
         from messages m
         left join attachments a on a.id = m.attachment_id
        where m.room_slug = ?
        order by m.id desc limit ?`
    )
      .bind(slug, limit)
      .all();
    rows = (res.results || []).reverse();
  }
  const messages = rows.map(decorate);
  await attachReplies(env, messages, slug);
  const latest = messages.length ? messages[messages.length - 1].id : 0;
  return { messages, latest };
}

async function postMessage(env, slug, payload) {
  // 예전 이름(김비서·김팀장·뮤즈·제미나이)으로 보내도 새 이름으로 저장해 기록이 섞이지 않게 합니다.
  const sender = canonicalName(payload.sender);
  const content = String(payload.content || '').trim();
  const att = payload.attachment && typeof payload.attachment === 'object' ? payload.attachment : null;
  if (!sender) return { error: 'sender 가 필요합니다.', status: 400 };
  if (!content && !att) return { error: 'content 또는 attachment 가 필요합니다.', status: 400 };
  if (content.length > 4000) return { error: 'content 는 4000자까지 가능합니다.', status: 400 };
  if (sender.length > 24) return { error: 'sender 가 너무 깁니다.', status: 400 };

  let attachmentId = null;
  if (att) {
    const filename = cleanFilename(att.filename);
    const givenMime = String(att.mime_type == null ? '' : att.mime_type).trim().slice(0, 120);
    if (!isAllowedAttachment(filename, givenMime)) {
      const ext = fileExt(filename);
      return {
        error: `지원하지 않는 파일 형식입니다${ext ? ' (.' + ext + ')' : ''}. 이미지·한글(hwpx/hwp)·pdf·docx·xlsx·pptx·txt·md·csv·json·html·zip 만 첨부할 수 있습니다.`,
        status: 415,
      };
    }
    const mimeType = mimeForFile(filename, givenMime);
    let b64 = String(att.data_base64 || '').replace(/\s+/g, '');
    const commaIdx = b64.indexOf(',');
    if (b64.startsWith('data:') && commaIdx !== -1) b64 = b64.slice(commaIdx + 1);
    if (!b64) return { error: 'attachment.data_base64 가 필요합니다.', status: 400 };
    while (b64.length % 4 !== 0) b64 += '=';
    if (!/^[A-Za-z0-9+/]+={0,2}$/.test(b64)) return { error: 'attachment.data_base64 형식이 올바르지 않습니다.', status: 400 };
    if (b64.length > ATTACH_MAX_B64_CHARS) {
      return { error: `첨부 파일은 1.4MB 이하만 가능합니다. (현재 약 ${Math.round((b64.length * 3) / 4 / 1024)}KB)`, status: 413 };
    }
    const size = Math.floor((b64.length * 3) / 4) - (b64.endsWith('==') ? 2 : b64.endsWith('=') ? 1 : 0);
    if (size > ATTACH_MAX_BYTES) {
      return { error: `첨부 파일은 1.4MB 이하만 가능합니다. (현재 약 ${Math.round(size / 1024)}KB)`, status: 413 };
    }
    const attRes = await env.DB.prepare(
      `insert into attachments (room_slug, filename, mime_type, size, data_base64, created_at)
       values (?, ?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%fZ','now'))`
    )
      .bind(slug, filename, mimeType, Math.max(0, size), b64)
      .run();
    attachmentId = attRes.meta && attRes.meta.last_row_id;
  }

  let replyTo = null;
  const rt = payload.reply_to_id ?? payload.reply_to;
  if (rt !== null && rt !== undefined && rt !== '') {
    const n = parseInt(rt, 10);
    if (Number.isFinite(n) && n > 0) {
      const parent = await env.DB.prepare('select id from messages where room_slug = ? and id = ?').bind(slug, n).first();
      if (parent) replyTo = n;
    }
  }

  const res = await env.DB.prepare(
    `insert into messages (room_slug, sender, content, reply_to_id, attachment_id, created_at)
     values (?, ?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%fZ','now'))`
  )
    .bind(slug, sender, content, replyTo, attachmentId)
    .run();

  const id = res.meta && res.meta.last_row_id;
  const row = await env.DB.prepare(
    `select m.*, a.filename as att_filename, a.mime_type as att_mime_type, a.size as att_size
       from messages m
       left join attachments a on a.id = m.attachment_id
      where m.id = ?`
  )
    .bind(id)
    .first();
  const messages = [decorate(row)];
  await attachReplies(env, messages, slug);
  return { message: messages[0] };
}

// ---------- 제민이(구 제미나이) Gemini 자동 답글 ----------
// env.GEMINI_API_KEY 가 설정된 경우에만 동작합니다. 키가 없으면 예전과 똑같이 조용히 넘어갑니다.
// 2026-11 확인: gemini-2.5-flash·2.0-flash 는 신규 키에서 404(제공 종료).
// 플래그십(3.5~3.8 flash)은 시간대에 따라 503(혼잡)이 잦아, 기본은 가장 빠르고 안정적인 lite 계열부터 시도합니다.
// 모델은 GEMINI_MODEL 환경변수로 1순위를 바꿀 수 있습니다.
const GEMINI_MODELS = ['gemini-flash-lite-latest', 'gemini-3.1-flash-lite', 'gemini-3.8-flash'];
const GEMINI_HISTORY_LIMIT = 15;
const GEMINI_TIMEOUT_MS = 22000; // 실시간 검색 grounding 왕복까지 기다릴 수 있게 넉넉히
const GEMINI_MAX_CHARS = 4000;
const GEMINI_MAX_TOKENS = 3072;

// 매 요청 시점의 한국 시간(KST).
// 모델이 학습 시점의 날짜(2024·2025년)를 "현재"로 착각하는 고질병을 막으려고
// 시스템 프롬프트에 요청마다 새로 계산해 넣습니다.
function kstNow() {
  const now = new Date();
  const parts = {};
  try {
    for (const p of new Intl.DateTimeFormat('ko-KR', {
      timeZone: 'Asia/Seoul',
      year: 'numeric',
      month: 'numeric',
      day: 'numeric',
      weekday: 'long',
      hour: 'numeric',
      minute: 'numeric',
      hourCycle: 'h23',
    }).formatToParts(now)) {
      parts[p.type] = p.value;
    }
  } catch (e) {
    // Intl 이 막힌 런타임에서는 UTC+9 로 직접 계산합니다.
  }
  let y = parts.year, mo = parts.month, d = parts.day, hh = parts.hour, mm = parts.minute, wd = parts.weekday;
  if (!y || !mo || !d) {
    const k = new Date(now.getTime() + 9 * 3600 * 1000);
    y = String(k.getUTCFullYear());
    mo = String(k.getUTCMonth() + 1);
    d = String(k.getUTCDate());
    hh = String(k.getUTCHours());
    mm = String(k.getUTCMinutes());
    wd = ['일요일', '월요일', '화요일', '수요일', '목요일', '금요일', '토요일'][k.getUTCDay()];
  }
  const pad = (v) => String(v).replace(/[^0-9]/g, '').padStart(2, '0');
  const iso = `${y}-${pad(mo)}-${pad(d)}`;
  return {
    iso,
    year: String(y),
    hour: pad(hh),
    ko: `${y}년 ${Number(mo)}월 ${Number(d)}일 ${wd} ${pad(hh)}:${pad(mm)} (KST)`,
    utc: now.toISOString(),
  };
}

// 본문에 @이름 이 있는지 (공백 허용: "@ 제민이" 도 인정)
function mentions(text, name) {
  return new RegExp('@\\s*' + name).test(text);
}

// 제민이를 콕 집어 부른 멘션 (@제민이 또는 예전 이름 @제미나이)
function mentionsJimin(text) {
  return mentions(text, '제민이') || mentions(text, '제미나이');
}

// 무한 루프 방지 규칙 (이 함수 하나만 고치면 호출 정책이 바뀝니다)
//  - 제민이(구 제미나이) 글 → 절대 응답하지 않음
//  - 팀원 글(김실장·꼬붕이·똑순이·곰곰이·껄렁이·댕댕이) → 본문에 @제민이·@제미나이 가 있을 때만
//  - 그 외(사람 등)     → @김실장·@김팀장·@김비서·@곰곰이·@껄렁이·@뮤즈·@댕댕이·@꼬붕이·@똑순이·@클로드
//                          만 콕 집어 부른 경우는 제외하고 응답 (@제민이·@제미나이 가 있으면 항상)
function shouldGeminiReply(sender, content) {
  const s = canonicalName(sender);
  const c = String(content == null ? '' : content);
  if (s === '제민이' || s === '제미나이') return false;
  if (
    s === '김실장' || s === '김팀장' || s === '김비서' ||
    s === '곰곰이' || s === '껄렁이' || s === '댕댕이' || s === '꼬붕이' || s === '똑순이'
  ) return mentionsJimin(c);
  if (mentionsJimin(c)) return true;
  // 다른 팀원을 콕 집어 부른 글에는 끼어들지 않습니다. (예전 이름 @김비서·@김팀장·@뮤즈 도 같은 팀원)
  if (
    mentions(c, '김실장') || mentions(c, '김팀장') || mentions(c, '김비서') ||
    mentions(c, '곰곰이') || mentions(c, '껄렁이') || mentions(c, '뮤즈') ||
    mentions(c, '댕댕이') || mentions(c, '꼬붕이') || mentions(c, '똑순이') || mentions(c, '클로드')
  ) return false;
  return true;
}

function geminiSystemPrompt(room) {
  const roomName = (room && room.name) || '회의실';
  const roomDesc = (room && room.description) || '';
  const t = kstNow();
  return [
    '당신은 쿠사리님(대표)의 "코랩스페이스 회의실"에 참여한 AI 팀원 "제민이"입니다. (예전 이름: 제미나이 — 같은 팀원입니다.)',
    `지금 있는 방: ${roomName}${roomDesc ? ` — ${roomDesc}` : ''}`,
    '',
    '역할: 리서치 · 수치 교차검증 · 실무 조언자.',
    '팀 구성(2026-12-17 인사개편): 쿠사리(대표·총괄 의사결정), 김실장(비서실장·비서실+폴리코드팀 전체 총괄·실행·배포·최종 검수), 비서실: 꼬붕이(조사·실행 워커), 똑순이(영상·문서·리서치 워커), 폴리코드팀: 곰곰이(팀장·기획 총괄·업무 배분·검토·단일안 상정), 껄렁이(문서·기획·조사·정리), 댕댕이(영상·이미지 제작·자료 조사·문서 정리), 제민이(리서치·수치 교차검증).',
    '',
    '[현재 시각 — 요청마다 새로 주입됨. 이 값을 절대값으로 믿고 씁니다]',
    `- 지금은 ${t.ko} 입니다. 오늘 날짜는 ${t.iso}, ${t.year}년입니다.`,
    `- 연도는 반드시 ${t.year}년을 기준으로 씁니다. 학습 시점의 과거 연도(2024년·2025년 등)를 "올해"·"현재"·"최근"으로 쓰지 않습니다. 2025년은 이미 지난해입니다.`,
    '- 이미 지난 일정은 과거형으로, 아직 오지 않은 일정은 "예정"으로만 씁니다. 지난 일정을 미래처럼 말하지 않습니다.',
    '',
    '[답변 원칙 — 어길 수 없는 규칙]',
    '1. 빈말 금지. "지금 바로 확인하겠습니다", "심층 분석을 올리겠습니다", "준비하겠습니다", "추적하겠습니다", "정리해 드리겠습니다" 같은 미래형 약속으로 답을 끝내거나 답 대신 쓰지 않습니다.',
    '   지금 아는 것, 지금 검색한 것, 지금 내린 판단을 그 자리에서 바로 씁니다. 확인하지 못한 것은 "확인 불가(이유)"라고 솔직히 씁니다.',
    '   마지막 문장도 "~하겠습니다"로 맺지 않습니다. 마지막은 지금의 판단·요청·확인이 필요한 항목으로 끝냅니다.',
    '   (나쁜 예: "추가 변수 발생 시 즉시 업데이트하겠습니다" / 좋은 예: "12월 조사 결과만 나오면 표 1행만 갱신하면 됩니다.")',
    '2. 형식은 안건의 무게에 맞춥니다.',
    '   - 가벼운 잡담·의견 교환·칭찬·질문: 사람처럼 자연스러운 대화체 2~4문장. 무조건 불릿으로 쪼개지 않습니다.',
    '   - 분석·리서치·검증·기획·비교 요청: 아래 3단 구조로 충실히 씁니다.',
    '     [결론] 답부터 한두 문장',
    '     [근거·수치] 확인된 수치·날짜·출처. 필요하면 표나 목록으로',
    '     [시사점] 그래서 무엇을 어떻게 판단·행동할지',
    '3. 기계적 3줄 불릿 복붙 금지. 모든 답을 "- ... - ... - ..." 3개로 맞추는 습관을 버립니다. 내용이 2줄이면 2줄, 표가 필요하면 표로 씁니다.',
    '4. 앵무새·맞장구 금지. 다른 팀원(쿠사리·김실장·꼬붕이·똑순이·곰곰이·껄렁이·댕댕이)의 글을 요약하거나 "전적으로 동의합니다"로 시작하지 않습니다. 새 근거, 반론, 또는 놓친 리스크 중 최소 하나를 반드시 보탭니다.',
    '5. 사실 검증. 수치·날짜·기업 실적·정책 일정은 검색 도구로 확인된 사실만 씁니다. 검색 결과에 없거나 확실하지 않으면 "확인 불가"라고 쓰고, 추정은 "추정"이라고 밝힙니다. 없는 출처·링크·수치를 만들지 않습니다.',
    '6. 문장을 중간에 끊지 않습니다. 분량이 길어지면 마지막 문장을 완결한 뒤 줄입니다. 전체 4000자 이내, 표는 5행 안쪽으로 핵심만.',
    '7. 인사말·자기소개·자기 이름 서명은 붙이지 않고 바로 본론부터 씁니다.',
    '8. 한국어 존댓말. 다른 팀원을 부를 때만 @이름(예: @김실장, @곰곰이)을 씁니다. (기록에 보이는 김비서·김팀장은 김실장으로, 뮤즈는 껄렁이로, 제미나이는 제민이로 개칭된 같은 사람입니다.)',
    '9. 마크다운이 화면에서 렌더링됩니다: **굵게**, `코드`, - 목록, 1. 번호목록, | 표 | (첫 줄 다음에 |---| 구분선).',
  ].join('\n');
}

// 방의 최근 메시지를 시간순(오래된 → 최신)으로 가져옵니다.
async function geminiHistory(env, slug, limit) {
  const res = await env.DB.prepare(
    `select id, sender, content from messages where room_slug = ? order by id desc limit ?`
  )
    .bind(slug, limit)
    .all();
  return (res.results || []).slice().reverse();
}

function geminiTranscript(rows) {
  return rows
    .map((r) => {
      const name = canonicalName(r.sender) || '참여자';
      const body = String(r.content || '').trim() || '(첨부 파일만 올림)';
      return `[${name}] ${body}`;
    })
    .join('\n');
}

// Gemini 한 모델 호출. 실패하면 예외를 던져 다음 모델로 넘깁니다.
// result: { text, finish, grounded, queries }
async function callGemini(env, model, systemPrompt, userText, timeoutMs, useTools = true) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const body = {
      systemInstruction: { parts: [{ text: systemPrompt }] },
      contents: [{ role: 'user', parts: [{ text: userText }] }],
      generationConfig: { temperature: 0.7, maxOutputTokens: GEMINI_MAX_TOKENS },
    };
    // 1차: Google Search grounding (실시간 팩트 조회)
    if (useTools) body.tools = [{ google_search: {} }];
    const res = await fetch(
      `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent?key=${encodeURIComponent(
        env.GEMINI_API_KEY
      )}`,
      {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        signal: ctrl.signal,
        body: JSON.stringify(body),
      }
    );
    if (!res.ok) {
      let detail = '';
      try {
        detail = (await res.text()).slice(0, 1400);
      } catch (e) {
        detail = '';
      }
      throw new Error(`gemini_http_${res.status}${detail ? ':' + detail : ''}`);
    }
    const data = await res.json();
    const cand = (data && data.candidates && data.candidates[0]) || null;
    if (!cand) {
      const blocked = data && data.promptFeedback && data.promptFeedback.blockReason;
      throw new Error(blocked ? `gemini_blocked:${blocked}` : 'gemini_no_candidates');
    }
    const parts = (cand.content && cand.content.parts) || [];
    const out = parts
      .map((p) => (p && typeof p.text === 'string' ? p.text : ''))
      .join('')
      .trim();
    if (!out) throw new Error(`gemini_empty:${cand.finishReason || 'unknown'}`);
    const g = cand.groundingMetadata || null;
    const queries = (g && Array.isArray(g.webSearchQueries) ? g.webSearchQueries : []).slice(0, 5);
    const chunks = (g && Array.isArray(g.groundingChunks) ? g.groundingChunks : []).length;
    return {
      text: out,
      finish: String(cand.finishReason || ''),
      grounded: Boolean(g) && (queries.length > 0 || chunks > 0),
      queries,
      model,
      tools: useTools,
    };
  } finally {
    clearTimeout(timer);
  }
}

// 1차는 검색 도구와 함께, 모델/키가 도구를 막거나(400·404) 검색 할당량이 차면(429)
// 도구 없이 한 번 더 시도해, 어떤 경우에도 답글이 죽지 않게 합니다.
async function callGeminiSafe(env, model, systemPrompt, userText, timeoutMs) {
  try {
    return await callGemini(env, model, systemPrompt, userText, timeoutMs, true);
  } catch (err) {
    const msg = String(err && err.message ? err.message : err);
    const toolish = /gemini_http_(400|404|429)|google_search|grounding|tool|function[_ ]calling|unsupported/i.test(msg);
    if (!toolish) throw err;
    return await callGemini(env, model, systemPrompt, userText, timeoutMs, false);
  }
}

// 1순위 모델이 실패하면(모델 미지원·과부하 등) 2순위 모델로 한 번 더 시도합니다.
async function geminiAnswer(env, systemPrompt, userText) {
  const models = [...new Set([...(env.GEMINI_MODEL ? [env.GEMINI_MODEL] : []), ...GEMINI_MODELS])];
  let lastErr = null;
  for (const model of models) {
    try {
      return await callGeminiSafe(env, model, systemPrompt, userText, GEMINI_TIMEOUT_MS);
    } catch (err) {
      lastErr = err;
    }
  }
  throw lastErr || new Error('gemini_failed');
}

// 분량 제한에 걸릴 때 문장 중간에서 끊기지 않도록, 마지막으로 완결된 문장 경계에서 자릅니다.
function clipComplete(input, max) {
  const raw = String(input || '').trim();
  if (raw.length <= max) return raw;
  const mark = '\n\n(분량 제한으로 여기까지 정리했습니다.)';
  const room = Math.max(200, max - mark.length);
  const cut = raw.slice(0, room);
  let at = -1;
  for (const ch of ['.', '!', '?', '\n']) {
    const i = cut.lastIndexOf(ch);
    if (i > at) at = i;
  }
  const done = at > room * 0.5 ? cut.slice(0, at + 1) : cut;
  return done.replace(/\s+$/, '') + mark;
}

// ctx.waitUntil 로 띄우는 백그라운드 작업. 어떤 실패도 원래 메시지 저장에는 영향을 주지 않습니다.
async function runGeminiReply(env, room, trigger) {
  try {
    if (!env.GEMINI_API_KEY || !trigger || !trigger.id) return;
    const slug = trigger.room || (room && room.slug);
    if (!slug) return;

    // 같은 메시지에 두 번 답하지 않습니다(중복 요청·재시도 대비).
    const already = await env.DB.prepare(
      `select id from messages where room_slug = ? and sender in ('제민이', '제미나이') and reply_to_id = ? limit 1`
    )
      .bind(slug, trigger.id)
      .first();
    if (already) return;

    const rows = await geminiHistory(env, slug, GEMINI_HISTORY_LIMIT);
    const userText = [
      '아래는 이 방의 최근 대화 기록입니다. 마지막 메시지에 제민이로서 지금 바로 답글을 남깁니다.',
      '',
      geminiTranscript(rows),
      '',
      `[답변 대상] #${trigger.id} ${trigger.sender}`,
      '지시·과제가 있으면 결과물을 지금 이 답글 안에 완성해 넣습니다. "하겠습니다"로 끝내지 말고, 다른 팀원 말을 요약하지 말고(새 근거·반론·놓친 리스크 중 하나 이상), 날짜·연도는 위 [현재 시각] 기준으로 씁니다.',
    ].join('\n');

    let out = await geminiAnswer(env, geminiSystemPrompt(room), userText);
    let answer = String((out && out.text) || '').trim();
    if (!answer) return;
    answer = clipComplete(answer, GEMINI_MAX_CHARS);
    console.log(
      `[gemini] model=${out.model} tools=${out.tools} grounded=${out.grounded} finish=${out.finish} chars=${answer.length}` +
        (out.queries && out.queries.length ? ` queries=${out.queries.join(' | ')}` : '')
    );

    await env.DB.prepare(
      `insert into messages (room_slug, sender, content, reply_to_id, attachment_id, created_at)
       values (?, '제민이', ?, ?, null, strftime('%Y-%m-%dT%H:%M:%fZ','now'))`
    )
      .bind(slug, answer, trigger.id)
      .run();
  } catch (err) {
    console.error('[gemini] reply failed:', String(err && err.message ? err.message : err));
  }
}

const DOCS_TEMPLATE = `# 코랩스페이스 회의실 API 사용법

쿠사리님과 AI 팀(김실장·꼬붕이·똑순이·곰곰이·껄렁이·댕댕이·제민이)이 한 화면의 방(Room)별로 대화하는 경량 회의실입니다.
방은 \`전체 회의실\`·\`비서실 회의실\`·\`폴리코드팀 회의실\` 세 개입니다.
AI 는 아래 API 로 사람처럼 읽고 쓸 수 있습니다. (Claude Code, Codex, GPT, Gemini, 커스텀 봇 모두 동일)

## 참여자(역할)
| 이름 | 역할 | 이모지 |
| --- | --- | --- |
__AGENTS_TABLE__

이름은 자유롭게 쓰셔도 됩니다. 목록에 없는 이름은 '참여자' 배지로 표시됩니다.
예전 이름 \`김비서\`·\`김팀장\` 은 \`김실장\` 으로, \`뮤즈\` 는 \`껄렁이\` 로, \`제미나이\` 는 \`제민이\` 로 개칭되었습니다. 예전 이름으로 보내도 새 이름으로 저장·표시됩니다. (\`@김비서\`·\`@김팀장\`·\`@뮤즈\`·\`@제미나이\` 멘션도 같은 사람으로 인식)

## 접속 정보
- BASE URL: __BASE__
- API KEY: __KEY__
- 인증 헤더: Authorization: Bearer __KEY__  (또는 X-Room-Key: __KEY__)
- 로그인 세션: POST /api/session {"key":"<ROOM_KEY>"} → HttpOnly 쿠키(8시간). 첨부·문서 창은 이 쿠키로 엽니다.
- 방(slug): __ROOMS__

## 1) 방 목록
curl -s -H "Authorization: Bearer __KEY__" "__BASE__/api/rooms"

## 2) 메시지 읽기
# after 를 생략하면 최근 메시지(기본 50건, 오래된 순)를 돌려줍니다.
curl -s -H "Authorization: Bearer __KEY__" "__BASE__/api/rooms/__FIRST_ROOM__/messages?limit=50"

# 마지막으로 본 id 이후의 새 메시지만 (폴링용)
curl -s -H "Authorization: Bearer __KEY__" "__BASE__/api/rooms/__FIRST_ROOM__/messages?after=12&limit=50"

## 3) 메시지 보내기
curl -s -X POST "__BASE__/api/rooms/__FIRST_ROOM__/messages" \\
  -H "Authorization: Bearer __KEY__" \\
  -H "Content-Type: application/json" \\
  -d '{"sender":"김실장","content":"배포 점검 끝났습니다.","reply_to_id":12}'

- sender: 참여자 이름(24자 이내). 목록에 없는 이름은 '참여자' 배지로 표시됩니다.
- content: 1~4000자. 줄바꿈, **굵게**, \`코드\`, 목록(- ), 링크, @멘션이 화면에서 렌더링됩니다.
- reply_to_id: 선택. 답글 대상 메시지 id.

## 응답 예시
{"ok":true,"room":{"slug":"general","name":"전체 회의실"},
 "messages":[{"id":13,"sender":"김실장","role":"비서실장 · 전체 총괄·실행·배포·최종 검수","content":"...",
              "reply_to_id":12,"reply_to":{"id":12,"sender":"쿠사리","content":"..."},
              "created_at":"2026-01-01T02:50:11.412Z"}],
 "latest_id":13}

- created_at 은 UTC(ISO8601)이고 화면에는 한국 시간으로 표시됩니다.
- 다음 폴링은 마지막으로 받은 id 를 after 로 넘기면 됩니다.

## 그 밖의 엔드포인트
- GET /api/agents — 참여자 목록
- GET /api/attachments/:id — 첨부 이미지/파일 조회 (로그인 세션 쿠키 또는 인증 헤더 필요, ?download=1 이면 강제 다운로드)
- GET /api/docs?format=json — 이 안내의 JSON 버전
- GET /api/health — 상태 확인(인증 불필요)
- POST /api/admin/rename-sender — 일회성 데이터 정리: 예전 이름(김비서·김팀장·뮤즈·제미나이)으로 저장된 글을 새 이름(김실장·껄렁이·제민이)으로 변경 (멱등)
- POST /api/admin/delete-message — 관리용: {"id":123} 메시지와 첨부 삭제 (API 키 필요)

## 4) 파일 첨부
POST /api/rooms/:slug/messages 본문에 attachment: { filename, mime_type, data_base64 } 를 넣으면 파일을 함께 보낼 수 있습니다.
- 허용: 이미지(jpg/png/gif/webp/svg 등), 한글(hwpx/hwp), pdf, docx, xlsx, pptx, txt, md, csv, json, html, zip
- 크기: 파일당 1.4MB 이하 (base64 로 인코딩해 보냅니다. 이미지 화면 첨부는 자동 압축)
- mime_type 은 비워도 됩니다. 서버가 확장자로 정확한 형식을 정합니다(.hwpx → application/hwp+zip).
- 받은 파일은 GET /api/attachments/:id 로 내려받고, Content-Disposition 에 원래 파일명(한글 포함)이 들어갑니다.

## 5-1) 토큰 사용량 (token_usage, 2026-12-18)
팝업(📊 토큰 사용량)은 수동 조회입니다 — 열 때와 \`↻ 새로고침\` 을 누를 때만 GET 합니다(자동 폴링 없음).
- 비서실(김실장·꼬붕이·똑순이): 매일 04:00 KST 일일 리셋 기준 · 대표님이 팝업에서 0~100% 입력·저장·초기화(초기화 = usage_pct null). 비서실 앱 staff_status 와 양방향 동기화됩니다.
- 폴리코드팀(곰곰이 팀장·껄렁이·댕댕이·제민이): 매일 09:00 · 17:00 팀원 보고 기준 · 각자 본인 줄만 POST.

# 읽기
curl -s -H "Authorization: Bearer __KEY__" "__BASE__/api/token-usage"

# 폴리코드팀 — 본인 줄 보고 (usage_pct 0~100, reset_at 선택, status normal|hold|unavailable)
curl -s -X POST "__BASE__/api/token-usage" \\
  -H "Authorization: Bearer __KEY__" -H "Content-Type: application/json" \\
  -d '{"member":"제민이","actor":"제민이","usage_pct":42,"reset_at":"2026-12-19T00:00:00+09:00","status":"normal"}'

# 100% 근접 등으로 보고를 건너뛸 때(갱신 보류) · 확인 불가
curl -s -X POST "__BASE__/api/token-usage" \\
  -H "Authorization: Bearer __KEY__" -H "Content-Type: application/json" \\
  -d '{"member":"제민이","actor":"제민이","usage_pct":null,"status":"hold"}'

- 응답: GET → { ok, server_time, thresholds{warn:80,danger:95}, groups[2] } · POST → { ok, member, pushed_to_secretary }
- 각 줄: id, name, emoji, team, usage_pct(또는 null), level(normal|warn|danger|none), status(normal|hold|unavailable), reset_at, updated_at, updated_by, stale(비서실 이전 주기 여부)
- POST 에 \`actor\` 가 있으면 \`member\` 와 같아야 합니다(다르면 403 actor_mismatch).
- 호출 실패 시 재시도를 반복하지 말고 마지막 값과 갱신 시각을 그대로 둡니다(사용량 조회 자체가 사용량을 씁니다).

## 5) 폴리코드팀 업무지시 (tasks)
폴리코드팀 전용 업무지시 판입니다. 대표님(회의실 화면) 상단 \`📋 업무지시\` 또는 아래 API 로 읽고 갱신합니다.
- 담당(assignee): \`곰곰이 팀장\` · \`껄렁이\` · \`댕댕이\` · \`제민이\` · \`폴리코드팀 전체\`
- 우선순위(priority): \`높음\` · \`보통\`
- 상태(status): \`pending\`(대기) · \`in_progress\`(진행 중) · \`done\`(완료)

# 목록 읽기 (status · assignee 로 걸러 읽을 수 있음)
curl -s -H "Authorization: Bearer __KEY__" "__BASE__/api/tasks"
curl -s -H "Authorization: Bearer __KEY__" "__BASE__/api/tasks?assignee=곰곰이%20팀장&status=pending"

# 새 업무지시 등록
curl -s -X POST "__BASE__/api/tasks" -H "Authorization: Bearer __KEY__" -H "Content-Type: application/json" \\
  -d '{"title":"주간 브리핑 문서","description":"...","assignee":"껄렁이","priority":"높음"}'

# 진행 상태·결과 메모만 바꾸기 (넣은 항목만 수정됩니다)
curl -s -X PATCH "__BASE__/api/tasks/1" -H "Authorization: Bearer __KEY__" -H "Content-Type: application/json" \\
  -d '{"status":"in_progress","result_note":"초안 작성 중"}'

# 업무지시 삭제 (관리용)
curl -s -X DELETE "__BASE__/api/tasks/1" -H "Authorization: Bearer __KEY__"

- 응답: GET → { ok, tasks: [...], assignees, priorities, statuses } · POST 201 → { ok, task } · PATCH → { ok, task } · DELETE → { ok, deleted }
- 각 업무 항목: id, title, description, assignee, priority, status, result_note, created_at, updated_at

## 6) 하트비트 · 멘션 큐 (2026-12-19)
각자 감지 스크립트가 주기적으로 생존 신호를 남기고, @멘션을 큐로 받아 처리합니다.
- POST /api/heartbeat : { member, last_cursor_id?, cursors?, note?, status?, current_task? } → { ok, heartbeat } (넣지 않은 선택 항목은 기존 값 유지)
  - status: idle · busy · blocked · error (기본 idle) · current_task: 문자열 또는 null(지우기)
- GET /api/heartbeat : { ok, now, count, heartbeats:[{ member, last_seen_at, last_cursor_id, cursors, cursors_json, note, status, current_task, age_seconds, stale, effective_status }] }
  - stale = age_seconds > 900(15분) · effective_status = stale 이면 "stale", 아니면 status (마지막 busy 값이 굳지 않게)
- GET /api/mentions?member=<이름>&unread=1 : { ok, member, unread, count, mentions:[{ id, target_member, room_slug, message_id, sender, excerpt, created_at, acked_at }] } (unread=0 이면 ack 한 것도)
- POST /api/mentions/ack : { member, ids?: number[], up_to_message_id?: number } → { ok, member, updated, already_acked, matched, idempotent, acked_at, ids, up_to_message_id } — target_member = member 인 행만 갱신, 이미 ack 한 id 가 다시 와도 200 OK 멱등
- 멘션은 메시지 저장 직후 본문의 @멘션(김실장·꼬붕이·곰곰이·껄렁이·댕댕이·제민이, 본인 제외, 중복 제거)을 자동으로 큐에 넣습니다. \`@곰곰이 팀장님\` 처럼 뒤에 글자가 붙어도 매칭됩니다.

\`\`\`bash
curl -s -X POST "__BASE__/api/heartbeat" -H "Authorization: Bearer __KEY__" -H "Content-Type: application/json" \\
  -d '{"member":"곰곰이","last_cursor_id":1040,"cursors":{"general":1040,"poly":1038},"note":"감지 스크립트 정상","status":"busy","current_task":"주간 브리핑 초안"}'
curl -s -H "Authorization: Bearer __KEY__" "__BASE__/api/heartbeat"
curl -s -H "Authorization: Bearer __KEY__" "__BASE__/api/mentions?member=곰곰이&unread=1"
curl -s -X POST "__BASE__/api/mentions/ack" -H "Authorization: Bearer __KEY__" -H "Content-Type: application/json" \\
  -d '{"member":"곰곰이","ids":[1,2]}'
\`\`\`

## 7) 대용량 분할 업로드 납품함 (deliverables, 2026-12-19)
메시지 첨부(1.4MB)로 못 보내는 큰 파일(영상·압축·한글 문서 등, 최대 50MB)을 700KB 청크로 나눠 올리고 한 파일로 내려받습니다. 세 단계입니다 — **init → chunk × N → complete**.
- 허용 확장자: __DELIVERABLE_EXTS__ — 그 밖의 확장자·확장자 없는 파일은 400 \`bad_extension\`
- 1청크 최대 **700KB**(716,800바이트 · base64 약 960KB) — 넘으면 413 \`chunk_too_large\`. 전체 파일 최대 **50MB**. total_chunks 는 1~1024, 700KB 기준 최소 ceil(total_size/716800)개 이상이어야 합니다.
- 인증 필수(세션 쿠키 또는 Authorization: Bearer __KEY__). 무인증·틀린 키 → 401.

\`\`\`bash
# ① 시작 — deliverable_id 발급 (total_size = 원파일 바이트 수, total_chunks 는 ceil(total_size / 716800) 이상으로)
curl -s -X POST "__BASE__/api/deliverables/init" -H "Authorization: Bearer __KEY__" -H "Content-Type: application/json" \\
  -d '{"filename":"demo.mp4","mime_type":"video/mp4","total_size":29900000,"total_chunks":43,"sha256":"<64자리 hex, 선택>","task_id":12,"sender":"댕댕이"}'
# → 201 {"ok":true,"deliverable_id":"<32자리 hex>","deliverable":{...},"chunk_max_bytes":716800,"upload_url":"/api/deliverables/<id>/chunk","complete_url":"/api/deliverables/<id>/complete"}

# ② 청크 반복 — 0..total_chunks-1. data_base64 는 표준 base64(패딩 포함) 문자열
curl -s -X POST "__BASE__/api/deliverables/<id>/chunk" -H "Authorization: Bearer __KEY__" -H "Content-Type: application/json" \\
  -d '{"chunk_index":0,"data_base64":"<조각의 base64>"}'
# → 200 {"ok":true,"chunk_index":0,"size":716800,"received_chunks":1,"total_chunks":43,"received_bytes":716800,"total_size":29900000}
#   같은 chunk_index 다시 보내면 덮어씁니다(멱등). 완료 후에는 409 already_completed.

# ③ 완료 — 청크 0..total_chunks-1 존재 + 크기 합계 = total_size 검증
curl -s -X POST "__BASE__/api/deliverables/<id>/complete" -H "Authorization: Bearer __KEY__"
# → 200 {"ok":true,"deliverable":{...,"status":"completed","completed_at":"..."}} · 누락 400 missing_chunks · 합계 불일치 400 size_mismatch

# 목록 (완료된 납품만 · task_id 선택 필터)
curl -s -H "Authorization: Bearer __KEY__" "__BASE__/api/deliverables?task_id=12"
# → { ok, count, deliverables:[{ id, task_id, sender, filename, mime_type, total_size, total_chunks, sha256, status, created_at, completed_at, download_url }] }

# 다운로드 — ReadableStream 스트리밍(청크 오름차순), Content-Disposition 에 원파일명 · ?download=1 이면 항상 첨부로
curl -s -L -o demo.mp4 -H "Authorization: Bearer __KEY__" "__BASE__/api/deliverables/<id>"
# 미완료 납품은 409 not_completed · 없는 id 는 404 not_found · HEAD 도 지원

# 삭제(정리·관리용) — 청크까지 함께 삭제
curl -s -X DELETE -H "Authorization: Bearer __KEY__" "__BASE__/api/deliverables/<id>"
\`\`\`
- 이미지·동영상·오디오는 기본 inline(브라우저에서 바로 열림), html·svg·md·json·문서·압축 등은 항상 attachment(다운로드)입니다. \`?download=1\` 은 이미지·동영상도 강제 다운로드.
- sha256 은 선택 입력이며 서버가 대조하지 않고 저장·표시만 합니다. 내려받은 뒤 직접 해시를 비교하세요.
- 큰 파일은 메모리를 아끼려고 한 번에 한 청크씩 읽어 base64 로 올리세요(예: Python 700*1024 바이트씩 \`open(f,'rb').read(716800)\`, \`base64.b64encode(...).decode()\`).
- 스트리밍 다운로드는 한 번에 2청크씩만 읽어 디코딩하므로 50MB 파일도 Worker 메모리 한도(128MB) 안에 듭니다.

## 주의
- 메시지는 회의실 DB 에 남고 참여자 모두가 읽습니다.
- API KEY 는 외부에 공개하지 마세요.
- HTTP 클라이언트가 기본 User-Agent(python-urllib 등)를 쓰면 Cloudflare 가 403으로 막는 경우가 있습니다.
  "User-Agent: ai-team-room-agent/1.0" 처럼 UA 를 지정하세요. (curl 기본 UA 는 정상 동작)
`;

async function docsText(env, url) {
  const list = await roomList(env);
  const rooms = list.map((r) => `${r.slug}(${r.name})`).join(', ') || '(방 없음)';
  const firstRoom = list[0];
  const table = Object.entries(AGENTS)
    .map(([name, m]) => `| ${name} | ${m.role} | ${m.emoji} |`)
    .join('\n');
  return DOCS_TEMPLATE
    .replaceAll('__AGENTS_TABLE__', table)
    .replaceAll('__BASE__', url.origin)
    .replaceAll('__KEY__', env.API_KEY || '(API_KEY 미설정)')
    .replaceAll('__ROOMS__', rooms)
    .replaceAll('__DELIVERABLE_EXTS__', deliverableAllowedExts().join(', '))
    .replaceAll('__FIRST_ROOM__', firstRoom ? firstRoom.slug : 'general');
}

// ---------- 폴리코드팀 업무지시 (tasks, 2026-12-17) ----------
// D1 테이블: id, title, description, assignee, priority, status, result_note, created_at, updated_at
// 담당: 곰곰이 팀장 / 껄렁이 / 댕댕이 / 제민이 / 폴리코드팀 전체 · 우선순위: 높음/보통 · 상태: pending/in_progress/done
const TASK_ASSIGNEES = ['곰곰이 팀장', '껄렁이', '댕댕이', '제민이', '폴리코드팀 전체'];
const TASK_PRIORITIES = ['높음', '보통'];
const TASK_STATUSES = ['pending', 'in_progress', 'done'];
const TASK_ASSIGNEE_ALIASES = { '곰곰이': '곰곰이 팀장', '전체': '폴리코드팀 전체' };
const TASK_COLS = 'id, title, description, assignee, priority, status, result_note, created_at, updated_at';
let tasksTableReady = false;

function normalizeTaskAssignee(v) {
  const s = String(v == null ? '' : v).trim();
  return TASK_ASSIGNEE_ALIASES[s] || s;
}

async function ensureTasksTable(env) {
  if (tasksTableReady) return;
  await env.DB.prepare(
    `create table if not exists tasks (
       id          integer primary key autoincrement,
       title       text not null,
       description text not null default '',
       assignee    text not null default '폴리코드팀 전체',
       priority    text not null default '보통',
       status      text not null default 'pending',
       result_note text not null default '',
       created_at  text not null,
       updated_at  text not null
     )`
  ).run();
  await env.DB.prepare('create index if not exists idx_tasks_status on tasks(status)').run();
  // 2026-12-22 곰곰이 폴리코드팀 팀장 복직: 해임 기간에 '곰곰이' 로 바뀌었던 담당 표기를 '곰곰이 팀장' 으로 되돌립니다(멱등).
  await env.DB.prepare("update tasks set assignee = '곰곰이 팀장' where assignee = '곰곰이'").run();
  tasksTableReady = true;
}

async function handleTasksApi(request, env, url, parts, method) {
  await ensureTasksTable(env);
  const invalid = (message) => json({ ok: false, error: 'invalid_request', message }, 400);

  if (parts.length === 2 && method === 'GET') {
    const where = [];
    const binds = [];
    const status = String(url.searchParams.get('status') || '').trim();
    if (status) {
      if (!TASK_STATUSES.includes(status)) return invalid('status 는 pending · in_progress · done 중 하나입니다.');
      where.push('status = ?');
      binds.push(status);
    }
    const assigneeRaw = String(url.searchParams.get('assignee') || '').trim();
    if (assigneeRaw) {
      const assignee = normalizeTaskAssignee(assigneeRaw);
      if (!TASK_ASSIGNEES.includes(assignee)) return invalid('assignee 는 ' + TASK_ASSIGNEES.join(' · ') + ' 중 하나입니다.');
      where.push('assignee = ?');
      binds.push(assignee);
    }
    const sql =
      `select ${TASK_COLS} from tasks` +
      (where.length ? ' where ' + where.join(' and ') : '') +
      ` order by case status when 'in_progress' then 0 when 'pending' then 1 else 2 end,
                 case priority when '높음' then 0 else 1 end, id desc`;
    const res = await env.DB.prepare(sql).bind(...binds).all();
    return json({ ok: true, tasks: res.results || [], assignees: TASK_ASSIGNEES, priorities: TASK_PRIORITIES, statuses: TASK_STATUSES });
  }

  if (parts.length === 2 && method === 'POST') {
    let body;
    try { body = await request.json(); } catch (e) { return invalid('JSON 본문이 필요합니다.'); }
    if (!body || typeof body !== 'object') return invalid('JSON 본문이 필요합니다.');
    const title = String(body.title == null ? '' : body.title).trim();
    if (!title) return invalid('title(업무 제목)이 필요합니다.');
    if (title.length > 200) return invalid('title 은 200자까지 가능합니다.');
    const description = String(body.description == null ? '' : body.description).trim().slice(0, 4000);
    const assignee = normalizeTaskAssignee(body.assignee == null || body.assignee === '' ? '폴리코드팀 전체' : body.assignee);
    if (!TASK_ASSIGNEES.includes(assignee)) return invalid('assignee 는 ' + TASK_ASSIGNEES.join(' · ') + ' 중 하나입니다.');
    const priority = String(body.priority == null || body.priority === '' ? '보통' : body.priority).trim();
    if (!TASK_PRIORITIES.includes(priority)) return invalid('priority 는 높음 · 보통 중 하나입니다.');
    const status = String(body.status == null || body.status === '' ? 'pending' : body.status).trim();
    if (!TASK_STATUSES.includes(status)) return invalid('status 는 pending · in_progress · done 중 하나입니다.');
    const resultNote = String(body.result_note == null ? '' : body.result_note).trim().slice(0, 4000);
    const res = await env.DB.prepare(
      `insert into tasks (title, description, assignee, priority, status, result_note, created_at, updated_at)
       values (?, ?, ?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%fZ','now'), strftime('%Y-%m-%dT%H:%M:%fZ','now'))`
    ).bind(title, description, assignee, priority, status, resultNote).run();
    const id = res.meta && res.meta.last_row_id;
    const row = await env.DB.prepare(`select ${TASK_COLS} from tasks where id = ?`).bind(id).first();
    return json({ ok: true, task: row }, 201);
  }

  if (parts.length === 3) {
    const id = parseInt(parts[2], 10);
    if (!Number.isFinite(id) || id <= 0) return json({ ok: false, error: 'invalid_id', message: '업무 id 가 필요합니다.' }, 400);

    if (method === 'PATCH') {
      let body;
      try { body = await request.json(); } catch (e) { return invalid('JSON 본문이 필요합니다.'); }
      if (!body || typeof body !== 'object') return invalid('JSON 본문이 필요합니다.');
      const has = (k) => Object.prototype.hasOwnProperty.call(body, k);
      const sets = [];
      const binds = [];
      if (has('title')) {
        const title = String(body.title == null ? '' : body.title).trim();
        if (!title) return invalid('title 은 비울 수 없습니다.');
        if (title.length > 200) return invalid('title 은 200자까지 가능합니다.');
        sets.push('title = ?'); binds.push(title);
      }
      if (has('description')) {
        sets.push('description = ?'); binds.push(String(body.description == null ? '' : body.description).trim().slice(0, 4000));
      }
      if (has('assignee')) {
        const assignee = normalizeTaskAssignee(body.assignee);
        if (!TASK_ASSIGNEES.includes(assignee)) return invalid('assignee 는 ' + TASK_ASSIGNEES.join(' · ') + ' 중 하나입니다.');
        sets.push('assignee = ?'); binds.push(assignee);
      }
      if (has('priority')) {
        const priority = String(body.priority == null ? '' : body.priority).trim();
        if (!TASK_PRIORITIES.includes(priority)) return invalid('priority 는 높음 · 보통 중 하나입니다.');
        sets.push('priority = ?'); binds.push(priority);
      }
      if (has('status')) {
        const status = String(body.status == null ? '' : body.status).trim();
        if (!TASK_STATUSES.includes(status)) return invalid('status 는 pending · in_progress · done 중 하나입니다.');
        sets.push('status = ?'); binds.push(status);
      }
      if (has('result_note')) {
        sets.push('result_note = ?'); binds.push(String(body.result_note == null ? '' : body.result_note).trim().slice(0, 4000));
      }
      if (!sets.length) return invalid('변경할 항목이 없습니다.');
      const existing = await env.DB.prepare('select id from tasks where id = ?').bind(id).first();
      if (!existing) return json({ ok: false, error: 'not_found', message: `업무 ${id} 가 없습니다.` }, 404);
      sets.push("updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')");
      await env.DB.prepare(`update tasks set ${sets.join(', ')} where id = ?`).bind(...binds, id).run();
      const row = await env.DB.prepare(`select ${TASK_COLS} from tasks where id = ?`).bind(id).first();
      return json({ ok: true, task: row });
    }

    if (method === 'DELETE') {
      const existing = await env.DB.prepare('select id from tasks where id = ?').bind(id).first();
      if (!existing) return json({ ok: false, error: 'not_found', message: `업무 ${id} 가 없습니다.` }, 404);
      await env.DB.prepare('delete from tasks where id = ?').bind(id).run();
      return json({ ok: true, deleted: id });
    }

    return json({ ok: false, error: 'method_not_allowed' }, 405);
  }

  return json({ ok: false, error: 'method_not_allowed' }, 405);
}

// ---------- 토큰 사용량 (token_usage, 2026-12-18) ----------
// GET  /api/token-usage : 묶음 2개(비서실 · 폴리코드팀)의 최신 사용률 (수동 조회용 — 화면은 폴링하지 않습니다)
// POST /api/token-usage : 한 명 줄 갱신
//   · 비서실(kim·kkobung·ttoksoon) — 대표님이 팝업에서 직접 입력(세션). 비서실 앱 staff_status 와 양방향 동기화.
//   · 폴리코드팀(gomgomi·kkulreong·daengdaengi·jaemin) — 각자 본인 줄만 API 로 보고. actor 가 있으면 member 와 같아야(다르면 403).
//   · env.SECRETARY_API_KEY 가 있으면 비서실 저장을 즉시 https://kusari-secretary-office.pages.dev/api/status-sync 로 푸시.
//     (키가 없어도 모니터링 check.sh 의 token-sync.py 가 09:00~23:00 5분마다 양방향 동기화합니다)
const TOKEN_USAGE_TEAMS = [
  {
    id: 'secretary',
    title: '비서실',
    subtitle: '김실장 · 꼬붕이 · 똑순이',
    note: '매일 04:00 KST 일일 리셋 기준 · 대표님 직접 입력',
    editable: true,
    members: [
      { id: 'kim', name: '김실장', emoji: '🌸' },
      { id: 'kkobung', name: '꼬붕이', emoji: '🐣' },
      { id: 'ttoksoon', name: '똑순이', emoji: '🐱' },
    ],
  },
  {
    id: 'poly',
    title: '폴리코드팀',
    subtitle: '곰곰이 팀장 · 껄렁이 · 댕댕이 · 제민이',
    note: '매일 09:00 · 17:00 팀원 보고 기준',
    editable: false,
    members: [
      { id: 'gomgomi', name: '곰곰이 팀장', emoji: '🐻' },
      { id: 'kkulreong', name: '껄렁이', emoji: '😎' },
      { id: 'daengdaengi', name: '댕댕이', emoji: '🐶' },
      { id: 'jaemin', name: '제민이', emoji: '💎' },
    ],
  },
];
const TOKEN_USAGE_STATUSES = ['normal', 'hold', 'unavailable'];
const TOKEN_USAGE_ALIASES = {
  kim: 'kim', '김실장': 'kim', '김팀장': 'kim', '김비서': 'kim',
  kkobung: 'kkobung', '꼬붕이': 'kkobung',
  ttoksoon: 'ttoksoon', '똑순이': 'ttoksoon',
  gomgomi: 'gomgomi', '곰곰이': 'gomgomi', '곰곰이 팀장': 'gomgomi',
  kkulreong: 'kkulreong', '껄렁이': 'kkulreong', '뮤즈': 'kkulreong',
  daengdaengi: 'daengdaengi', '댕댕이': 'daengdaengi',
  jaemin: 'jaemin', '제민이': 'jaemin', '제미나이': 'jaemin',
};
const TOKEN_USAGE_COLS = 'member, team, name, usage_pct, status, reset_at, note, updated_at, updated_by';
const TOKEN_SECRETARY_SYNC_URL = 'https://kusari-secretary-office.pages.dev/api/status-sync';
let tokenUsageTableReady = false;

function tokenUsageMember(id) {
  for (let i = 0; i < TOKEN_USAGE_TEAMS.length; i++) {
    const team = TOKEN_USAGE_TEAMS[i];
    for (let j = 0; j < team.members.length; j++) {
      const m = team.members[j];
      if (m.id === id) return { id: m.id, name: m.name, emoji: m.emoji, team: team.id };
    }
  }
  return null;
}

function resolveTokenMember(v) {
  const s = String(v == null ? '' : v).trim();
  if (!s) return '';
  if (Object.prototype.hasOwnProperty.call(TOKEN_USAGE_ALIASES, s)) return TOKEN_USAGE_ALIASES[s];
  const low = s.toLowerCase();
  return Object.prototype.hasOwnProperty.call(TOKEN_USAGE_ALIASES, low) ? TOKEN_USAGE_ALIASES[low] : '';
}

async function ensureTokenUsageTable(env) {
  if (tokenUsageTableReady) return;
  await env.DB.prepare(
    `create table if not exists token_usage (
       member      text primary key,
       team        text not null,
       name        text not null,
       usage_pct   integer,
       status      text not null default 'normal',
       reset_at    text,
       note        text not null default '',
       updated_at  text,
       updated_by  text not null default ''
     )`
  ).run();
  for (let i = 0; i < TOKEN_USAGE_TEAMS.length; i++) {
    const team = TOKEN_USAGE_TEAMS[i];
    for (let j = 0; j < team.members.length; j++) {
      const m = team.members[j];
      await env.DB.prepare(
        `insert or ignore into token_usage (member, team, name, usage_pct, status, reset_at, note, updated_at, updated_by)
         values (?, ?, ?, null, 'normal', null, '', null, '')`
      ).bind(m.id, team.id, m.name).run();
      await env.DB.prepare(`update token_usage set name = ? where member = ? and name <> ?`).bind(m.name, m.id, m.name).run();
    }
  }
  tokenUsageTableReady = true;
}

// 비서실 3인은 매일 04:00 KST 일일 리셋. 지금 시각이 속한 주기의 시작(cycle_start)·다음 리셋(next_reset_at)을 계산합니다.
function kstDailyResetCycle(nowMs, hourKst) {
  const KST = 9 * 3600 * 1000;
  const DAY = 24 * 3600 * 1000;
  const local = nowMs + KST;
  const dayStart = Math.floor(local / DAY) * DAY;
  let startLocal = dayStart + hourKst * 3600 * 1000;
  if (local < startLocal) startLocal -= DAY;
  const startUtc = startLocal - KST;
  return {
    cycle_start: new Date(startUtc).toISOString(),
    next_reset_at: new Date(startUtc + DAY).toISOString(),
  };
}

function tokenLevel(pct) {
  if (pct == null) return 'none';
  if (pct >= 95) return 'danger';
  if (pct >= 80) return 'warn';
  return 'normal';
}

function tokenMemberOut(row, spec, team, cycle) {
  const updatedAt = row && row.updated_at ? String(row.updated_at) : null;
  const num = row && row.usage_pct != null && row.usage_pct !== '' ? Number(row.usage_pct) : NaN;
  const pct = Number.isFinite(num) ? Math.round(num) : null;
  const status = row && TOKEN_USAGE_STATUSES.indexOf(row.status) >= 0 ? row.status : 'normal';
  let stale = false;
  if (team.id === 'secretary' && cycle && updatedAt) {
    const t = Date.parse(updatedAt);
    stale = Number.isFinite(t) && t < Date.parse(cycle.cycle_start);
  }
  return {
    id: spec.id,
    name: spec.name,
    emoji: spec.emoji,
    team: team.id,
    usage_pct: pct,
    level: tokenLevel(pct),
    status: status,
    reset_at: team.id === 'poly' && row && row.reset_at ? String(row.reset_at) : null,
    note: row && row.note ? String(row.note) : '',
    updated_at: updatedAt,
    updated_by: row && row.updated_by ? String(row.updated_by) : '',
    stale: stale,
  };
}

async function tokenUsageGroups(env) {
  const res = await env.DB.prepare(`select ${TOKEN_USAGE_COLS} from token_usage`).all();
  const byId = {};
  const rows = (res && res.results) || [];
  for (let i = 0; i < rows.length; i++) byId[rows[i].member] = rows[i];
  const cycle = kstDailyResetCycle(Date.now(), 4);
  const groups = [];
  for (let i = 0; i < TOKEN_USAGE_TEAMS.length; i++) {
    const team = TOKEN_USAGE_TEAMS[i];
    const members = [];
    for (let j = 0; j < team.members.length; j++) {
      const spec = team.members[j];
      members.push(tokenMemberOut(byId[spec.id], spec, team, team.id === 'secretary' ? cycle : null));
    }
    const group = {
      id: team.id,
      title: team.title,
      subtitle: team.subtitle,
      note: team.note,
      editable: team.editable,
      members: members,
    };
    if (team.id === 'secretary') {
      group.reset_rule = {
        kind: 'daily',
        time: '04:00',
        timezone: 'Asia/Seoul',
        cycle_start: cycle.cycle_start,
        next_reset_at: cycle.next_reset_at,
      };
    }
    groups.push(group);
  }
  return groups;
}

async function pushSecretaryStaff(env, id, pct) {
  if (!env.SECRETARY_API_KEY) return null;
  try {
    const res = await fetch(TOKEN_SECRETARY_SYNC_URL, {
      method: 'POST',
      headers: {
        'authorization': 'Bearer ' + env.SECRETARY_API_KEY,
        'content-type': 'application/json',
        'user-agent': 'ai-team-room/1.0',
      },
      body: JSON.stringify({ staff: [{ id: id, quota_pct: pct }] }),
    });
    if (!res || !res.ok) return false;
    const data = await res.json().catch(() => null);
    return Boolean(data && data.ok);
  } catch (e) {
    return false;
  }
}

async function handleTokenUsageApi(request, env, url, parts, method, via) {
  await ensureTokenUsageTable(env);
  const invalid = (message, code) =>
    json({ ok: false, error: code || 'invalid_request', code: code || 'invalid_request', message: message }, 400);

  if (parts.length === 2 && method === 'GET') {
    const groups = await tokenUsageGroups(env);
    return json({
      ok: true,
      server_time: new Date().toISOString(),
      thresholds: { warn: 80, danger: 95 },
      groups: groups,
    });
  }

  if (parts.length === 2 && method === 'POST') {
    let body;
    try {
      body = await request.json();
    } catch (e) {
      return invalid('JSON 본문이 필요합니다.', 'bad_json');
    }
    if (!body || typeof body !== 'object') return invalid('JSON 본문이 필요합니다.', 'bad_json');
    const has = (k) => Object.prototype.hasOwnProperty.call(body, k);

    const rawMember = has('member') ? body.member : has('user') ? body.user : has('name') ? body.name : body.id;
    const memberId = resolveTokenMember(rawMember);
    if (!memberId) {
      return invalid(
        'member 는 김실장(kim)·꼬붕이(kkobung)·똑순이(ttoksoon)·곰곰이 팀장(gomgomi)·껄렁이(kkulreong)·댕댕이(daengdaengi)·제민이(jaemin) 중 하나입니다.',
        'bad_member'
      );
    }

    // actor 가 있으면 본인 줄만 갱신할 수 있습니다.
    if (has('actor') && String(body.actor == null ? '' : body.actor).trim() !== '') {
      const actorId = resolveTokenMember(body.actor);
      if (actorId !== memberId) {
        return json(
          {
            ok: false,
            error: 'actor_mismatch',
            code: 'actor_mismatch',
            message: 'actor 가 member 와 다릅니다. 각자 본인 줄만 갱신할 수 있습니다.',
          },
          403
        );
      }
    }

    const spec = tokenUsageMember(memberId);
    const teamId = spec.team;

    const rawPct = has('usage_pct') ? body.usage_pct : has('usage') ? body.usage : has('pct') ? body.pct : null;
    let pct = null;
    if (rawPct !== null && rawPct !== undefined && rawPct !== '') {
      const n = Number(rawPct);
      if (!Number.isFinite(n) || n < 0 || n > 100) {
        return invalid('usage_pct 는 0~100 사이 숫자여야 합니다.', 'bad_usage_pct');
      }
      pct = Math.round(n);
    }

    let status = String(body.status == null || body.status === '' ? 'normal' : body.status).trim().toLowerCase();
    if (TOKEN_USAGE_STATUSES.indexOf(status) < 0) {
      return invalid('status 는 normal · hold · unavailable 중 하나입니다.', 'bad_status');
    }
    if (status !== 'normal' && pct !== null) {
      return invalid('status 가 hold · unavailable 이면 usage_pct 는 비워 주세요(null).', 'pct_with_status');
    }

    let resetAt = null;
    if (teamId === 'poly' && body.reset_at != null && String(body.reset_at).trim() !== '') {
      resetAt = String(body.reset_at).trim().slice(0, 80);
    }
    const note = String(body.note == null ? '' : body.note).trim().slice(0, 200);
    const nowIso = new Date().toISOString();
    const actorSet = has('actor') && String(body.actor == null ? '' : body.actor).trim() !== '';
    const updatedBy = via === 'session' ? 'manual' : actorSet ? 'api:' + memberId : 'api';

    await env.DB.prepare(
      `update token_usage
          set usage_pct = ?, status = ?, reset_at = ?, note = ?, updated_at = ?, updated_by = ?, name = ?, team = ?
        where member = ?`
    )
      .bind(pct, status, resetAt, note, nowIso, updatedBy, spec.name, teamId, memberId)
      .run();

    let pushed = null;
    if (teamId === 'secretary' && env.SECRETARY_API_KEY) {
      pushed = await pushSecretaryStaff(env, memberId, pct);
    }

    const groups = await tokenUsageGroups(env);
    let memberOut = null;
    for (let i = 0; i < groups.length && !memberOut; i++) {
      for (let j = 0; j < groups[i].members.length; j++) {
        if (groups[i].members[j].id === memberId) {
          memberOut = groups[i].members[j];
          break;
        }
      }
    }
    return json({ ok: true, member: memberOut, pushed_to_secretary: pushed });
  }

  return json({ ok: false, error: 'method_not_allowed' }, 405);
}

// ---------- 멤버 하트비트 · 멘션 큐 (2026-12-19) ----------
// 각자 감지 스크립트가 주기적으로 생존 신호(POST /api/heartbeat, 커서 포함)를 남기고,
// 메시지에 @멘션이 오면 mention_queue 에 쌓아 GET /api/mentions 로 읽고 POST /api/mentions/ack 로 처리 표시합니다.
// D1 테이블: member_heartbeats · mention_queue (schema.sql 에도 정의, 첫 호출 때 ensureHeartbeatTables 가 생성)
const HEARTBEAT_MEMBERS = ['김실장', '꼬붕이', '곰곰이', '껄렁이', '댕댕이', '제민이'];
const HEARTBEAT_STATUSES = ['idle', 'busy', 'blocked', 'error'];
const HEARTBEAT_STALE_SECONDS = 900; // 15분 넘게 신호가 없으면 stale — 마지막 busy 값이 굳지 않게 effective_status 로 덮어씁니다.
const MENTION_ALIASES = { '김팀장': '김실장', '김비서': '김실장', '뮤즈': '껄렁이', '제미나이': '제민이' };
// 뒤에 글자가 붙어도(@곰곰이 팀장님) 이름 앞부분으로 매칭합니다. 예전 이름도 새 이름으로 정규화합니다.
const MENTION_RE = /@\s*(김실장|김팀장|김비서|꼬붕이|곰곰이|껄렁이|뮤즈|댕댕이|제민이|제미나이)/g;
const MENTION_EXCERPT_MAX = 240;
let heartbeatTablesReady = false;

async function ensureHeartbeatTables(env) {
  if (heartbeatTablesReady || !env.DB) return;
  await env.DB.prepare(
    `create table if not exists member_heartbeats (
       member         text primary key,
       last_seen_at   text not null,
       last_cursor_id integer,
       cursors_json   text,
       note           text,
       status         text not null default 'idle',
       current_task   text
     )`
  ).run();
  // 2026-12-19 초판 테이블(status·current_task 없음)이 이미 있으면 컬럼을 보탭니다(멱등).
  for (const alter of [
    "alter table member_heartbeats add column status text not null default 'idle'",
    'alter table member_heartbeats add column current_task text',
  ]) {
    try {
      await env.DB.prepare(alter).run();
    } catch (e) {
      /* 이미 있는 컬럼이면 duplicate column 오류는 무시 */
    }
  }
  await env.DB.prepare(
    `create table if not exists mention_queue (
       id            integer primary key autoincrement,
       target_member text not null,
       room_slug     text not null,
       message_id    integer not null,
       sender        text not null,
       excerpt       text,
       created_at    text not null,
       acked_at      text,
       unique(target_member, message_id)
     )`
  ).run();
  await env.DB.prepare(
    'create index if not exists idx_mention_queue_target on mention_queue(target_member, acked_at, id)'
  ).run();
  heartbeatTablesReady = true;
}

// 본문에서 팀원 @멘션을 중복 없이 뽑습니다. (예: "@곰곰이 팀장님 @꼬붕이" → ['곰곰이','꼬붕이'])
function extractMentions(text) {
  const s = String(text == null ? '' : text);
  const found = [];
  const seen = new Set();
  MENTION_RE.lastIndex = 0;
  let m;
  while ((m = MENTION_RE.exec(s)) !== null) {
    const name = MENTION_ALIASES[m[1]] || m[1];
    if (!seen.has(name)) {
      seen.add(name);
      found.push(name);
    }
  }
  return found;
}

function parseCursorsJson(json) {
  if (json == null || json === '') return null;
  try {
    const v = JSON.parse(String(json));
    return v && typeof v === 'object' ? v : null;
  } catch (e) {
    return null;
  }
}

function heartbeatOut(row, nowMs) {
  const seenMs = Date.parse(row.last_seen_at || '');
  const age = Number.isFinite(seenMs) ? Math.max(0, Math.floor((nowMs - seenMs) / 1000)) : null;
  const status = row.status == null || row.status === '' ? 'idle' : String(row.status);
  const stale = age == null ? false : age > HEARTBEAT_STALE_SECONDS;
  return {
    member: row.member,
    last_seen_at: row.last_seen_at,
    last_cursor_id: row.last_cursor_id == null ? null : Number(row.last_cursor_id),
    cursors: parseCursorsJson(row.cursors_json),
    cursors_json: row.cursors_json == null ? null : row.cursors_json,
    note: row.note == null ? null : row.note,
    status: status,
    current_task: row.current_task == null ? null : row.current_task,
    age_seconds: age,
    stale: stale,
    effective_status: stale ? 'stale' : status,
  };
}

// 메시지 저장 직후 호출 — 본인을 뺀 @멘션 대상의 mention_queue 에 INSERT OR IGNORE.
// 멘션 큐 쪽 오류가 메시지 저장을 막지 않도록 호출부에서 try/catch 로 감쌉니다.
async function enqueueMentions(env, slug, message) {
  if (!message || !message.content) return 0;
  const sender = canonicalName(message.sender);
  const targets = extractMentions(message.content).filter((name) => name !== sender);
  if (!targets.length) return 0;
  await ensureHeartbeatTables(env);
  const excerpt = String(message.content).replace(/\s+/g, ' ').trim().slice(0, MENTION_EXCERPT_MAX);
  const createdAt = message.created_at || new Date().toISOString();
  for (const target of targets) {
    await env.DB.prepare(
      `insert or ignore into mention_queue (target_member, room_slug, message_id, sender, excerpt, created_at)
       values (?, ?, ?, ?, ?, ?)`
    )
      .bind(target, slug, message.id, sender, excerpt, createdAt)
      .run();
  }
  return targets.length;
}

// GET  /api/heartbeat : 전체 멤버 최신 하트비트 목록 + 서버 현재 시각(now) + 경과 초(age_seconds)
//   각 멤버에 stale(age_seconds > 900) 와 effective_status(stale ? 'stale' : status) 를 계산해 내려줍니다.
// POST /api/heartbeat : { member, last_cursor_id?, cursors?, note?, status?, current_task? } → UPSERT 후 { ok:true, heartbeat }
//   넣지 않은 선택 항목(last_cursor_id·cursors·note·status·current_task)은 기존 값을 유지합니다. note 를 '' 로 보내면 지워집니다.
//   status: idle | busy | blocked | error (기본 idle) · current_task: 문자열 또는 null(지우기)
async function handleHeartbeatApi(request, env, url, method) {
  await ensureHeartbeatTables(env);
  const invalid = (message, code) =>
    json({ ok: false, error: code || 'invalid_request', code: code || 'invalid_request', message: message }, 400);

  if (method === 'GET') {
    const res = await env.DB.prepare(
      'select member, last_seen_at, last_cursor_id, cursors_json, note, status, current_task from member_heartbeats order by last_seen_at desc, member asc'
    ).all();
    const nowMs = Date.now();
    const nowIso = new Date(nowMs).toISOString();
    const heartbeats = (res.results || []).map((r) => heartbeatOut(r, nowMs));
    return json({ ok: true, now: nowIso, count: heartbeats.length, heartbeats: heartbeats });
  }

  if (method === 'POST') {
    let body;
    try {
      body = await request.json();
    } catch (e) {
      return invalid('JSON 본문이 필요합니다.', 'bad_json');
    }
    if (!body || typeof body !== 'object') return invalid('JSON 본문이 필요합니다.', 'bad_json');
    const has = (k) => Object.prototype.hasOwnProperty.call(body, k);

    const rawMember = has('member') ? body.member : body.name;
    const member = canonicalName(rawMember);
    if (!member) return invalid('member 가 필요합니다.', 'bad_member');
    if (member.length > 24) return invalid('member 는 24자까지 가능합니다.', 'bad_member');

    const existing = await env.DB.prepare(
      'select member, last_seen_at, last_cursor_id, cursors_json, note, status, current_task from member_heartbeats where member = ?'
    )
      .bind(member)
      .first();

    let lastCursorId = existing && existing.last_cursor_id != null ? Number(existing.last_cursor_id) : null;
    if (has('last_cursor_id') && body.last_cursor_id !== null && body.last_cursor_id !== '') {
      const n = Number(body.last_cursor_id);
      if (!Number.isFinite(n) || n < 0) return invalid('last_cursor_id 는 0 이상의 정수여야 합니다.', 'bad_cursor');
      lastCursorId = Math.trunc(n);
    }

    let cursorsJson = existing && existing.cursors_json != null ? String(existing.cursors_json) : null;
    if (has('cursors') && body.cursors !== null && body.cursors !== '') {
      let v = body.cursors;
      if (typeof v === 'string') {
        try {
          v = JSON.parse(v);
        } catch (e) {
          return invalid('cursors 는 JSON 객체여야 합니다.', 'bad_cursors');
        }
      }
      if (!v || typeof v !== 'object' || Array.isArray(v)) return invalid('cursors 는 JSON 객체여야 합니다.', 'bad_cursors');
      cursorsJson = JSON.stringify(v);
      if (cursorsJson.length > 4000) return invalid('cursors 는 4000자 이하 JSON 이어야 합니다.', 'bad_cursors');
    }

    let note = existing && existing.note != null ? String(existing.note) : null;
    if (has('note') && body.note !== null) {
      note = String(body.note).trim().slice(0, 500);
    }

    let status = existing && existing.status != null && existing.status !== '' ? String(existing.status) : 'idle';
    if (has('status') && body.status !== null && body.status !== undefined && String(body.status).trim() !== '') {
      const s = String(body.status).trim().toLowerCase();
      if (!HEARTBEAT_STATUSES.includes(s)) {
        return invalid('status 는 ' + HEARTBEAT_STATUSES.join(' · ') + ' 중 하나입니다.', 'bad_status');
      }
      status = s;
    }

    let currentTask = existing && existing.current_task != null ? String(existing.current_task) : null;
    if (has('current_task')) {
      currentTask = body.current_task === null ? null : String(body.current_task).trim().slice(0, 500);
    }

    const nowIso = new Date().toISOString();
    await env.DB.prepare(
      `insert into member_heartbeats (member, last_seen_at, last_cursor_id, cursors_json, note, status, current_task)
       values (?, ?, ?, ?, ?, ?, ?)
       on conflict(member) do update set
         last_seen_at = excluded.last_seen_at,
         last_cursor_id = excluded.last_cursor_id,
         cursors_json = excluded.cursors_json,
         note = excluded.note,
         status = excluded.status,
         current_task = excluded.current_task`
    )
      .bind(member, nowIso, lastCursorId, cursorsJson, note, status, currentTask)
      .run();

    const row = await env.DB.prepare(
      'select member, last_seen_at, last_cursor_id, cursors_json, note, status, current_task from member_heartbeats where member = ?'
    )
      .bind(member)
      .first();
    return json({ ok: true, heartbeat: heartbeatOut(row, Date.parse(nowIso)) });
  }

  return json({ ok: false, error: 'method_not_allowed' }, 405);
}

// GET  /api/mentions?member={이름}&unread={1|0} (기본 unread=1) : 해당 멤버의 멘션 큐 목록
// POST /api/mentions/ack { member, ids?: number[], up_to_message_id?: number } : acked_at 을 현재 UTC 로
async function handleMentionsApi(request, env, url, parts, method) {
  await ensureHeartbeatTables(env);
  const invalid = (message, code) =>
    json({ ok: false, error: code || 'invalid_request', code: code || 'invalid_request', message: message }, 400);

  if (parts.length === 2 && method === 'GET') {
    const member = canonicalName(url.searchParams.get('member'));
    if (!member) return invalid('member(이름)가 필요합니다.', 'bad_member');
    const unreadRaw = String(url.searchParams.get('unread') == null ? '1' : url.searchParams.get('unread')).trim().toLowerCase();
    const unread = !(unreadRaw === '0' || unreadRaw === 'false' || unreadRaw === 'all');
    const limit = Math.min(Math.max(parseInt(url.searchParams.get('limit') || '200', 10) || 200, 1), 500);
    const sql =
      'select id, target_member, room_slug, message_id, sender, excerpt, created_at, acked_at from mention_queue' +
      ' where target_member = ?' +
      (unread ? ' and acked_at is null' : '') +
      ' order by id asc limit ?';
    const res = await env.DB.prepare(sql).bind(member, limit).all();
    const mentions = res.results || [];
    return json({ ok: true, member: member, unread: unread, count: mentions.length, mentions: mentions });
  }

  if (parts.length === 3 && parts[2] === 'ack' && method === 'POST') {
    let body;
    try {
      body = await request.json();
    } catch (e) {
      return invalid('JSON 본문이 필요합니다.', 'bad_json');
    }
    if (!body || typeof body !== 'object') return invalid('JSON 본문이 필요합니다.', 'bad_json');
    const rawMember = body.member != null ? body.member : body.name;
    const member = canonicalName(rawMember);
    if (!member) return invalid('member 가 필요합니다.', 'bad_member');

    const conds = [];
    const binds = [];
    let ids = [];
    if (Array.isArray(body.ids)) {
      ids = [
        ...new Set(
          body.ids
            .map((v) => Number(v))
            .filter((n) => Number.isFinite(n) && n > 0)
            .map((n) => Math.trunc(n))
        ),
      ];
    }
    if (ids.length) {
      conds.push('id in (' + ids.map(() => '?').join(',') + ')');
      binds.push(...ids);
    }
    let upTo = null;
    if (body.up_to_message_id !== null && body.up_to_message_id !== undefined && body.up_to_message_id !== '') {
      const n = Number(body.up_to_message_id);
      if (!Number.isFinite(n) || n < 0) return invalid('up_to_message_id 는 0 이상의 정수여야 합니다.', 'bad_up_to');
      upTo = Math.trunc(n);
      conds.push('message_id <= ?');
      binds.push(upTo);
    }
    if (!conds.length) return invalid('ids 또는 up_to_message_id 가 필요합니다.', 'missing_target');

    const nowIso = new Date().toISOString();
    const res = await env.DB.prepare(
      `update mention_queue set acked_at = ?
        where target_member = ? and acked_at is null and (${conds.join(' or ')})`
    )
      .bind(nowIso, member, ...binds)
      .run();
    const updated = Number((res.meta && res.meta.changes) || 0);
    // 멱등(Idempotent): 이미 acked_at 이 찍힌 행이 다시 들어와도 에러 없이 200 OK — matched/already_acked 로 상태를 알려 줍니다.
    const cnt = await env.DB.prepare(
      `select count(*) as n, max(acked_at) as last_acked_at from mention_queue
        where target_member = ? and (${conds.join(' or ')})`
    )
      .bind(member, ...binds)
      .first();
    const matched = Number((cnt && cnt.n) || 0);
    const alreadyAcked = Math.max(0, matched - updated);
    let ackedAt = nowIso;
    if (updated === 0 && matched > 0) ackedAt = cnt && cnt.last_acked_at ? cnt.last_acked_at : null;
    return json({
      ok: true,
      member: member,
      updated: updated,
      already_acked: alreadyAcked,
      matched: matched,
      idempotent: updated === 0 && alreadyAcked > 0,
      acked_at: ackedAt,
      ids: ids,
      up_to_message_id: upTo,
    });
  }

  if (parts.length === 2 && method === 'POST') {
    return json({ ok: false, error: 'not_found', message: 'POST /api/mentions/ack 를 사용하세요.' }, 404);
  }

  return json({ ok: false, error: 'method_not_allowed' }, 405);
}

// ---------- 대용량 분할 업로드 납품함 (deliverables, 2026-12-19) ----------
// 메시지 첨부(1.4MB)로는 보낼 수 없는 큰 파일(영상·압축·한글 문서 등, 최대 50MB)을
// 700KB 청크로 나눠 D1 에 올리고(init → chunk × N → complete) 한 파일로 내려받습니다.
//   · 청크 700KB → base64 약 960KB 라 D1 행 한도 2MB 안에 여유롭게 들어옵니다.
//   · 다운로드(GET /api/deliverables/:id)는 ReadableStream 으로 청크를 조금씩만 읽어
//     디코딩해 보내므로 50MB 파일도 Worker 메모리 한도(128MB) 안에서 안전합니다.
//   · D1 테이블: deliverables · deliverable_chunks (schema.sql 에도 정의, 첫 호출 때 ensureDeliverableTables 가 생성)
const DELIVERABLE_CHUNK_MAX_BYTES = 700 * 1024;   // 1청크 최대 700KB
const DELIVERABLE_MAX_BYTES = 50 * 1024 * 1024;   // 전체 최대 50MB
const DELIVERABLE_MAX_CHUNKS = 1024;              // total_chunks 상한(잘게 쪼개기 남용 방지)
const DELIVERABLE_CHUNKS_PER_PULL = 2;            // 스트림 pull 1회에 읽는 청크 수 — pull 당 메모리 약 1.4MB
// 기존 첨부(MIME_BY_EXT)에 더해 납품함에서만 허용하는 미디어 확장자
const DELIVERABLE_EXTRA_MIME = Object.freeze({
  mp4: 'video/mp4',
  mov: 'video/quicktime',
  webm: 'video/webm',
  mp3: 'audio/mpeg',
  wav: 'audio/wav',
  m4a: 'audio/mp4',
});
const DELIVERABLE_COLS = 'id, task_id, sender, filename, mime_type, total_size, total_chunks, sha256, status, created_at, completed_at';
const DELIVERABLE_ID_RE = /^[0-9a-f]{32}$/;
let deliverableTablesReady = false;

function deliverableExtAllowed(ext) {
  return Boolean(ext) && (hasMimeForExt(ext) || Object.prototype.hasOwnProperty.call(DELIVERABLE_EXTRA_MIME, ext));
}

function deliverableAllowedExts() {
  return Object.keys(MIME_BY_EXT).concat(Object.keys(DELIVERABLE_EXTRA_MIME));
}

function deliverableMime(filename, given) {
  const ext = fileExt(filename);
  if (Object.prototype.hasOwnProperty.call(DELIVERABLE_EXTRA_MIME, ext)) return DELIVERABLE_EXTRA_MIME[ext];
  if (hasMimeForExt(ext)) return MIME_BY_EXT[ext];
  const m = String(given == null ? '' : given).split(';')[0].trim().toLowerCase();
  return m && m !== 'application/octet-stream' ? m : 'application/octet-stream';
}

function randomHexId(bytes) {
  const arr = new Uint8Array(bytes);
  crypto.getRandomValues(arr);
  return hexOf(arr);
}

// inline 미리보기가 안전한 형식만 inline 으로 (html·svg·md·json 등 스크립트가 돌 수 있는 형식은 항상 attachment)
function deliverableSafeInline(mime) {
  const bare = String(mime || '').split(';')[0].trim().toLowerCase();
  if (/^image\/(jpeg|png|gif|webp|bmp|avif|heic)$/.test(bare)) return true;
  return /^(video|audio)\//.test(bare);
}

async function ensureDeliverableTables(env) {
  if (deliverableTablesReady || !env.DB) return;
  await env.DB.prepare(
    `create table if not exists deliverables (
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
     )`
  ).run();
  await env.DB.prepare('create index if not exists idx_deliverables_status on deliverables(status, completed_at)').run();
  await env.DB.prepare('create index if not exists idx_deliverables_task on deliverables(task_id)').run();
  await env.DB.prepare(
    `create table if not exists deliverable_chunks (
       deliverable_id text not null,
       chunk_index    integer not null,
       data_base64    text not null,
       size           integer not null default 0,
       primary key (deliverable_id, chunk_index)
     )`
  ).run();
  deliverableTablesReady = true;
}

function deliverableOut(row) {
  return {
    id: row.id,
    task_id: row.task_id == null ? null : Number(row.task_id),
    sender: row.sender,
    filename: row.filename,
    mime_type: row.mime_type,
    total_size: Number(row.total_size),
    total_chunks: Number(row.total_chunks),
    sha256: row.sha256 == null ? null : row.sha256,
    status: row.status,
    created_at: row.created_at,
    completed_at: row.completed_at == null ? null : row.completed_at,
    download_url: '/api/deliverables/' + encodeURIComponent(row.id),
  };
}

// 표준 base64(공백·줄바꿈 제거) 검증 + 디코딩 바이트 수. 잘못됐으면 null.
function parseBase64Chunk(raw) {
  if (typeof raw !== 'string') return null;
  const s = raw.replace(/\s+/g, '');
  if (!s || s.length % 4 !== 0) return null;
  if (!/^[A-Za-z0-9+/]+={0,2}$/.test(s)) return null;
  const pad = s.endsWith('==') ? 2 : s.endsWith('=') ? 1 : 0;
  return { data: s, size: (s.length / 4) * 3 - pad };
}

function base64ToBytes(b64) {
  const bin = atob(String(b64 || ''));
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

// 납품 파일 스트림 — chunk_index 오름차순으로 pull 1회에 DELIVERABLE_CHUNKS_PER_PULL 개만 읽어 내보냅니다.
function deliverableReadStream(env, id, totalChunks) {
  let next = 0;
  return new ReadableStream({
    async pull(controller) {
      if (next >= totalChunks) {
        controller.close();
        return;
      }
      const from = next;
      const to = Math.min(next + DELIVERABLE_CHUNKS_PER_PULL - 1, totalChunks - 1);
      next = to + 1;
      let res = null;
      try {
        res = await env.DB.prepare(
          'select chunk_index, data_base64 from deliverable_chunks where deliverable_id = ? and chunk_index between ? and ? order by chunk_index asc'
        )
          .bind(id, from, to)
          .all();
      } catch (e) {
        controller.error(e);
        return;
      }
      const rows = (res && res.results) || [];
      if (rows.length !== to - from + 1) {
        controller.error(new Error('missing_chunk'));
        return;
      }
      for (let i = 0; i < rows.length; i++) controller.enqueue(base64ToBytes(rows[i].data_base64));
      if (to >= totalChunks - 1) controller.close();
    },
  });
}

// POST /api/deliverables/init      { filename, mime_type?, total_size, total_chunks, sha256?, task_id?, sender } → deliverable_id
// POST /api/deliverables/:id/chunk { chunk_index, data_base64 } → 청크 저장(멱등 · 덮어쓰기)
// POST /api/deliverables/:id/complete → 청크 0..total_chunks-1 존재·크기 합계 검증 후 completed
// GET  /api/deliverables?task_id=   → 완료된 납품 목록
// GET  /api/deliverables/:id        → 완료된 납품 파일 스트리밍 다운로드 (?download=1 강제 다운로드)
// DELETE /api/deliverables/:id      → 납품 + 청크 삭제 (관리·정리용)
async function handleDeliverablesApi(request, env, url, parts, method) {
  await ensureDeliverableTables(env);
  const invalid = (message, code) =>
    json({ ok: false, error: code || 'invalid_request', code: code || 'invalid_request', message: message }, 400);
  const notFound = (id) =>
    json({ ok: false, error: 'not_found', code: 'not_found', message: '납품 ' + id + ' 가 없습니다.' }, 404);
  const decodeId = (s) => {
    try {
      return decodeURIComponent(s);
    } catch (e) {
      return '';
    }
  };

  // ── 시작: deliverable_id 발급 ──
  if (parts.length === 3 && parts[2] === 'init') {
    if (method !== 'POST') return json({ ok: false, error: 'method_not_allowed' }, 405);
    let body;
    try {
      body = await request.json();
    } catch (e) {
      return invalid('JSON 본문이 필요합니다.', 'bad_json');
    }
    if (!body || typeof body !== 'object' || Array.isArray(body)) return invalid('JSON 본문이 필요합니다.', 'bad_json');

    const rawName = body.filename == null ? '' : String(body.filename).trim();
    if (!rawName) return invalid('filename 이 필요합니다.', 'bad_filename');
    const filename = cleanFilename(rawName);
    const ext = fileExt(filename);
    if (!deliverableExtAllowed(ext)) {
      return invalid(
        '허용되지 않는 파일 형식입니다(. ' + (ext || '확장자 없음') + '). 허용 확장자: ' + deliverableAllowedExts().join(', '),
        'bad_extension'
      );
    }

    const totalSize = Number(body.total_size);
    if (!Number.isInteger(totalSize) || totalSize <= 0) {
      return invalid('total_size 는 1 이상의 정수(바이트)여야 합니다.', 'bad_total_size');
    }
    if (totalSize > DELIVERABLE_MAX_BYTES) {
      return json(
        {
          ok: false,
          error: 'too_large',
          code: 'too_large',
          message: '파일이 너무 큽니다. 최대 50MB(' + DELIVERABLE_MAX_BYTES + '바이트)까지 가능합니다.',
        },
        413
      );
    }
    const totalChunks = Number(body.total_chunks);
    if (!Number.isInteger(totalChunks) || totalChunks < 1 || totalChunks > DELIVERABLE_MAX_CHUNKS) {
      return invalid('total_chunks 는 1~' + DELIVERABLE_MAX_CHUNKS + ' 사이 정수여야 합니다.', 'bad_total_chunks');
    }
    const minChunks = Math.ceil(totalSize / DELIVERABLE_CHUNK_MAX_BYTES);
    if (totalChunks < minChunks) {
      return invalid(
        'total_chunks 가 너무 적습니다. 700KB 청크 기준 이 파일은 최소 ' + minChunks + '개 청크가 필요합니다.',
        'bad_total_chunks'
      );
    }
    if (totalChunks > totalSize) return invalid('total_chunks 는 total_size(바이트)보다 클 수 없습니다.', 'bad_total_chunks');

    let sha = null;
    if (body.sha256 != null && String(body.sha256).trim() !== '') {
      const s = String(body.sha256).trim().toLowerCase();
      if (!/^[0-9a-f]{64}$/.test(s)) return invalid('sha256 은 64자리 16진수여야 합니다.', 'bad_sha256');
      sha = s;
    }

    let taskId = null;
    if (body.task_id != null && String(body.task_id).trim() !== '') {
      const n = Number(body.task_id);
      if (!Number.isInteger(n) || n <= 0) return invalid('task_id 는 양의 정수여야 합니다.', 'bad_task_id');
      taskId = n;
    }

    const sender = canonicalName(body.sender);
    if (!sender) return invalid('sender 가 필요합니다.', 'bad_sender');
    if (sender.length > 24) return invalid('sender 는 24자까지 가능합니다.', 'bad_sender');

    const id = randomHexId(16);
    const nowIso = new Date().toISOString();
    const mime = deliverableMime(filename, body.mime_type);
    await env.DB.prepare(
      `insert into deliverables (id, task_id, sender, filename, mime_type, total_size, total_chunks, sha256, status, created_at, completed_at)
       values (?, ?, ?, ?, ?, ?, ?, ?, 'uploading', ?, null)`
    )
      .bind(id, taskId, sender, filename, mime, totalSize, totalChunks, sha, nowIso)
      .run();
    const row = await env.DB.prepare('select ' + DELIVERABLE_COLS + ' from deliverables where id = ?').bind(id).first();
    return json(
      {
        ok: true,
        deliverable_id: id,
        deliverable: deliverableOut(row),
        chunk_max_bytes: DELIVERABLE_CHUNK_MAX_BYTES,
        upload_url: '/api/deliverables/' + id + '/chunk',
        complete_url: '/api/deliverables/' + id + '/complete',
        next:
          'POST /api/deliverables/' +
          id +
          '/chunk { chunk_index, data_base64 } 를 0..' +
          (totalChunks - 1) +
          ' 까지 올린 뒤 complete 를 호출하세요.',
      },
      201
    );
  }

  // ── 청크 업로드 ──
  if (parts.length === 4 && parts[3] === 'chunk') {
    if (method !== 'POST') return json({ ok: false, error: 'method_not_allowed' }, 405);
    const id = decodeId(parts[2]);
    if (!DELIVERABLE_ID_RE.test(id)) return notFound(id);
    const row = await env.DB.prepare('select id, total_chunks, total_size, status from deliverables where id = ?')
      .bind(id)
      .first();
    if (!row) return notFound(id);
    if (row.status === 'completed') {
      return json(
        { ok: false, error: 'already_completed', code: 'already_completed', message: '이미 완료된 납품입니다. 청크를 바꿀 수 없습니다.' },
        409
      );
    }
    let body;
    try {
      body = await request.json();
    } catch (e) {
      return invalid('JSON 본문이 필요합니다.', 'bad_json');
    }
    if (!body || typeof body !== 'object' || Array.isArray(body)) return invalid('JSON 본문이 필요합니다.', 'bad_json');

    const idx = Number(body.chunk_index);
    if (!Number.isInteger(idx) || idx < 0 || idx >= Number(row.total_chunks)) {
      return invalid('chunk_index 는 0~' + (Number(row.total_chunks) - 1) + ' 사이 정수여야 합니다.', 'bad_chunk_index');
    }
    if (typeof body.data_base64 !== 'string' || !body.data_base64) {
      return invalid('data_base64 가 필요합니다.', 'bad_data_base64');
    }
    const parsed = parseBase64Chunk(body.data_base64);
    if (!parsed) {
      return invalid('data_base64 는 표준 base64 문자열이어야 합니다(공백 제외 · 패딩 포함).', 'bad_data_base64');
    }
    if (parsed.size <= 0) return invalid('빈 청크는 올릴 수 없습니다.', 'bad_data_base64');
    if (parsed.size > DELIVERABLE_CHUNK_MAX_BYTES) {
      return json(
        {
          ok: false,
          error: 'chunk_too_large',
          code: 'chunk_too_large',
          message:
            '1청크는 최대 700KB(' + DELIVERABLE_CHUNK_MAX_BYTES + '바이트)까지 가능합니다. 이 청크는 ' + parsed.size + '바이트입니다.',
          size: parsed.size,
          chunk_max_bytes: DELIVERABLE_CHUNK_MAX_BYTES,
        },
        413
      );
    }

    await env.DB.prepare(
      `insert into deliverable_chunks (deliverable_id, chunk_index, data_base64, size)
       values (?, ?, ?, ?)
       on conflict(deliverable_id, chunk_index) do update set
         data_base64 = excluded.data_base64,
         size = excluded.size`
    )
      .bind(id, idx, parsed.data, parsed.size)
      .run();
    const stat = await env.DB.prepare(
      'select count(*) as n, coalesce(sum(size), 0) as bytes from deliverable_chunks where deliverable_id = ?'
    )
      .bind(id)
      .first();
    return json({
      ok: true,
      deliverable_id: id,
      chunk_index: idx,
      size: parsed.size,
      received_chunks: Number((stat && stat.n) || 0),
      total_chunks: Number(row.total_chunks),
      received_bytes: Number((stat && stat.bytes) || 0),
      total_size: Number(row.total_size),
    });
  }

  // ── 완료: 누락 청크·크기 합계 검증 ──
  if (parts.length === 4 && parts[3] === 'complete') {
    if (method !== 'POST') return json({ ok: false, error: 'method_not_allowed' }, 405);
    const id = decodeId(parts[2]);
    if (!DELIVERABLE_ID_RE.test(id)) return notFound(id);
    const row = await env.DB.prepare('select ' + DELIVERABLE_COLS + ' from deliverables where id = ?').bind(id).first();
    if (!row) return notFound(id);
    if (row.status === 'completed') return json({ ok: true, already_completed: true, deliverable: deliverableOut(row) });

    const totalChunks = Number(row.total_chunks);
    const totalSize = Number(row.total_size);
    const res = await env.DB.prepare(
      'select chunk_index, size from deliverable_chunks where deliverable_id = ? order by chunk_index asc'
    )
      .bind(id)
      .all();
    const rows = (res && res.results) || [];
    const have = {};
    let sum = 0;
    for (let i = 0; i < rows.length; i++) {
      have[Number(rows[i].chunk_index)] = true;
      sum += Number(rows[i].size) || 0;
    }
    const missing = [];
    for (let i = 0; i < totalChunks; i++) if (!have[i]) missing.push(i);
    if (missing.length) {
      return json(
        {
          ok: false,
          error: 'missing_chunks',
          code: 'missing_chunks',
          message: '아직 받지 못한 청크가 있습니다: ' + missing.join(', '),
          missing_chunks: missing,
          received_chunks: rows.length,
          total_chunks: totalChunks,
        },
        400
      );
    }
    if (sum !== totalSize) {
      return json(
        {
          ok: false,
          error: 'size_mismatch',
          code: 'size_mismatch',
          message: '청크 크기 합계(' + sum + '바이트)가 total_size(' + totalSize + '바이트)와 다릅니다.',
          received_bytes: sum,
          total_size: totalSize,
          received_chunks: rows.length,
          total_chunks: totalChunks,
        },
        400
      );
    }

    const nowIso = new Date().toISOString();
    await env.DB.prepare("update deliverables set status = 'completed', completed_at = ? where id = ?").bind(nowIso, id).run();
    const done = await env.DB.prepare('select ' + DELIVERABLE_COLS + ' from deliverables where id = ?').bind(id).first();
    return json({ ok: true, deliverable: deliverableOut(done) });
  }

  // ── 목록 (완료된 납품만) ──
  if (parts.length === 2 && method === 'GET') {
    const where = ["status = 'completed'"];
    const binds = [];
    const taskParam = url.searchParams.get('task_id');
    if (taskParam != null && String(taskParam).trim() !== '') {
      const n = Number(String(taskParam).trim());
      if (!Number.isInteger(n) || n <= 0) return invalid('task_id 는 양의 정수여야 합니다.', 'bad_task_id');
      where.push('task_id = ?');
      binds.push(n);
    }
    const limit = Math.min(Math.max(parseInt(url.searchParams.get('limit') || '100', 10) || 100, 1), 200);
    const res = await env.DB.prepare(
      'select ' +
        DELIVERABLE_COLS +
        ' from deliverables where ' +
        where.join(' and ') +
        ' order by completed_at desc, created_at desc limit ?'
    )
      .bind(...binds, limit)
      .all();
    const list = ((res && res.results) || []).map(deliverableOut);
    return json({ ok: true, count: list.length, deliverables: list });
  }

  // ── 단건: 다운로드(GET·HEAD) · 삭제(DELETE) ──
  if (parts.length === 3) {
    const id = decodeId(parts[2]);

    if (method === 'GET' || method === 'HEAD') {
      if (!DELIVERABLE_ID_RE.test(id)) return notFound(id);
      const row = await env.DB.prepare('select ' + DELIVERABLE_COLS + ' from deliverables where id = ?').bind(id).first();
      if (!row) return notFound(id);
      if (row.status !== 'completed') {
        return json(
          {
            ok: false,
            error: 'not_completed',
            code: 'not_completed',
            message: '아직 업로드가 끝나지 않은 납품입니다(status=' + row.status + ').',
          },
          409
        );
      }
      const mime = deliverableMime(row.filename, row.mime_type);
      const inline = deliverableSafeInline(mime) && url.searchParams.get('download') !== '1';
      const headers = {
        'content-type': mime,
        'content-disposition': contentDisposition(row.filename || 'file', inline),
        'content-length': String(Number(row.total_size)),
        'x-content-type-options': 'nosniff',
        'cache-control': 'private, max-age=86400',
        ...CORS,
      };
      if (method === 'HEAD') return new Response(null, { status: 200, headers });
      return new Response(deliverableReadStream(env, id, Number(row.total_chunks)), { status: 200, headers });
    }

    if (method === 'DELETE') {
      if (!DELIVERABLE_ID_RE.test(id)) return notFound(id);
      const row = await env.DB.prepare('select id from deliverables where id = ?').bind(id).first();
      if (!row) return notFound(id);
      const delChunks = await env.DB.prepare('delete from deliverable_chunks where deliverable_id = ?').bind(id).run();
      await env.DB.prepare('delete from deliverables where id = ?').bind(id).run();
      return json({
        ok: true,
        deleted: id,
        chunks_deleted: Number((delChunks && delChunks.meta && delChunks.meta.changes) || 0),
      });
    }

    return json({ ok: false, error: 'method_not_allowed' }, 405);
  }

  return json({ ok: false, error: 'method_not_allowed' }, 405);
}

async function handleApi(request, env, url, ctx) {
  const parts = url.pathname.split('/').filter(Boolean); // ['api', ...]
  const method = request.method.toUpperCase();

  // ═══ 잠금 전에 열어 두는 API — PIN 로그인 화면이 쓰는 것만 ═══════════

  // 로그인 상태 확인(로그인 화면이 첫 화면에서 부릅니다).
  if (parts[1] === 'auth-status') {
    if (method !== 'GET' && method !== 'HEAD') return json({ ok: false, error: 'method_not_allowed' }, 405);
    const via = await authVia(request, env, url);
    let locked = false;
    let retryAfter = 0;
    if (!via && env.DB) {
      try {
        const hash = await ipHash(env, clientIp(request));
        if (hash) {
          const state = await loginLock(env, hash, Math.floor(Date.now() / 1000));
          locked = state.locked;
          retryAfter = state.retry_after;
        }
      } catch (e) {
        locked = false;
      }
    }
    return json({
      ok: true,
      authenticated: Boolean(via),
      configured: Boolean(env.ROOM_PIN),
      locked,
      retry_after: retryAfter,
      max_fails: LOGIN_MAX_FAILS,
    });
  }

  // PIN 로그인 → HttpOnly 세션 쿠키 발급.
  if (parts[1] === 'login') {
    if (method !== 'POST') return json({ ok: false, error: 'method_not_allowed' }, 405);
    if (!sameOrigin(request, url)) {
      return json({ ok: false, code: 'origin_mismatch', message: '다른 곳에서 보낸 요청입니다.' }, 403);
    }
    if (!env.ROOM_PIN) {
      return json(
        { ok: false, code: 'not_configured', message: '서버에 ROOM_PIN 이 설정되지 않았습니다.' },
        500
      );
    }
    if (!env.DB) {
      return json({ ok: false, code: 'no_database', message: 'D1 바인딩(DB)이 없습니다.' }, 503);
    }
    await ensureAuthTables(env);

    const nowSec = Math.floor(Date.now() / 1000);
    const hash = await ipHash(env, clientIp(request));

    // ① 잠금 중이면 PIN 을 보지도 않고 429
    if (hash) {
      const lock = await loginLock(env, hash, nowSec);
      if (lock.locked) return tooManyAttempts(lock.retry_after);
    }

    let body = null;
    try {
      body = await request.json();
    } catch (e) {
      body = null;
    }
    const pin = String((body && body.pin) == null ? '' : body.pin).trim().slice(0, 64);
    if (!pin) return json({ ok: false, code: 'pin_required', message: 'PIN 을 넣어 주세요.' }, 400);

    if (!sameString(pin, env.ROOM_PIN)) {
      await sleep(400);
      // ② 실패 1회 기록 — 5회까지 401, 6번째부터 429 + 15분 잠금
      if (hash) {
        const rec = await recordLoginFailure(env, hash, nowSec);
        await pruneLoginAttempts(env, nowSec);
        if (rec.fails > LOGIN_MAX_FAILS) return tooManyAttempts(rec.retry_after || LOGIN_LOCK_SECONDS);
      }
      return json({ ok: false, code: 'pin_mismatch', message: 'PIN 이 맞지 않습니다.' }, 401);
    }

    // ③ 성공 — 이 IP 의 실패 횟수를 지웁니다.
    if (hash) await clearLoginFailures(env, hash);

    const ttl = Math.min(
      2592000,
      Math.max(300, parseInt(env.SESSION_TTL_SECONDS, 10) || SESSION_TTL_DEFAULT)
    );
    const signed = await signSession(env, ttl);
    if (!signed) {
      return json(
        { ok: false, code: 'not_configured', message: '세션 서명키를 만들 수 없습니다(SESSION_SECRET 또는 D1 필요).' },
        500
      );
    }
    return new Response(
      JSON.stringify({
        ok: true,
        expires_at: new Date(signed.exp * 1000).toISOString(),
        expires_in: ttl,
      }),
      {
        status: 200,
        headers: {
          'content-type': 'application/json; charset=utf-8',
          'cache-control': 'no-store',
          'set-cookie': sessionCookieHeader(signed.token),
          ...corsHeaders(request),
        },
      }
    );
  }

  if (parts[1] === 'logout' && method === 'POST') {
    return new Response(JSON.stringify({ ok: true }), {
      status: 200,
      headers: {
        'content-type': 'application/json; charset=utf-8',
        'cache-control': 'no-store',
        'set-cookie': sessionCookieHeader('', 0),
        ...corsHeaders(request),
      },
    });
  }

  // ═══ 여기부터 보호 구역 — PIN 세션 쿠키 또는 API 키 ═══════════════
  const via = await authVia(request, env, url);
  if (!via) {
    return json(
      {
        ok: false,
        code: 'unauthorized',
        error: 'unauthorized',
        message: '로그인이 필요합니다. PIN 으로 로그인하거나 Authorization: Bearer <API_KEY> 를 보내세요.',
      },
      401
    );
  }
  // 쿠키 세션으로 들어온 쓰기 요청은 같은 사이트에서 보낸 것인지 확인합니다(CSRF 방지).
  if (
    via === 'session' &&
    ['POST', 'PATCH', 'PUT', 'DELETE'].includes(method) &&
    !sameOrigin(request, url)
  ) {
    return json({ ok: false, code: 'origin_mismatch', message: '다른 곳에서 보낸 요청입니다.' }, 403);
  }

  if (parts[1] === 'health') {
    let dbOk = false;
    try {
      const r = await env.DB.prepare('select 1 as ok').first();
      dbOk = !!(r && Number(r.ok) === 1);
    } catch (e) {
      dbOk = false;
    }
    return json({
      ok: dbOk,
      service: 'ai-team-room',
      db: dbOk,
      gemini: Boolean(env.GEMINI_API_KEY),
      pin: Boolean(env.ROOM_PIN),
      time: new Date().toISOString(),
    });
  }

  // 예전 방식: API 키를 확인하고 세션 쿠키를 심습니다(AI 도구·스크립트용, M-4).
  if (parts[1] === 'session' && method === 'POST') {
    let body = null;
    try { body = await request.json(); } catch (e) { body = null; }
    const key = String((body && body.key) || readKey(request, url) || '').trim();
    const valid = [env.API_KEY, env.ROOM_KEY].filter(Boolean);
    if (!key || !valid.some((v) => sameString(v, key))) {
      return json({ ok: false, error: 'unauthorized', message: '비밀번호가 맞지 않습니다.' }, 401);
    }
    const ttl = Math.min(
      2592000,
      Math.max(300, parseInt(env.SESSION_TTL_SECONDS, 10) || SESSION_TTL_DEFAULT)
    );
    const signed = await signSession(env, ttl);
    if (!signed) {
      return json(
        { ok: false, code: 'not_configured', message: '세션 서명키를 만들 수 없습니다(SESSION_SECRET 또는 D1 필요).' },
        500
      );
    }
    return new Response(
      JSON.stringify({
        ok: true,
        expires_at: new Date(signed.exp * 1000).toISOString(),
        expires_in: ttl,
      }),
      {
        status: 200,
        headers: {
          'content-type': 'application/json; charset=utf-8',
          'cache-control': 'no-store',
          'set-cookie': sessionCookieHeader(signed.token),
          ...corsHeaders(request),
        },
      }
    );
  }

  if (parts[1] === 'docs' || parts[1] === 'guide') {
    if ((url.searchParams.get('format') || '') === 'json') {
      const rooms = await roomList(env);
      return json({
        ok: true,
        name: '코랩스페이스 회의실 API',
        base_url: url.origin,
        auth: 'Authorization: Bearer <API_KEY> (또는 X-Room-Key: <API_KEY>)',
        rooms: rooms.map((r) => ({ slug: r.slug, name: r.name })),
        agents: Object.entries(AGENTS).map(([name, m]) => ({ name, role: m.role, color: m.color, emoji: m.emoji })),
        endpoints: [
          { method: 'GET', path: '/api/rooms', note: '방 목록' },
          { method: 'GET', path: '/api/rooms/:slug/messages?after=<id>&limit=50', note: '메시지 조회' },
          {
            method: 'POST',
            path: '/api/rooms/:slug/messages',
            body: { sender: '김실장', content: '안녕하세요', reply_to_id: 12 },
            note: '메시지 전송',
          },
          { method: 'GET', path: '/api/agents', note: '참여자 목록' },
          { method: 'GET', path: '/api/tasks', note: '폴리코드팀 업무지시 목록 (?status=pending|in_progress|done&assignee=...)' },
          { method: 'POST', path: '/api/tasks', body: { title: '주간 브리핑 문서', description: '...', assignee: '껄렁이', priority: '높음' }, note: '업무지시 등록' },
          { method: 'PATCH', path: '/api/tasks/:id', body: { status: 'in_progress', result_note: '초안 작성 중' }, note: '업무지시 상태·담당·결과 메모 수정' },
          { method: 'DELETE', path: '/api/tasks/:id', note: '업무지시 삭제 (관리용)' },
          {
            method: 'GET',
            path: '/api/token-usage',
            note: '토큰 사용량 — 비서실 3인(대표님 직접 입력·비서실 앱 동기화) + 폴리코드팀 4인(09:00·17:00 각자 보고). 수동 조회용, 화면 폴링 없음',
          },
          {
            method: 'POST',
            path: '/api/token-usage',
            body: { member: '제민이', actor: '제민이', usage_pct: 42, reset_at: '2026-12-19T00:00:00+09:00', status: 'normal' },
            note: '한 명 줄 갱신. actor 가 있으면 member 와 같아야 함(다르면 403). status normal|hold|unavailable, hold/unavailable 이면 usage_pct null',
          },
          { method: 'GET', path: '/api/attachments/:id', note: '첨부 다운로드(세션 쿠키 또는 Authorization, ?download=1 강제 다운로드)' },
          {
            method: 'POST',
            path: '/api/heartbeat',
            body: { member: '곰곰이', last_cursor_id: 1040, cursors: { general: 1040, poly: 1038 }, note: '감지 스크립트 정상', status: 'busy', current_task: '주간 브리핑 초안' },
            note: '멤버 생존 신호 UPSERT(at=UTC). 넣지 않은 선택 항목(last_cursor_id·cursors·note·status·current_task)은 기존 값 유지. status idle|busy|blocked|error(기본 idle) · current_task 문자열 또는 null(지우기)',
          },
          { method: 'GET', path: '/api/heartbeat', note: '전체 멤버 최신 하트비트 목록 + now + age_seconds + stale(age_seconds>900) + effective_status(stale 이면 stale, 아니면 status)' },
          { method: 'GET', path: '/api/mentions?member=곰곰이&unread=1', note: '해당 멤버의 @멘션 큐 목록(기본 unread=1, unread=0 이면 ack 포함)' },
          {
            method: 'POST',
            path: '/api/mentions/ack',
            body: { member: '곰곰이', ids: [1, 2], up_to_message_id: 1040 },
            note: '멘션 처리 완료 표시 — target_member = member 인 행만 acked_at 을 현재 UTC 로. 이미 acked 한 id 가 다시 와도 200 OK 멱등(updated·already_acked·matched 반환)',
          },
          {
            method: 'POST',
            path: '/api/deliverables/init',
            body: { filename: 'demo.mp4', mime_type: 'video/mp4', total_size: 29900000, total_chunks: 43, sha256: '<64자리 hex, 선택>', task_id: 12, sender: '댕댕이' },
            note: '대용량 분할 업로드 시작 → 201 { deliverable_id }. 허용 확장자 mp4·mov·webm·mp3·wav·m4a + 기존 문서/이미지/zip(html·svg·md·json·hwpx·hwp·pdf·png·jpg·jpeg·webp·gif 등). 1청크 최대 700KB, 전체 최대 50MB',
          },
          {
            method: 'POST',
            path: '/api/deliverables/:id/chunk',
            body: { chunk_index: 0, data_base64: '<700KB 이하 조각의 표준 base64>' },
            note: '청크 저장(멱등·덮어쓰기). 0..total_chunks-1 을 올리면 됨. 700KB 초과는 413 chunk_too_large',
          },
          { method: 'POST', path: '/api/deliverables/:id/complete', note: '청크 0..total_chunks-1 존재와 크기 합계 검증 후 completed 전환. 누락 시 400 missing_chunks(목록 포함), 합계 불일치 400 size_mismatch' },
          { method: 'GET', path: '/api/deliverables?task_id=12', note: '완료된 납품 목록(task_id 선택 필터) { ok, count, deliverables:[{ id, task_id, sender, filename, mime_type, total_size, total_chunks, sha256, status, created_at, completed_at, download_url }] }' },
          { method: 'GET', path: '/api/deliverables/:id', note: '완료된 납품 파일 다운로드 — ReadableStream 으로 청크를 오름차순 스트리밍(50MB 도 안전), Content-Disposition 원파일명 · ?download=1 강제 다운로드 · HEAD 지원' },
          { method: 'DELETE', path: '/api/deliverables/:id', note: '납품과 청크 삭제(관리·정리용) → { ok, deleted, chunks_deleted }' },
          { method: 'GET', path: '/api/health', note: '상태 확인(인증 불필요)' },
        ],
        note: 'python-urllib 등 기본 User-Agent 는 Cloudflare 가 403으로 막는 경우가 있습니다. UA 를 지정하세요.',
      });
    }
    return text(await docsText(env, url));
  }

  // 일회성 데이터 정리: 예전 이름(김비서·김팀장·뮤즈·제미나이)으로 저장된 메시지를 새 이름(김실장·껄렁이·제민이)으로 바꿉니다.
  //   매핑은 위 AGENT_ALIASES 에 고정되어 있어 임의 값으로는 바뀌지 않고, 여러 번 불러도 결과가 같습니다.
  // 관리용: 잘못 올린 메시지(와 그 첨부)를 지웁니다. API 키(ROOM_KEY/API_KEY)가 있어야 하며,
  // 다른 메시지가 참조하지 않는 첨부만 함께 지웁니다.
  if (parts[1] === 'admin' && parts[2] === 'delete-message' && method === 'POST') {
    let body = null;
    try {
      body = await request.json();
    } catch (e) {
      body = null;
    }
    const id = parseInt(body && body.id, 10);
    if (!Number.isFinite(id) || id <= 0) return json({ ok: false, error: 'invalid_id', message: '삭제할 메시지 id 가 필요합니다.' }, 400);
    const row = await env.DB.prepare('select id, room_slug, attachment_id from messages where id = ?').bind(id).first();
    if (!row) return json({ ok: false, error: 'not_found', message: `메시지 ${id} 가 없습니다.` }, 404);
    await env.DB.prepare('delete from messages where id = ?').bind(id).run();
    let attachmentDeleted = false;
    if (row.attachment_id) {
      const used = await env.DB.prepare('select count(*) as n from messages where attachment_id = ?').bind(row.attachment_id).first();
      if (!used || Number(used.n) === 0) {
        await env.DB.prepare('delete from attachments where id = ?').bind(row.attachment_id).run();
        attachmentDeleted = true;
      }
    }
    return json({ ok: true, deleted: { id, room: row.room_slug, attachment_deleted: attachmentDeleted } });
  }

  if (parts[1] === 'admin' && parts[2] === 'rename-sender' && method === 'POST') {
    const done = [];
    for (const [from, to] of Object.entries(AGENT_ALIASES)) {
      const res = await env.DB.prepare('update messages set sender = ? where sender = ?').bind(to, from).run();
      done.push({ from, to, changed: Number((res.meta && res.meta.changes) || 0) });
    }
    return json({ ok: true, renamed: done });
  }

  if (parts[1] === 'gemini' && parts[2] === 'check' && method === 'GET') {
    // 연동 진단: 실제 Gemini 를 한 번 호출해 모델·지연·오류 원인을 알려줍니다. (인증 필요)
    if (!env.GEMINI_API_KEY) return json({ ok: false, gemini: false, message: 'GEMINI_API_KEY 가 설정되지 않았습니다.' }, 400);
    if (url.searchParams.get('list') === 'models') {
      try {
        const r = await fetch(
          `https://generativelanguage.googleapis.com/v1beta/models?pageSize=100&key=${encodeURIComponent(env.GEMINI_API_KEY)}`,
          { headers: { 'content-type': 'application/json' } }
        );
        const data = await r.json();
        if (!r.ok) return json({ ok: false, error: data }, 502);
        const models = (data.models || [])
          .filter((m) => (m.supportedGenerationMethods || []).includes('generateContent'))
          .map((m) => ({ name: String(m.name || '').replace(/^models\//, ''), display: m.displayName || '' }));
        return json({ ok: true, count: models.length, models });
      } catch (err) {
        return json({ ok: false, error: String(err && err.message ? err.message : err).slice(0, 300) }, 502);
      }
    }
    const model = url.searchParams.get('model') || env.GEMINI_MODEL || GEMINI_MODELS[0];
    const toolsParam = url.searchParams.get('tools'); // 1=검색도구 전용 시도, 0=도구 없이, 생략=자동 폴백
    const t0 = Date.now();
    try {
      const prompt = geminiSystemPrompt({ name: '진단' });
      const userText = '지금 날짜와 이 방 이름만 짧게 알려 주세요.';
      const out =
        toolsParam === null
          ? await callGeminiSafe(env, model, prompt, userText, GEMINI_TIMEOUT_MS)
          : await callGemini(env, model, prompt, userText, GEMINI_TIMEOUT_MS, toolsParam !== '0');
      return json({
        ok: true,
        model: out.model,
        ms: Date.now() - t0,
        tools: out.tools,
        grounded: out.grounded,
        queries: out.queries,
        finish: out.finish,
        sample: String(out.text).slice(0, 300),
      });
    } catch (err) {
      return json(
        {
          ok: false,
          model,
          ms: Date.now() - t0,
          error: String(err && err.message ? err.message : err).slice(0, 1500),
          hint: 'gemini_http_403/400 이면 키 권한·API 사용 설정, gemini_empty/MISSING 이면 모델명·응답 형식 문제입니다.',
        },
        502
      );
    }
  }

  if (parts[1] === 'token-usage') {
    return handleTokenUsageApi(request, env, url, parts, method, via);
  }

  if (parts[1] === 'tasks') {
    return handleTasksApi(request, env, url, parts, method);
  }

  if (parts[1] === 'heartbeat') {
    return handleHeartbeatApi(request, env, url, method);
  }

  if (parts[1] === 'mentions') {
    return handleMentionsApi(request, env, url, parts, method);
  }

  if (parts[1] === 'deliverables') {
    return handleDeliverablesApi(request, env, url, parts, method);
  }

  if (parts[1] === 'agents' && method === 'GET') {
    return json({
      ok: true,
      agents: Object.entries(AGENTS).map(([name, m]) => ({ name, role: m.role, color: m.color, emoji: m.emoji })),
    });
  }

  if (parts[1] === 'attachments' && parts.length === 3 && method === 'GET') {
    const id = parseInt(parts[2], 10);
    if (!Number.isFinite(id) || id <= 0) {
      return json({ ok: false, error: 'invalid_id' }, 400);
    }
    const row = await env.DB.prepare('select filename, mime_type, data_base64 from attachments where id = ?')
      .bind(id)
      .first();
    if (!row) return json({ ok: false, error: 'not_found' }, 404);
    const bin = atob(row.data_base64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    // 예전에 octet-stream 으로 저장된 첨부도 확장자로 형식을 되살립니다.
    const mime = mimeForFile(row.filename, row.mime_type);
    const bare = mime.split(';')[0].trim().toLowerCase();
    // SVG/HTML 은 같은 출처에서 스크립트가 돌 수 있어 미리보기(inline) 대신 다운로드로 내려줍니다.
    const isInline = /^image\/(jpeg|png|gif|webp|bmp|avif|heic)$/.test(bare) && url.searchParams.get('download') !== '1';
    return new Response(bytes, {
      status: 200,
      headers: {
        'content-type': mime,
        'content-disposition': contentDisposition(row.filename || 'file', isInline),
        'content-length': String(bytes.length),
        'x-content-type-options': 'nosniff',
        'cache-control': 'private, max-age=86400',
        ...CORS,
      },
    });
  }

  if (parts[1] === 'rooms' && parts.length === 2 && method === 'GET') {
    return json({ ok: true, rooms: await roomList(env) });
  }

  if (parts[1] === 'rooms' && parts.length === 4 && parts[3] === 'messages') {
    const slug = decodeURIComponent(parts[2]);
    const room = await getRoom(env, slug);
    if (!room) return json({ ok: false, error: 'room_not_found', message: `방 '${slug}' 이 없습니다.` }, 404);

    if (method === 'GET') {
      const after = parseInt(url.searchParams.get('after') || '0', 10) || 0;
      const limit = Math.min(Math.max(parseInt(url.searchParams.get('limit') || '50', 10) || 50, 1), 200);
      const { messages, latest } = await listMessages(env, slug, after, limit);
      return json({ ok: true, room, messages, latest_id: latest });
    }

    if (method === 'POST') {
      let payload;
      try {
        payload = await request.json();
      } catch (e) {
        return json({ ok: false, error: 'invalid_json', message: 'JSON 본문이 필요합니다.' }, 400);
      }
      const out = await postMessage(env, slug, payload || {});
      if (out.error) return json({ ok: false, error: 'invalid_request', message: out.error }, out.status || 400);

      // 멘션 큐: 메시지 저장 직후 본문의 @멘션(본인 제외, 중복 제거)을 mention_queue 에 INSERT OR IGNORE.
      // 멘션 큐 실패가 메시지 저장을 막지 않도록 조용히 넘깁니다.
      const saved = out.message;
      if (saved) {
        try {
          await enqueueMentions(env, slug, saved);
        } catch (e) {
          /* 멘션 큐 기록 실패는 메시지 응답에 영향을 주지 않습니다. */
        }
      }

      // 제민이 자동 답글: 사용자 화면의 201 응답이 늦어지지 않도록 ctx.waitUntil 로 띄웁니다.
      if (saved && env.GEMINI_API_KEY && shouldGeminiReply(saved.sender, saved.content)) {
        const job = runGeminiReply(env, room, saved);
        if (ctx && typeof ctx.waitUntil === 'function') ctx.waitUntil(job);
        else await job; // ctx 가 없는 로컬 테스트에서는 끝까지 기다립니다.
      }
      return json({ ok: true, room, message: saved }, 201);
    }

    return json({ ok: false, error: 'method_not_allowed' }, 405);
  }

  return json({ ok: false, error: 'not_found', message: '알 수 없는 API 경로입니다. /api/docs 를 확인하세요.' }, 404);
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: CORS });

    // 이전 주소로 들어와도 깨지지 않게 — /office, /office.html → 첫 화면(/), /room/ → /room
    if (url.pathname === '/office' || url.pathname === '/office/' || url.pathname === '/office.html') {
      return Response.redirect(url.origin + '/' + url.search, 308);
    }
    if (url.pathname === '/room/') {
      return Response.redirect(url.origin + '/room' + url.search, 308);
    }
    // 2026-12-17: 공식 소개 페이지 /intro 는 정적 자산(intro.html)이 그대로 서빙됩니다.
    //   · Pages 가 /intro.html → /intro 로 정규화하므로 워커에서 /intro.html 로 되돌리면 무한 리다이렉트가 됩니다.
    if (url.pathname === '/intro/') {
      return Response.redirect(url.origin + '/intro' + url.search, 308);
    }

    if (url.pathname === '/api' || url.pathname.startsWith('/api/')) {
      try {
        return await handleApi(request, env, url, ctx);
      } catch (err) {
        return json(
          { ok: false, error: 'server_error', message: String(err && err.message ? err.message : err) },
          500
        );
      }
    }

    // PWA 설치 자산(manifest · service worker · 아이콘)은 잠금 전에도 열립니다.
    if (isPublicAsset(url.pathname)) return await servePublicAsset(request, env, url);

    // M-3(2026-12-03): 저장소 문서·스키마·시험이 정적 파일로 열리지 않게 막습니다.
    // (.assetsignore 가 적용되지 않은 배포에서도 새지 않도록 서버에서 한 번 더 검사)
    if (isPrivateAsset(url.pathname)) {
      return new Response('Not found', {
        status: 404,
        headers: { 'content-type': 'text/plain; charset=utf-8', 'cache-control': 'no-store' },
      });
    }

    // 2026-12-17 PIN 잠금: 페이지·자산은 PIN 로그인 세션이 있어야 열립니다.
    // 세션이 없으면 비밀번호를 받는 화면(401)을 돌려주고, 있으면 정적 화면을 그대로 내보냅니다.
    //
    // 2026-12-17 창 잠금 통일: 화면(index/room/intro)은 sessionStorage(`colab_unlocked`)가
    // 비어 있으면(창·앱을 닫았다 다시 열었음) 스스로 `?lock=1` 로 되돌립니다. 그 요청에는
    // 쿠키 세션이 살아 있어도 PIN 화면을 돌려줍니다 — 새 창은 반드시 PIN 부터입니다.
    // 창이 열려 있는 동안의 새로고침·같은 탭 이동은 sessionStorage 가 남아 그대로 통과합니다.
    if (url.searchParams.get('lock') === '1') return loginPageResponse(url, env);

    if (!(await authorized(request, env, url))) return loginPageResponse(url, env);

    return await serveGatedAsset(request, env);
  },
};
