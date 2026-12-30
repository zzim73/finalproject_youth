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

  .dots { white-space: nowrap; }
  .dots i { display: inline-block; width: 7px; height: 7px; margin: 0 2px; border-radius: 50%; background: #4a63d9; animation: dot 1.2s infinite; }
  .dots i:nth-child(2) { animation-delay: .2s; } .dots i:nth-child(3) { animation-delay: .4s; }
  @keyframes dot { 0%, 80%, 100% { opacity: .25; } 40% { opacity: 1; } }

  .trail { margin: 0 0 12px; border: 1px solid #e0e5f5; border-radius: 12px; background: #fff; color: #555; font-size: 13px; line-height: 20px; }
  .trail summary { padding: 9px 14px; border-radius: 12px; cursor: pointer; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .trail summary:hover { background: #eef1fc; }
  .trail.busy summary { color: #4a63d9; animation: glow 1.6s infinite; }
  @keyframes glow { 50% { opacity: .55; } }
  .trail ol { max-height: 240px; overflow-y: auto; padding: 2px 14px 10px; list-style: none; }
  .trail li { padding: 7px 0; border-top: 1px solid #eef1fa; overflow-wrap: anywhere; }
  .trail b { margin-right: 6px; color: #3d54c4; }
  .trail small { margin-left: 6px; color: #666; font-size: 12px; }
  .trail a { color: #3d54c4; }
  .trail li > a.hit { display: block; overflow: hidden; padding-left: 12px; text-overflow: ellipsis; white-space: nowrap; font-size: 12px; }
  @media (prefers-reduced-motion: reduce) { .dots i, .trail.busy summary { animation: none; } }

  .note { margin: 0 0 14px; color: #4a63d9; font-size: 13px; text-align: center; }

  #steps { padding: 0 14px; background: linear-gradient(#4a63d9 26px, transparent 26px); }
  #steps ol { display: flex; justify-content: space-around; padding: 11px 8px; border-radius: 12px; background: #fff; box-shadow: 0 3px 12px #4a63d926; list-style: none; }
  #steps li { display: flex; align-items: center; gap: 6px; color: #757575; font-size: 13px; }
  #steps i { width: 20px; height: 20px; border-radius: 50%; background: #dfe3ee; color: #555; font: 700 11px/20px Arial, sans-serif; text-align: center; }
  #steps [aria-current], #steps .done { color: #4a63d9; }
  #steps [aria-current] i, #steps .done i { background: #4a63d9; color: #fff; }
  #count { display: flex; align-items: center; gap: 12px; padding: 12px 6px 0; color: #4a63d9; font-size: 13px; }
  progress { flex: 1; height: 6px; border: 0; border-radius: 3px; overflow: hidden; appearance: none; background: #dfe5fa; }
  progress::-webkit-progress-bar { background: #dfe5fa; }
  progress::-webkit-progress-value { background: #4a63d9; }
  progress::-moz-progress-bar { background: #4a63d9; }

  .opts { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 0 0 16px; font-size: 14px; }
  .opts button { padding: 9px 14px; border: 1px solid #c5cff3; border-radius: 20px; background: #fff; color: #3d54c4; font-size: 14px; line-height: 18px; }
  .opts button:hover { background: #eef1fc; }
  .opts .main, .opts [aria-pressed=true] { border-color: #4a63d9; background: #4a63d9; color: #fff; }
  .opts .main:hover { background: #3d54c4; }
  .opts .main:disabled { opacity: .45; cursor: default; }
  .opts .skip { border-color: transparent; background: none; color: #666; text-decoration: underline; }
  .opts select, .opts input { height: 40px; padding: 0 10px; border: 1px solid #c5cff3; border-radius: 10px; background: #fff; color: #222; font-size: 16px; }
  .opts input { width: 130px; }

  .benefits { margin-bottom: 12px; }
  .b-box { margin-top: 14px; border: 1px solid #4a63d9; border-radius: 14px; overflow: hidden; background: #fff; }
  .b-head { display: flex; justify-content: space-between; gap: 8px; padding: 11px 14px; background: #4a63d9; color: #fff; font-size: 14px; font-weight: 700; line-height: 20px; }
  .b-box.check { border-color: #ecd9a8; }
  .b-box.check .b-head { background: #fdf3d9; color: #7a5200; }
  .b-box.period { border-color: #d3d8e4; }
  .b-box.period .b-head { background: #e9ecf3; color: #4a5168; }
  .b-box.special { border-color: #e6e8ee; background: none; } /* 특별한 상황인 분만 받는 지원은 연하게 */
  .b-box.special .b-head { color: #666; background: none; font-size: 13px; font-weight: 400; cursor: pointer; }
  .b-box.special .b-title, .b-box.special .b-amount { color: #666; font-weight: 500; }
  .b-cat { padding: 12px 14px 2px; color: #666; font-size: 12px; font-weight: 600; line-height: 17px; }
  .b-item + .b-cat { border-top: 1px solid #e0e5f5; }
  .b-item + .b-item { border-top: 1px solid #eef1fa; }
  .b-item > summary { display: block; position: relative; padding: 10px 34px 10px 14px; cursor: pointer; overflow-wrap: anywhere; }
  .b-item > summary:hover { background: #f5f7fd; }
  .b-item > summary:focus-visible, .b-head:focus-visible { outline-offset: -2px; } /* 박스 밖으로 잘리지 않게 */
  .b-item > summary::-webkit-details-marker, .b-head::-webkit-details-marker { display: none; }
  .b-item > summary::after { content: ''; position: absolute; top: 16px; right: 16px; width: 7px; height: 7px; border: solid #8a94b8; border-width: 0 2px 2px 0; transform: rotate(45deg); }
  .b-item[open] > summary::after { top: 20px; transform: rotate(225deg); }
  .b-title, .b-amount, .b-org { display: block; }
  .b-title { color: #222; font-size: 14px; font-weight: 600; line-height: 20px; }
  .b-amount { margin-top: 3px; color: #3d54c4; font-size: 15px; font-weight: 700; line-height: 21px; }
  .b-amount.none { color: #666; font-size: 13px; font-weight: 400; }
  .b-org { margin-top: 3px; color: #666; font-size: 12px; line-height: 17px; }
  .b-body { padding: 10px 14px 12px; border-top: 1px dashed #e0e5f5; font-size: 13px; line-height: 19px; }
  .b-support { color: #333; white-space: pre-wrap; overflow-wrap: anywhere; }
  .b-docs { margin-top: 8px; padding-top: 8px; border-top: 1px dashed #e0e5f5; }
  .b-docs + .b-docs { margin-top: 2px; padding-top: 0; border: 0; }
  .b-checks { margin-top: 8px; padding-left: 16px; color: #444; font-size: 12px; line-height: 18px; }
  .b-checks li { margin-top: 4px; overflow-wrap: anywhere; }
  .b-ev { margin-top: 2px; color: #666; white-space: pre-wrap; overflow-wrap: anywhere; }
  .b-acts { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 10px; }
  .b-acts button { padding: 6px 12px; border: 1px solid #c5cff3; border-radius: 16px; background: #fff; color: #3d54c4; font-size: 12px; line-height: 16px; }
  .b-acts button:hover { background: #eef1fc; }
  .b-acts .main { border-color: #4a63d9; background: #4a63d9; color: #fff; }
  .b-acts .main:hover { background: #3d54c4; }

  form[inert] { opacity: .6; }
  form { display: flex; gap: 8px; margin: 0 14px 14px; padding: 6px 6px 6px 18px; border: 1px solid #d5dcf5; border-radius: 28px; background: #fff; }
  form:focus-within { border-color: #4a63d9; }
  form input { flex: 1; min-width: 0; border: 0; outline: 0 !important; background: none; color: #222; font-size: 16px; }
  input::placeholder { color: #757575; font-size: 14px; }
  form button { width: 42px; height: 42px; border-radius: 50%; background: #4a63d9; color: #fff; }
  form button:disabled { opacity: .5; cursor: default; }
  form #more { margin-left: -12px; background: none; color: #4a63d9; }
  form #more:hover:enabled, form #more[aria-expanded=true] { background: #eef1fc; }
  #menu { position: absolute; left: 14px; bottom: 78px; display: grid; min-width: 210px; padding: 6px; border: 1px solid #d5dcf5; border-radius: 14px; background: #fff; box-shadow: 0 6px 20px #0000002b; }
  #menu button { padding: 11px 12px; border-radius: 9px; font-size: 14px; line-height: 20px; text-align: left; }
  #menu button:hover { background: #eef1fc; }
  form svg { display: block; margin: auto; width: 20px; }
</style>
<button id="open" type="button" aria-label="몽땅 비서 열기"><span>새 공고·마감, <b>먼저 알려 드릴까요?</b></span><img src="/ai/assets/ai.gif" alt=""></button>
<section id="panel" role="dialog" aria-label="몽땅 비서" hidden>
  <header>
    <img src="/ai/assets/ai.gif" alt="">
    <div><h2>몽땅 비서</h2><p>새 공고 · 마감 · 상황 변화를 먼저 챙겨요</p></div>
    <button id="close" type="button" aria-label="닫기"><svg viewBox="0 0 20 20" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M4 4l12 12M16 4 4 16"/></svg></button>
  </header>
  <div id="steps" hidden>
    <ol><li><i>1</i>프로필 입력</li><li><i>2</i>저장</li><li><i>3</i>메일 동의</li></ol>
    <div id="count"><span></span><progress aria-label="프로필 질문 진행"></progress></div>
  </div>
  <div id="log" aria-live="polite"><p class="msg">안녕하세요! 저는 몽땅 비서예요.</p></div>
  <div id="menu" role="group" aria-label="더 보기" hidden></div>
  <form>
    <button id="more" type="button" aria-label="더 보기" aria-expanded="false" aria-controls="menu" hidden><svg viewBox="0 0 20 20" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M10 4v12M4 10h12"/></svg></button>
    <input name="message" aria-label="비서에게 보낼 말" placeholder="메시지를 입력해 주세요" maxlength="2000" autocomplete="off" required>
    <button id="send" aria-label="보내기"><svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 16V4M5 9l5-5 5 5"/></svg></button>
  </form>
</section>`;

const $ = (id) => root.getElementById(id);
const form = root.querySelector('form');
const busy = () => form.inert || $('send').disabled; // 프로필을 적는 중이거나 앞의 답을 기다리는 중

// Spring에 부탁하기. 쿠키(손목밴드)를 같이 보내고, GET이 아니면 암호 쪽지(CSRF)도 붙인다
async function request(method, path, body) {
  const headers = {};
  if (body) headers['Content-Type'] = 'application/json';
  if (method !== 'GET') headers['X-XSRF-TOKEN'] = document.cookie.match(/(?:^|; )XSRF-TOKEN=([^;]*)/)?.[1] ?? '';
  const res = await fetch(SPRING + path, { method, headers, credentials: 'include', body: body && JSON.stringify(body) });
  if (!res.ok) throw await res.json();
  return res;
}
const api = async (...args) => (await request(...args)).json();

// 답을 조각조각 받는다. 소식(step·found·token)이 올 때마다 on의 같은 이름 함수를 부르고, 끝(done)에 온 답 전체를 돌려준다
async function stream(path, body, on) {
  const reader = (await request('POST', path, body)).body.pipeThrough(new TextDecoderStream()).getReader();
  for (let rest = ''; ;) {
    const { done, value } = await reader.read();
    if (done) throw {}; // 답이 다 오기 전에 끊김
    const news = (rest + value).split('\n\n');
    rest = news.pop(); // 아직 덜 온 소식
    for (const n of news) {
      const [, name, text] = n.match(/^event: (\w+)\ndata: (.*)$/) ?? [];
      if (!name) continue;
      const data = JSON.parse(text);
      if (name === 'done') return data;
      if (name === 'error') throw data;
      on[name]?.(data);
    }
  }
}

// 맨 아래를 보고 있을 때만 따라 내려간다. 위를 읽는 중이면 그대로 둔다
function follow(box, change) {
  const bottom = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
  change();
  if (bottom) box.scrollTop = box.scrollHeight;
}

function say(text, cls = '') {
  const p = document.createElement('p');
  p.className = 'msg ' + cls;
  p.textContent = text;
  $('log').append(p);
  $('log').scrollTop = $('log').scrollHeight;
  return p;
}

// 말풍선에 실패한 이유를 적는다. 로그인이 풀렸으면 로그인 링크도
function explain(p, err) {
  p.textContent = err.code ? err.message : '서버에 연결하지 못했어요. 잠시 후 다시 시도해 주세요.';
  if (err.code === 'LOGIN_REQUIRED') p.append(Object.assign(document.createElement('a'), { href: '/userSeoulLogin.do', textContent: '로그인하러 가기' }));
}

function toggle(open) {
  $('panel').hidden = !open;
  $('open').hidden = open;
  if (!open) return $('open').focus();
  (form.inert ? [...root.querySelectorAll('.opts')].at(-1)?.querySelector('button, select') : form.message)?.focus(); // 맨 아래가 지금 묻는 것
  start();
}
$('open').addEventListener('click', () => toggle(true));
$('close').addEventListener('click', () => toggle(false));
$('panel').addEventListener('keydown', (e) => {
  if (e.key !== 'Escape' || e.isComposing) return;
  if ($('menu').hidden) return toggle(false);
  openMenu(false);
  $('more').focus();
});

// + 버튼: 잘못 누르면 대화가 멈추는 프로필 고치기는 대화 안에 두지 않고 여기에 모은다
function openMenu(open) {
  $('menu').hidden = !open;
  $('more').setAttribute('aria-expanded', open);
  if (!open) return;
  const left = empty();
  const item = (text, run) => button(text, () => { openMenu(false); say(text, 'me'); run(); });
  $('menu').replaceChildren(
    item('맞는 지원금 보기', showBenefits),
    ...(left.length ? [item(`안 적은 ${left.length}개 답하기`, () => register(left, true))] : []),
    item('프로필 고치기', () => register([], true)),
  );
  $('menu').firstChild.focus();
}
$('more').addEventListener('click', () => openMenu($('menu').hidden));
$('panel').addEventListener('click', (e) => { if (!e.target.closest('#menu, #more')) openMenu(false); });

form.addEventListener('submit', (e) => {
  e.preventDefault();
  const message = form.message.value.trim();
  if (!message || busy()) return;
  form.reset();
  say(message, 'me');
  send({ message });
});

// 말풍선에 글을 타자 치듯 적는다. add는 이어 적기, end는 다 온 글로 맞추고 끝까지 적힐 때까지 기다리기
function typing(p) {
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  let all = [], shown = 0, finish;
  const timer = setInterval(() => {
    if (shown < all.length) {
      shown = still || document.hidden ? all.length : shown + Math.ceil((all.length - shown) / 12); // 많이 밀렸으면 빨리
      follow($('log'), () => { p.textContent = all.slice(0, shown).join(''); });
    } else if (finish) { stop(); finish(); }
  }, 30);
  const stop = () => { clearInterval(timer); p.ariaBusy = 'false'; };
  p.ariaBusy = 'true'; // 화면 읽어 주는 기능이 한 글자씩 읽지 않게
  return {
    stop,
    add(text) { all.push(...text); },
    end(text) {
      const last = [...text], differ = last.findIndex((c, i) => c !== all[i]);
      if (differ >= 0) shown = Math.min(shown, differ); // 달라진 곳부터 다시 적는다
      all = last;
      return new Promise((resolve) => { finish = resolve; });
    },
  };
}

// 답 위에 "지금 무엇을 찾는 중"을 보여 준다. 누르면 검색한 말과 열어 본 곳이 펼쳐진다. 찾는 일이 없으면 안 생긴다
function trail(answer) {
  const box = document.createElement('details'), now = document.createElement('summary'), list = document.createElement('ol');
  const count = {};
  box.className = 'trail busy';
  box.ariaLive = 'off';
  box.append(now, list);
  box.addEventListener('toggle', () => box.scrollIntoView({ block: 'nearest' })); // 펼친 아래쪽이 가려지지 않게
  return {
    step({ kind, text, url }) {
      count[kind] = (count[kind] ?? 0) + 1;
      follow($('log'), () => {
        if (!box.isConnected) answer.before(box);
        now.textContent = `${kind} 중: ${text}`;
        const li = document.createElement('li'), b = document.createElement('b');
        b.textContent = kind;
        li.append(b, (url && link(text, url)) || text);
        follow(list, () => list.append(li));
      });
    },
    found({ text, links = [] }) {
      now.textContent = '찾은 내용을 읽는 중';
      const small = document.createElement('small');
      small.textContent = text;
      follow(list, () => list.lastElementChild.append(small, ...links.map((l) => link(l.title, l.url)).filter(Boolean).map((a) => Object.assign(a, { className: 'hit' }))));
    },
    end() {
      box.classList.remove('busy');
      now.textContent = `찾은 과정 보기 (검색 ${count['검색'] ?? 0}번, 열어 본 곳 ${count['열기'] ?? 0}곳)`;
    },
  };
}

// 비서에게 보내고 답을 보여 준다. wait는 답이 올 때까지 점과 함께 보여 줄 말
async function send(body, wait = '') {
  openMenu(false);
  $('send').disabled = $('more').disabled = true; // 답하는 동안 프로필 고치기가 끼어들지 않게
  const answer = say(wait);
  const dots = Object.assign(document.createElement('span'), { className: 'dots', role: 'img', ariaLabel: '답을 준비하는 중' });
  dots.append(...[1, 2, 3].map(() => document.createElement('i')));
  answer.append(dots);
  const text = typing(answer), work = trail(answer);
  let data;
  try {
    data = await stream('/api/assistant/messages', body, { step: work.step, found: work.found, token: (t) => text.add(t.text) });
    work.end();
    await text.end(data.reply);
    if (data.result) showDocs(data.result);
  } catch (err) {
    text.stop();
    work.end();
    explain(answer, err);
  }
  $('send').disabled = $('more').disabled = false;
  answer.scrollIntoView({ block: 'nearest' });
  if (data?.choices?.length) choose(data.choices);
  if (data?.benefits) await showBenefits();
}

// 비서가 준 버튼들. 누르면 그 정책 번호와 할 일(서류 찾기·소개)을 보낸다
function choose(choices) {
  const box = document.createElement('div');
  box.className = 'opts';
  box.setAttribute('role', 'group');
  box.setAttribute('aria-label', '정책 고르기');
  const pick = (text) => { box.remove(); say(text, 'me'); };
  for (const c of choices) {
    box.append(button(c.label, () => {
      if (busy()) return;
      pick(c.label);
      send({ message: c.label, policyNo: c.no, want: c.want }, c.want === '서류' ? '서류를 찾는 중이에요. 1분 넘게 걸릴 수도 있어요. ' : '');
    }));
  }
  const no = choices.length > 1 ? '이 중에 없어요' : '다른 정책이에요';
  box.append(button(no, () => { pick(no); say('정책 이름을 조금 더 자세히 알려 주세요.'); }, 'skip'));
  $('log').append(box);
  $('log').scrollTop = $('log').scrollHeight;
}

// 밖에서 찾아온 글과 주소라서 글자로만 넣고, 주소는 http만 링크로 만든다
function link(text, url) {
  if (!/^https?:\/\//i.test(url)) return '';
  return Object.assign(document.createElement('a'), { href: url, target: '_blank', rel: 'noopener noreferrer', textContent: text });
}

// 문서 작성 화면을 새 탭으로 연다. 받을 양식 링크가 여기 있어서 이 창은 그대로 둔다
async function write(no) {
  const tab = open('', '_blank'); // 답을 기다린 뒤에 열면 브라우저가 팝업으로 보고 막는다
  try {
    const { threadId } = await api('POST', '/api/threads', { itemId: 'policy:' + no, threadType: 'POLICY' });
    (tab ?? window).location.href = '/ai/thread.html#' + threadId;
  } catch (err) {
    tab?.close();
    explain(say(''), err);
  }
}

function showDocs({ docs, note, urls, no }) {
  for (const d of docs) {
    const p = say(d.name + (d.who ? ` (${d.who})` : ''));
    const f = d.form;
    if (f) {
      p.append(link(f.direct ? `양식 받기: ${f.name}` : `받는 페이지 열기: ${f.name}`, f.url));
      if (!f.checked) p.append('맞는 양식인지 확인이 필요해요. ' + f.reason);
    } else p.append(d.kind === '떼 오는 서류' ? '\n직접 준비하거나 떼 와야 하는 서류예요.' : '\n양식 파일은 못 찾았어요. 공고에서 확인해 주세요.');
  }
  const last = say(note ? '참고: ' + note : '공고에서 더 볼 수 있어요.');
  urls.forEach((u, i) => last.append(link(urls.length > 1 ? `공고 보기 ${i + 1}` : '공고 보기', u)));
  if (!no || docs.every((d) => d.kind === '떼 오는 서류')) return; // 쓸 서류가 없다
  const found = docs.some((d) => d.form);
  say((found ? '위의 양식 파일을 먼저 받아 주세요. 작성 화면에 올리면' : '빈 양식 파일은 못 찾았어요. 공고나 담당 기관에서 받은 양식이 있으면 작성 화면에 올려 주세요.')
    + ' 빈칸 채우는 걸 도와드려요. 양식을 올린 뒤에는 거기 나오는 서류 목록을 기준으로 봐 주세요.');
  const box = document.createElement('div');
  box.className = 'opts';
  box.append(button(found ? '이 서류 작성하기' : '받은 양식이 있어요', () => write(no), found ? 'main' : ''));
  $('log').append(box);
}

let benefitsBox;

// 내 프로필에 맞는, 돈을 받거나 돌려받는 지원금을 하나씩 금액과 함께 보여 준다. 다시 부르면 앞의 목록을 지우고 새로 그린다
async function showBenefits() {
  benefitsBox?.remove();
  const box = Object.assign(document.createElement('div'), { className: 'benefits' });
  benefitsBox = box;
  const summary = Object.assign(document.createElement('p'), { className: 'msg', textContent: '맞는 지원금을 찾는 중이에요.' });
  box.append(summary);
  $('log').append(box);
  $('log').scrollTop = $('log').scrollHeight;
  let list;
  try {
    list = await api('GET', '/api/assistant/benefits');
  } catch (err) {
    if (benefitsBox === box) explain(summary, err);
    return;
  }
  if (benefitsBox !== box) return; // 그 사이 다시 불렀으면 옛 결과는 버린다

  const missing = [!draft.birthDate && '생년월일', !draft.regionSido && '사는 곳'].filter(Boolean);
  const tip = missing.length ? `\n${missing.join('과 ')}을 적으면 더 정확하게 골라 드려요.` : '';
  if (!list.length) {
    summary.textContent = '지금 볼 수 있는 지원금이 없어요.' + tip;
    return;
  }
  summary.textContent = '돈을 받거나 돌려받는 지원금만 모았어요. 정책에 적힌 조건과 프로필만 비교한 결과라서, 신청하기 전에 공고를 꼭 확인해 주세요.' + tip;
  const usual = list.filter((b) => !b.special);
  const known = usual.filter((b) => b.periodKnown !== false);
  const unknown = usual.filter((b) => b.periodKnown === false);
  const matched = known.filter((b) => b.matched);
  const needCheck = known.filter((b) => !b.matched);
  const special = list.filter((b) => b.special);
  renderBenefitBox(box, '적힌 조건에 맞아요', matched, 'match');
  renderBenefitBox(box, '조건을 더 확인해 보세요', needCheck, 'check');
  renderBenefitBox(box, '신청 기간을 확인해 보세요', unknown, 'period');
  renderBenefitBox(box, '특별한 상황인 분만 받아요', special, 'special');
  summary.scrollIntoView({ block: 'start' });
}

// 분류마다 박스 하나. 안에서는 분야(일자리·주거…)끼리 모은다. 특별한 상황은 대부분 해당이 없어서 접어 둔다
function renderBenefitBox(box, title, items, kind) {
  if (!items.length) return;
  const folded = kind === 'special';
  const wrap = Object.assign(document.createElement(folded ? 'details' : 'section'), { className: 'b-box ' + kind, ariaLive: 'off' }); // 목록을 한꺼번에 읽어 주지 않게
  const head = Object.assign(document.createElement(folded ? 'summary' : 'h3'), { className: 'b-head' });
  head.append(...[title, `${items.length}개${folded ? ' 보기' : ''}`].map((textContent) => Object.assign(document.createElement('span'), { textContent })));
  wrap.append(head);
  for (const name of new Set(items.map((b) => b.group))) {
    wrap.append(Object.assign(document.createElement('h4'), { className: 'b-cat', textContent: name }), ...items.filter((b) => b.group === name).map(renderBenefitItem));
  }
  box.append(wrap);
}

const NO_DOCS = { 서류필요없음: '따로 낼 서류가 없다고 나와요.', 신청하는정책아님: '직접 신청하는 정책이 아닌 것 같다고 나와요.' };

function renderBenefitItem(b) {
  const item = Object.assign(document.createElement('details'), { className: 'b-item' });
  const sum = document.createElement('summary');
  const line = (className, textContent) => sum.append(Object.assign(document.createElement('span'), { className, textContent }));
  line('b-title', b.title);
  line(b.amount ? 'b-amount' : 'b-amount none', b.amount || '금액은 공고에서 확인해 주세요');
  if (b.org) line('b-org', b.org);
  const body = Object.assign(document.createElement('div'), { className: 'b-body' });
  if (b.periodKnown === false) body.append(Object.assign(document.createElement('p'), {
    className: 'b-support',
    textContent: '신청 기간을 확인하지 못했어요. 이미 끝났을 수도 있으니 아래 버튼으로 공고를 확인해 주세요.',
  }));
  if (b.support) body.append(Object.assign(document.createElement('p'), { className: 'b-support', textContent: b.support }));
  const noDocs = NO_DOCS[b.docStatus];
  for (const text of noDocs ? [noDocs]
    : b.docs ? ['제출 서류: ' + b.docs]
    : ['어떤 서류가 필요한지는 아직 몰라요.', b.how && '신청 방법: ' + b.how]) {
    if (text) body.append(Object.assign(document.createElement('p'), { className: 'b-support b-docs', textContent: text }));
  }
  if (b.checks?.length) {
    const ul = Object.assign(document.createElement('ul'), { className: 'b-checks' });
    for (const c of b.checks) {
      const li = document.createElement('li');
      li.append(Object.assign(document.createElement('div'), { textContent: `${c.condition}: ${c.reason}` }));
      if (c.evidence) li.append(Object.assign(document.createElement('p'), { className: 'b-ev', textContent: c.evidence }));
      ul.append(li);
    }
    body.append(ul);
  }
  const acts = Object.assign(document.createElement('div'), { className: 'b-acts' });
  const askBenefit = (want, label) => () => {
    if (busy()) return;
    const msg = `${b.title} ${label}`;
    say(msg, 'me');
    send({ message: msg, policyNo: b.policyNo, want }, want === '서류' ? '서류를 찾는 중이에요. 1분 넘게 걸릴 수도 있어요. ' : '');
  };
  const find = noDocs ? '확인한 공고 보기' : b.docs ? '양식 찾기' : '신청 방법과 서류 확인하기';
  acts.append(button('자세히 보기', askBenefit('소개', '자세히 보기')), button(find, askBenefit('서류', find), noDocs ? '' : 'main'));
  body.append(acts);
  item.append(sum, body);
  return item;
}

// ---------- 버튼으로 답 받기 ----------
const STOP = Symbol('그만하기');
let canStop = false; // 프로필을 고치는 동안에만 질문마다 '그만하기'를 붙인다

// 묻고 나서 답을 누를 때까지 기다린다. fill이 버튼을 채우고, done(보여 줄 말, 값)을 부르면 끝. 건너뛰면 null
function ask(question, fill, skip) {
  say(question);
  return new Promise((resolve, reject) => {
    const box = document.createElement('div');
    box.className = 'opts';
    box.setAttribute('role', 'group');
    box.setAttribute('aria-label', question);
    const done = (text, value) => { box.remove(); say(text, 'me'); resolve(value); };
    fill(box, done);
    if (skip) box.append(button(skip, () => done(skip, null), 'skip'));
    if (canStop) box.append(button('그만하기', () => { box.remove(); say('그만하기', 'me'); reject(STOP); }, 'skip'));
    $('log').append(box);
    $('log').scrollTop = $('log').scrollHeight;
    if (form.inert) box.querySelector('button, select').focus({ preventScroll: true });
  });
}

function button(text, onClick, cls = '') {
  const b = Object.assign(document.createElement('button'), { type: 'button', textContent: text, className: cls });
  b.addEventListener('click', onClick);
  return b;
}

const pickOne = (question, options, skip, main) =>
  ask(question, (box, done) => options.forEach((o) => box.append(button(o, () => done(o, o), o === main ? 'main' : ''))), skip);

const pickMany = (question, options, chosen, skip, none) => ask(question, (box, done) => {
  const picked = new Set(chosen);
  const ok = button('다 골랐어요', () => { const v = options.filter((o) => picked.has(o)); done(v.join(', '), v); }, 'main');
  ok.disabled = !picked.size;
  for (const o of options) {
    const b = button(o, () => {
      picked.has(o) ? picked.delete(o) : picked.add(o);
      b.setAttribute('aria-pressed', picked.has(o));
      ok.disabled = !picked.size;
    });
    b.setAttribute('aria-pressed', picked.has(o));
    box.append(b);
  }
  box.append(ok);
  if (none) box.append(button(none, () => done(none, [])));
}, skip);

const pickDate = (question, skip) => ask(question, (box, done) => {
  const select = (label, values) => {
    const s = document.createElement('select');
    s.setAttribute('aria-label', label);
    s.append(new Option(label, ''), ...values.map((v) => new Option(v + label, v)));
    s.addEventListener('change', () => { ok.disabled = !valid(); });
    return s;
  };
  const count = (n) => Array.from({ length: n }, (_, i) => i + 1);
  const thisYear = new Date().getFullYear();
  const year = select('년', count(50).map((i) => thisYear - 13 - i));
  const month = select('월', count(12));
  const day = select('일', count(31));
  // 2월 31일처럼 없는 날은 다음 달로 넘어가므로 걸러진다
  const valid = () => year.value && month.value && day.value && new Date(year.value, month.value - 1, day.value).getDate() === +day.value;
  const ok = button('확인', () => {
    const date = [year.value, month.value.padStart(2, '0'), day.value.padStart(2, '0')].join('-');
    done(korDate(date), date);
  }, 'main');
  ok.disabled = true;
  box.append(year, month, day, ok);
}, skip);

const typeNumber = (question, { label, unit, example, digits, show, none }, skip) => ask(question, (box, done) => {
  const input = Object.assign(document.createElement('input'), { inputMode: 'numeric', maxLength: digits, placeholder: '예: ' + example });
  input.setAttribute('aria-label', `${label} (${unit})`);
  const ok = button('확인', () => done(show(+input.value), +input.value), 'main');
  ok.disabled = true;
  input.addEventListener('input', () => { input.value = input.value.replace(/\D/g, ''); ok.disabled = !input.value; });
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter') ok.click(); });
  box.append(input, unit, ok);
  if (none) box.append(button(none, () => done(none, 0)));
}, skip);

const korDate = (d) => d.split('-').map(Number).join('.'); // 2000-03-01 → 2000.3.1
const money = (won) => (won ? (won / 10000).toLocaleString('ko-KR') + '만원' : '없음');

// ---------- 프로필 등록 ----------
// 고를 수 있는 값은 Spring의 ProfileDto·ProfileService와 같아야 저장된다
const SIDO = ['서울', '부산', '대구', '인천', '광주', '대전', '울산', '세종', '경기', '강원', '충북', '충남', '전북', '전남', '경북', '경남', '제주'];
const SEOUL_GU = ['강남구', '강동구', '강북구', '강서구', '관악구', '광진구', '구로구', '금천구', '노원구', '도봉구', '동대문구', '동작구', '마포구', '서대문구', '서초구', '성동구', '성북구', '송파구', '양천구', '영등포구', '용산구', '은평구', '종로구', '중구', '중랑구'];
const JOB = ['미취업자', '재직자', '단기근로자', '일용근로자', '프리랜서', '자영업자', '(예비)창업자', '영농종사자', '기타'];
const SCHOOL = ['고졸 미만', '고교 재학', '고졸 예정', '고교 졸업', '대학 재학', '대졸 예정', '대학 졸업', '석·박사', '기타'];
const SCHOOL_TYPE = ['고등학교', '전문대', '일반대', '대학원', '해당 없음'];
const MAJOR = ['인문계열', '사회계열', '상경계열', '이학계열', '공학계열', '예체능계열', '농산업계열', '기타'];
const MILITARY = ['해당 없음', '입대 전', '복무 중', '전역', '면제'];
const SPECIAL = ['기초생활수급자', '한부모가정', '장애인', '농업인', '중소기업', '지역인재'];
const INTEREST = ['일자리', '주거', '교육·훈련', '금융·복지', '문화', '참여·교류'];

let draft = {}; // 지금 적는 중인 프로필. 저장은 통째로 바뀌므로 안 고친 칸도 그대로 같이 보낸다

// show는 화면에 보여 줄 말. 아직 안 적었으면 빈값
const QUESTIONS = [
  { name: '생년월일', show: (p) => p.birthDate && korDate(p.birthDate),
    async ask(skip) { draft.birthDate = await pickDate('생일이 언제예요?', skip); } },
  { name: '성별', show: (p) => p.gender,
    async ask(skip) { draft.gender = await pickOne('성별을 골라 주세요.', ['여성', '남성'], skip); } },
  { name: '사는 곳', show: (p) => [p.regionSido, p.regionGu].filter(Boolean).join(' '),
    async ask(skip) {
      draft.regionSido = await pickOne('어디에 사세요?', SIDO, skip);
      draft.regionGu = draft.regionSido === '서울' ? await pickOne('어느 구에 사세요?', SEOUL_GU, skip) : null;
    } },
  { name: '결혼 여부', show: (p) => p.maritalStatus,
    async ask(skip) { draft.maritalStatus = await pickOne('결혼하셨어요?', ['미혼', '기혼'], skip); } },
  { name: '학력', show: (p) => p.schoolStatus,
    async ask(skip) { draft.schoolStatus = await pickOne('학력을 골라 주세요.', SCHOOL, skip); } },
  { name: '학교·전공', show: (p) => [p.schoolType, p.major].filter(Boolean).join(', '),
    async ask(skip) {
      draft.schoolType = await pickOne('지금 다니거나 마지막으로 다닌 학교는 어디예요?', SCHOOL_TYPE, skip);
      draft.major = ['전문대', '일반대', '대학원'].includes(draft.schoolType) ? await pickOne('전공은 어느 쪽이에요?', MAJOR, skip) : null;
    } },
  { name: '취업 상태', show: (p) => p.jobStatus,
    async ask(skip) { draft.jobStatus = await pickOne('지금 취업 상태는 어때요?', JOB, skip); } },
  { name: '경력', show: (p) => p.hasWorkHistory != null && (!p.hasWorkHistory ? '없음' : p.careerMonths == null ? '있음' : p.careerMonths + '개월'),
    async ask(skip) {
      const had = await pickOne('일해 본 적이 있어요?', ['있어요', '없어요'], skip);
      draft.hasWorkHistory = had && had === '있어요';
      draft.careerMonths = !had ? null : had === '없어요' ? 0
        : await typeNumber('모두 합쳐 몇 개월 일했어요? 1년은 12개월이에요.', { label: '경력', unit: '개월', example: 18, digits: 3, show: (n) => n + '개월' }, skip);
    } },
  { name: '연소득', show: (p) => p.annualIncome != null && money(p.annualIncome),
    async ask(skip) {
      const man = await typeNumber('1년 소득은 얼마예요? 세금 떼기 전 금액으로 적어 주세요.',
        { label: '연소득', unit: '만원', example: 2400, digits: 7, show: (n) => money(n * 10000), none: '소득이 없어요' }, skip);
      draft.annualIncome = man == null ? null : man * 10000;
    } },
  { name: '병역', show: (p) => p.militaryStatus,
    async ask(skip) { draft.militaryStatus = await pickOne('병역은 어떤 상태예요?', MILITARY, skip); } },
  { name: '특별 조건', show: (p) => p.specialConditions && (p.specialConditions.join(', ') || '없음'),
    async ask(skip) {
      draft.specialConditions = await pickMany('해당하는 게 있으면 모두 골라 주세요. 이런 분만 받는 지원이 있어서 여쭤봐요. 말하기 싫으면 건너뛰어도 돼요.',
        SPECIAL, draft.specialConditions, skip, '해당 없어요');
    } },
  { name: '관심 분야', show: (p) => p.interests?.join(', '),
    async ask(skip) { draft.interests = await pickMany('어떤 소식이 궁금하세요? 여러 개 골라도 돼요.', INTEREST, draft.interests, skip); } },
];
const empty = () => QUESTIONS.filter((q) => !q.show(draft));

function step(now, question = 1, total = 1) {
  root.querySelectorAll('#steps li').forEach((li, i) => {
    li.classList.toggle('done', i + 1 < now);
    i + 1 === now ? li.setAttribute('aria-current', 'step') : li.removeAttribute('aria-current');
  });
  $('count').hidden = now !== 1;
  root.querySelector('#count span').textContent = `프로필 ${question} / ${total}`;
  Object.assign(root.querySelector('progress'), { max: total, value: question });
}

async function save() {
  try {
    draft = await api('PUT', '/api/me/profile', draft);
    return true;
  } catch (err) {
    explain(say(''), err);
    return false;
  }
}

let email;

// 프로필 묻기. stoppable이면 저장하기 전에 언제든 그만두고 대화로 돌아갈 수 있다
async function register(questions, stoppable = false) {
  const before = { ...draft };
  canStop = stoppable;
  form.inert = true; // 고르는 동안에는 아래 입력칸을 잠근다. 말로 답하는 건 AI를 붙일 때
  form.message.placeholder = '위에서 골라 주세요';
  $('steps').hidden = false;
  try {
    await fillProfile(questions);
  } catch (err) {
    if (err !== STOP) throw err;
    draft = before;
    say('그만뒀어요. 프로필은 바뀌지 않았어요.');
    return;
  } finally {
    canStop = false;
    $('steps').hidden = true;
    form.inert = false;
    form.message.placeholder = '메시지를 입력해 주세요';
  }
  await showBenefits();
}

async function fillProfile(questions) {
  for (const [i, q] of questions.entries()) {
    step(1, i + 1, questions.length);
    await q.ask('건너뛰기');
  }
  // 비서는 제안만 한다: 저장할게요를 눌러야 저장
  for (let saved = false; !saved;) {
    step(2);
    say(QUESTIONS.map((q) => `${q.name}: ${q.show(draft) || '안 적음'}`).join('\n'));
    const pick = await pickOne('이대로 저장할까요? 고칠 게 있으면 눌러 주세요.', ['저장할게요', ...QUESTIONS.map((q) => q.name + ' 고치기')], null, '저장할게요');
    const i = QUESTIONS.findIndex((q) => pick === q.name + ' 고치기');
    if (i < 0) { saved = await save(); continue; }
    step(1);
    await QUESTIONS[i].ask('비워 두기');
  }
  canStop = false; // 이미 저장했다
  step(3);
  say('프로필을 저장했어요.');
  draft.emailAlert = await pickOne(`조건에 맞는 새 공고와 마감을 ${email} 메일로 알려 드릴까요?`, ['받을게요', '안 받을래요']) === '받을게요';
  while (!(await save())) await pickOne('다시 해 볼까요?', ['다시 저장하기']);
  say(draft.emailAlert ? '좋아요! 메일 보내기는 아직 준비 중이에요. 준비되면 그때부터 보내 드릴게요.' : '알겠어요. 메일은 보내지 않을게요.');
}

let started = false;
async function start() {
  if (started) return;
  started = true;
  let me;
  try {
    me = await api('GET', '/api/me');
    draft = await api('GET', '/api/me/profile');
  } catch (err) {
    explain(say(''), err);
    started = false; // 다시 열면 다시 해 본다
    return;
  }
  email = me.email;
  say(me.nickname + '님으로 로그인됨', 'note').classList.remove('msg');
  if (!me.hasProfile) {
    say('맞는 공고를 찾으려면 몇 가지만 알려 주세요. 자격을 볼 때 필요한 것만 물어요.\n모르거나 말하기 싫은 건 건너뛰어도 돼요. 주민번호는 묻지 않아요.');
    await register(QUESTIONS);
  }
  $('more').hidden = false;
  say('맞는 지원금 보기와 프로필 고치기는 아래 + 버튼에 있어요.');
  benefitsBox?.scrollIntoView({ block: 'start' }); // 방금 프로필을 적고 받은 목록이 있으면 그것부터 보이게
}

// 로그인돼 있으면 위쪽 '로그인' 글자를 닉네임으로. 누르면 가는 곳(로그아웃이 있는 화면)은 그대로
api('GET', '/api/me')
  .then((me) => { document.querySelector('a.login').textContent = me.nickname + '님'; })
  .catch(() => {}); // 로그인 전이거나 Spring이 꺼져 있으면 '로그인' 그대로
