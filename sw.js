/* 코랩스페이스 서비스 워커 (2026-12-17)
 *
 * 목적: 홈 화면에 '앱'으로 설치되는 요건을 채우고, 네트워크가 끊겼을 때만 마지막 화면을 보여 줍니다.
 *
 * 원칙
 *  · 화면은 언제나 네트워크가 먼저입니다(네트워크 우선). 실패했을 때만 캐시를 씁니다.
 *    → 사이트를 고쳐 배포하면 다음 실행에서 바로 최신 화면이 나옵니다.
 *  · /api/* 는 절대 캐시하지 않습니다. 로그인·세션·회의 기록이 기기에 남으면 안 됩니다.
 *  · 주소에 key= 가 붙은 요청도 캐시하지 않습니다.
 *  · 새 판을 올릴 때는 CACHE_VERSION 을 올리세요. activate 에서 옛 캐시를 지웁니다.
 */

const CACHE_PREFIX = 'colabspace-';
const CACHE_VERSION = CACHE_PREFIX + 'v2';

const OFFLINE_HTML =
  '<!doctype html><html lang="ko"><head><meta charset="utf-8">' +
  '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">' +
  '<meta name="theme-color" content="#e8d5ba"><title>오프라인 · 코랩스페이스</title></head>' +
  '<body style="margin:0;min-height:100dvh;display:grid;place-items:center;background:#e8d5ba;' +
  'color:#3f3227;font-family:-apple-system,BlinkMacSystemFont,\'Apple SD Gothic Neo\',\'Malgun Gothic\',\'Noto Sans KR\',sans-serif;text-align:center;padding:24px">' +
  '<div><div style="font-size:44px">🐻</div>' +
  '<h1 style="font-size:19px;margin:14px 0 6px">지금은 연결이 없습니다</h1>' +
  '<p style="margin:0 0 16px;color:#6b5742;font-size:14px;line-height:1.6">' +
  '인터넷이 다시 연결되면 새로 고쳐 주세요.<br>회의실 기록은 서버에 그대로 있습니다.</p>' +
  '<button onclick="location.reload()" style="font:inherit;font-weight:700;border:0;border-radius:12px;' +
  'background:#8a5a2c;color:#fff8ea;padding:12px 22px">다시 시도</button></div></body></html>';

self.addEventListener('install', () => {
  // 새 판이 준비되면 기다리지 않고 바로 활성화합니다. (사이트는 항상 최신이어야 합니다)
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys().catch(() => []);
      await Promise.all(
        keys
          .filter((k) => k.indexOf(CACHE_PREFIX) === 0 && k !== CACHE_VERSION)
          .map((k) => caches.delete(k))
      );
      await self.clients.claim();
    })()
  );
});

function isApi(pathname) {
  return pathname === '/api' || pathname.indexOf('/api/') === 0;
}

self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET') return;

  let url;
  try {
    url = new URL(request.url);
  } catch (e) {
    return;
  }
  // 다른 출처, API, 주소에 키가 실린 요청은 브라우저 기본 동작에 맡깁니다(캐시 없음).
  if (url.origin !== self.location.origin) return;
  if (isApi(url.pathname)) return;
  if (url.searchParams.has('key') || url.searchParams.has('passcode')) return;

  event.respondWith(
    (async () => {
      try {
        const response = await fetch(request);
        // 로그인 화면(401)이나 오류 응답은 저장하지 않습니다.
        if (response && response.ok && response.type === 'basic' && response.status === 200) {
          event.waitUntil(
            caches
              .open(CACHE_VERSION)
              .then((cache) => cache.put(request, response.clone()))
              .catch(() => {})
          );
        }
        return response;
      } catch (err) {
        const hit = await caches.match(request).catch(() => null);
        if (hit) return hit;
        if (request.mode === 'navigate') {
          return new Response(OFFLINE_HTML, {
            status: 503,
            headers: { 'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store' },
          });
        }
        throw err;
      }
    })()
  );
});
