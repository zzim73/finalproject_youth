// 몽땅 비서: 홈 화면 오른쪽 캐릭터와 채팅창. 목업 사이트의 스타일과 섞이지 않게 shadow DOM 안에 그린다
// shortcut: 내 컴퓨터의 Spring 주소, 배포하면 바꿈
const SPRING = 'http://localhost:8080';
const root = document.body.appendChild(document.createElement('div')).attachShadow({ mode: 'open' });
root.innerHTML = `
<style>
  :host { all: initial; } /* 홈의 글자 간격 등이 안 넘어오게 */
  * { box-sizing: border-box; margin: 0; font-family: Pretendard, "Noto Sans KR", "Apple SD Gothic Neo", sans-serif; }
  [hidden] { display: none !important; }
  button { border: 0; padding: 0; background: none; color: inherit; cursor: pointer; }
  :focus-visible { outline: 2px solid #1f3fc4; outline-offset: 2px; }
  img { display: block; border-radius: 50%; }

  #open { position: fixed; right: 16px; bottom: 90px; z-index: 1000; display: flex; align-items: center; gap: 12px; pointer-events: none; }
  #open img, #open span { pointer-events: auto; }
  #open img { width: 68px; height: 68px; border: 3px solid #fff; box-shadow: 0 6px 18px #4a63d959; transition: transform .15s; }
  #open:hover img { transform: translateY(-3px); }
  #open span { padding: 11px 15px; border: 1px solid #e0e5f5; border-radius: 16px 16px 4px 16px; background: #fff; color: #333; font-size: 14px; line-height: 20px; box-shadow: 0 4px 14px #0000001f; animation: out .3s 6s forwards; }
  #open:hover span, #open:focus-visible span { animation: none; }
  @keyframes out { to { opacity: 0; visibility: hidden; } } /* 말풍선이 홈의 검색 버튼을 계속 가리지 않게 */
  @media (max-height: 800px) { #open { right: 92px; } } /* 낮은 창에서는 바로가기 메뉴와 겹쳐서 왼쪽으로 */

  #panel { position: fixed; top: 24px; right: 20px; bottom: 24px; z-index: 1001; width: 400px; max-width: calc(100vw - 24px); display: flex; flex-direction: column; overflow: hidden; border-radius: 22px; background: #f5f7fd; color: #333; box-shadow: 0 12px 40px #0000003d; animation: in .2s ease-out; }
  @keyframes in { from { opacity: 0; transform: translateX(24px); } }
  @media (prefers-reduced-motion: reduce) { #panel { animation: none; } }
  @media (max-width: 480px) { #open { right: 12px; } #open img { width: 58px; height: 58px; } #panel { inset: 12px; width: auto; } }
  header { display: flex; align-items: center; gap: 12px; padding: 18px 20px; background: #4a63d9; color: #fff; }
  header img { width: 46px; height: 46px; border: 2px solid #fff; }
  header div { flex: 1; }
  h2 { font-size: 17px; font-weight: 600; line-height: 24px; }
  header p { font-size: 12px; line-height: 18px; }
  #close { width: 40px; height: 40px; border-radius: 50%; }
  #close:hover { background: #ffffff26; }
  #close:focus-visible { outline-color: #fff; }
  #close svg { display: block; margin: auto; width: 20px; }

  #log { flex: 1; overflow-y: auto; padding: 20px 16px; }
  .msg { width: fit-content; max-width: 86%; margin-bottom: 12px; padding: 11px 14px; border: 1px solid #e0e5f5; border-radius: 4px 16px 16px 16px; background: #fff; font-size: 14px; line-height: 22px; white-space: pre-wrap; overflow-wrap: anywhere; }
  .msg.me { margin-left: auto; border-color: #4a63d9; border-radius: 16px 4px 16px 16px; background: #4a63d9; color: #fff; }
  .msg a { display: block; margin-top: 8px; color: #4a63d9; font-weight: 600; }

  form { display: flex; gap: 8px; margin: 0 14px 14px; padding: 6px 6px 6px 18px; border: 1px solid #d5dcf5; border-radius: 28px; background: #fff; }
  form:focus-within { border-color: #4a63d9; }
  form input { flex: 1; min-width: 0; border: 0; outline: 0 !important; background: none; color: #222; font-size: 16px; }
  input::placeholder { color: #757575; font-size: 14px; }
  form button { width: 42px; height: 42px; border-radius: 50%; background: #4a63d9; color: #fff; }
  form button:disabled { opacity: .5; cursor: default; }
  form svg { display: block; margin: auto; width: 20px; }
</style>
<button id="open" type="button" aria-label="몽땅 비서 열기"><span>새 공고·마감, <b>먼저 알려 드릴까요?</b></span><img src="/ai/assets/ai.gif" alt=""></button>
<section id="panel" role="dialog" aria-label="몽땅 비서" hidden>
  <header>
    <img src="/ai/assets/ai.gif" alt="">
    <div><h2>몽땅 비서</h2><p>새 공고 · 마감 · 상황 변화를 먼저 챙겨요</p></div>
    <button id="close" type="button" aria-label="닫기"><svg viewBox="0 0 20 20" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M4 4l12 12M16 4 4 16"/></svg></button>
  </header>
  <div id="log" aria-live="polite"><p class="msg">안녕하세요! 저는 몽땅 비서예요.</p></div>
  <form>
    <input name="message" aria-label="비서에게 보낼 말" placeholder="메시지를 입력해 주세요" maxlength="2000" autocomplete="off" required>
    <button aria-label="보내기"><svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 16V4M5 9l5-5 5 5"/></svg></button>
  </form>
</section>`;

const $ = (id) => root.getElementById(id);
const form = root.querySelector('form');

// Spring에 부탁하기. 쿠키(손목밴드)를 같이 보내고, GET이 아니면 암호 쪽지(CSRF)도 붙인다
async function api(method, path, body) {
  const headers = {};
  if (body) headers['Content-Type'] = 'application/json';
  if (method !== 'GET') headers['X-XSRF-TOKEN'] = document.cookie.match(/(?:^|; )XSRF-TOKEN=([^;]*)/)?.[1] ?? '';
  const res = await fetch(SPRING + path, { method, headers, credentials: 'include', body: body && JSON.stringify(body) });
  const data = await res.json();
  if (!res.ok) throw data;
  return data;
}

function say(text, cls = '') {
  const p = document.createElement('p');
  p.className = 'msg ' + cls;
  p.textContent = text;
  $('log').append(p);
  $('log').scrollTop = $('log').scrollHeight;
  return p;
}

function toggle(open) {
  $('panel').hidden = !open;
  $('open').hidden = open;
  (open ? form.message : $('open')).focus();
}
$('open').addEventListener('click', () => toggle(true));
$('close').addEventListener('click', () => toggle(false));
$('panel').addEventListener('keydown', (e) => { if (e.key === 'Escape' && !e.isComposing) toggle(false); });

form.addEventListener('submit', async (e) => {
  e.preventDefault();
  const send = form.querySelector('button');
  const message = form.message.value.trim();
  if (!message || send.disabled) return;
  form.reset();
  send.disabled = true;
  say(message, 'me');
  const answer = say('…');
  try {
    answer.textContent = (await api('POST', '/api/assistant/messages', { message })).reply;
  } catch (err) {
    answer.textContent = err.message && err.code ? err.message : '서버에 연결하지 못했어요. 잠시 후 다시 시도해 주세요.';
    if (err.code === 'LOGIN_REQUIRED') {
      answer.append(Object.assign(document.createElement('a'), { href: '/userSeoulLogin.do', textContent: '로그인하러 가기' }));
    }
  }
  send.disabled = false;
  $('log').scrollTop = $('log').scrollHeight;
});

// 로그인돼 있으면 위쪽 '로그인' 글자를 닉네임으로. 누르면 가는 곳(로그아웃이 있는 화면)은 그대로
api('GET', '/api/me')
  .then((me) => { document.querySelector('a.login').textContent = me.nickname + '님'; })
  .catch(() => {}); // 로그인 전이거나 Spring이 꺼져 있으면 '로그인' 그대로
