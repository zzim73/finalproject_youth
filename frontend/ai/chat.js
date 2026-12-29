// 청년몽땅 AI 채팅: 대화 기록은 브라우저(localStorage)에 저장, 답변은 /api/chat(app/routes/chat.py → 공고 검색 → OpenAI)
// 로그인했으면 Spring의 /api/chat으로 보낸다. 내 프로필로 자격을 판정한 뒤 같은 Python이 답한다
// shortcut: 내 컴퓨터의 Spring 주소, 배포하면 바꿈
const SPRING = 'http://localhost:8080';
const KEY = 'youth-ai-chats';
const $ = (id) => document.getElementById(id);
let chats = JSON.parse(localStorage.getItem(KEY) || '[]');
let current = null;   // 현재 대화 id
let busy = false;

const save = () => localStorage.setItem(KEY, JSON.stringify(chats));
const esc = (s) => s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

// 번호는 답과 공고를 잇는 내부 값이라 저장은 그대로 두고 화면에서만 뺀다. [글](주소) 링크는 건드리지 않는다
const plain = (s) => s.replace(/\s*\[\d+(?:\s*,\s*\d+)*\](?!\()/g, '');
const HEADLINE_MAX = 60;   // 이보다 긴 첫 줄은 제목으로 키우면 읽기 어렵다
const FACT = /^\s*[-*•]\s+(?:\*\*)?([^:*]{1,14}?)(?:\*\*)?\s*:\s*(?:\*\*)?\s*(\S.*)$/;

// 최소한의 마크다운: 결론 제목, "이름: 내용" 표, 목록, 문단 (HTML은 먼저 이스케이프)
function md(text, sources = []) {
  // 일부 답변은 인용 기호 대신 '문서 1은'처럼 말한다. 자료 번호가 일치할 때만 제목으로 바꾼다.
  text = text.replace(/문서\s*(\d+)(은|는|에서|의|에|를|을|가|이)/g, (original, number, particle) => {
    const source = sources.find(s => s.number === Number(number));
    if (!source) return original;
    return '‘' + source.title + '’' + (['은', '는'].includes(particle) ? '의 경우' : particle);
  });
  const lines = esc(plain(text)).split('\n').filter((l) => l.trim());
  let html = '';
  const first = lines[0]?.replace(/^#+\s*|\*\*/g, '').trim() ?? '';
  if (lines.length > 1 && first.length <= HEADLINE_MAX && !/^([-*•]|\d+[.)])\s/.test(first)) { html = `<h2>${inline(first)}</h2>`; lines.shift(); }
  const kindOf = (l) => /^\s*[-*•]\s/.test(l) ? 'ul' : /^\s*\d+[.)]\s/.test(l) ? 'ol' : 'p';
  while (lines.length) {
    const kind = kindOf(lines[0]), group = [];
    do group.push(lines.shift()); while (kind !== 'p' && lines.length && kindOf(lines[0]) === kind);
    const facts = group.map((l) => l.match(FACT));
    if (kind === 'p') html += `<p>${inline(group[0].replace(/^#+\s*/, ''))}</p>`;
    else if (group.length > 1 && facts.every(Boolean)) html += `<dl class="facts${facts.some(f => f[2].length > 60) ? ' long' : ''}">${facts.map((f) => `<dt>${f[1]}</dt><dd>${inline(f[2])}</dd>`).join('')}</dl>`;
    else html += `<${kind}>${group.map((l) => `<li>${inline(l.replace(/^\s*([-*•]|\d+[.)])\s+/, ''))}</li>`).join('')}</${kind}>`;
  }
  return html;
}
function inline(s) {
  return s
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
    .replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, '$1<a href="$2" target="_blank" rel="noopener">$2</a>');
}

// ---------- 출처 ----------
const sourceRow = (s) => /^https?:\/\//.test(s.url || '')
  ? `<a class="source" href="${esc(s.url)}" target="_blank" rel="noopener"><span>${esc(s.title)}</span><img src="assets/icon-link.svg" alt="새 탭에서 열기"></a>`
  : `<div class="source"><span>${esc(s.title)}</span><small>링크 없음</small></div>`;
// 번호는 해당 공고를 인용한 문장을 찾을 때만 사용한다.
function sourceHeading(content, source) {
  const cited = content.split(/\n|(?<=[.!?])\s+|(?<=\])\s+(?=[가-힣A-Z])/).filter(line =>
    [...line.matchAll(/\[([\d, ]+)\](?!\()/g)].some(m => m[1].split(',').map(Number).includes(source.number))
  );
  const topics = new Set();
  for (const line of cited) {
    const fact = plain(line).match(FACT);
    if (fact && !/공고$/.test(fact[1])) topics.add(fact[1].trim());
  }
  if (!topics.size) {
    // 여러 공고가 함께 인용된 요약보다 이 공고만 인용된 설명을 우선한다.
    const specific = cited.filter(line => (line.match(/\[\d+\]/g) || []).length === 1 && !/\[\d+,/.test(line));
    const text = (specific.length ? specific : cited).join(' ');
    for (const [pattern, topic] of [
      [/거주 확인|거주 증빙|거소 증빙|주민등록/, '거주지 증빙'], [/예약 전|예약 시/, '예약 안내'],
      [/서류|증빙|증명서/, '제출 서류'], [/신청 기간|접수 기간|마감|모집일|접수일/, '모집 일정'],
      [/가구소득|중위소득|소득 기준/, '소득 기준'], [/근로시간|근로 기간|주\s*\d+시간/, '근로 조건'],
      [/자격|대상|나이|자격요건/, '신청 대상'], [/만원|만 원|금액|지원금/, '지원 내용'],
      [/신청 방법|접수 방법|온라인 신청/, '신청 방법'],
    ]) if (pattern.test(text)) topics.add(topic);
  }
  return [...topics].slice(0, 2).join(' · ') || '관련 공고';
}
function sourceDetails(content, source) {
  return `<section class="source-info"><h3>${esc(sourceHeading(content, source))}</h3>${sourceRow(source)}</section>`;
}
function sourceList(content, sources = []) {
  if (sources.length < 2) return sources.map(s => sourceDetails(content, s)).join('');
  return `<button type="button" class="many" data-act="sources"><img src="assets/icon-file.svg" alt=""><b>출처 ${sources.length}건</b><span>${esc(sources[0].title)}</span><img src="assets/icon-chevron-blue.svg" alt=""></button>`;
}
function openSources(m) {
  $('sources').querySelector('div').innerHTML = m.sources.map(s => sourceDetails(m.content, s)).join('');
  $('sources').showModal();
}
$('sources').onclick = (e) => { if (e.target === $('sources')) $('sources').close(); };   // 바깥을 누르면 닫기

// ---------- 화면 전환: home(첫 질문), chat(대화), past(대화 기록) ----------
const find = (id) => chats.find((x) => x.id === id);
function view(name) {
  finishReveal?.();
  if ($('side').matches(':popover-open')) $('side').hidePopover();   // 좁은 화면에서 열어 둔 메뉴 닫기
  document.body.classList.remove('home', 'chat', 'past');
  document.body.classList.add(name);
  $('title').textContent = find(current)?.title ?? '대화 기록';
  $('toast').textContent = '';
  syncThread();
  sync();
}

// ---------- 대화 기록 ----------
function ago(t) {
  const m = Math.floor((Date.now() - t) / 60000);
  if (m < 1) return '방금 전';
  if (m < 60) return `${m}분 전`;
  const days = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(t).setHours(0, 0, 0, 0)) / 86400000);
  if (!days) return `${Math.floor(m / 60)}시간 전`;
  return days === 1 ? '어제' : new Date(t).toLocaleDateString('ko-KR', { month: 'long', day: 'numeric' });
}
function renderHistory() {
  const sorted = [...chats].sort((a, b) => b.updated - a.updated);
  $('histChats').innerHTML = sorted.map((c) => `<li${c.id === current ? ' class="on"' : ''}>
    <button type="button" data-id="${esc(c.id)}"><span>${esc(c.title)}</span><small>${ago(c.updated)}</small></button>
    <button type="button" class="del" data-del="${esc(c.id)}" aria-label="${esc(c.title)} 대화 삭제"><img src="assets/icon-x-white.svg" alt=""></button></li>`).join('')
    || '<li class="none">아직 대화가 없어요.</li>';
  $('histPage').innerHTML = sorted.map((c) => `<li><button type="button" data-id="${esc(c.id)}">${esc(c.title)}</button></li>`).join('');
}
function remove(id) {
  const box = $('confirm');
  box.returnValue = '';
  box.onclose = () => {
    if (box.returnValue !== 'delete') return;
    chats = chats.filter((x) => x.id !== id); save();
    if (current === id) newChat(); else renderHistory();
    $('toast').textContent = '선택한 대화를 삭제했어요.';
    setTimeout(() => ($('toast').textContent = ''), 3000);
  };
  box.showModal();
}
document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-id], [data-del], [data-new], [data-thread]');
  if (!b) return;
  if (b.dataset.id) openChat(b.dataset.id);
  else if (b.dataset.del) remove(b.dataset.del);
  else if ('new' in b.dataset) newChat();
  else openThread(b);
});
$('openHistory').onclick = () => { renderHistory(); view('past'); };

// ---------- 문서 작성 스레드: 화면은 thread.html이 그리고, 여기서는 자리만 연다 ----------
const thread = $('thread');
const frame = thread.querySelector('iframe');
const overlay = matchMedia('(max-width: 1240px)');
let opener;

function syncThread() {
  const modal = !thread.inert && overlay.matches;
  $('main').inert = $('side').inert = modal;
  document.querySelectorAll('[data-thread]').forEach(b => b.setAttribute('aria-expanded', String(!thread.inert)));
}
function openThread(button) {
  opener = button;
  if (!frame.hasAttribute('src')) frame.src = 'thread.html';  // 닫아도 작성 중인 화면을 유지한다
  thread.inert = false;
  document.body.classList.add('with-thread');
  syncThread();
  $('closeThread').focus({ preventScroll: true });
}
function closeThread() {
  thread.inert = true;
  document.body.classList.remove('with-thread');
  syncThread();
  const target = opener?.offsetWidth ? opener : $('q');
  target.focus({ preventScroll: true });
}
function onEscape(e) {
  if (e.key === 'Escape' && !e.defaultPrevented && !thread.inert &&
      !document.querySelector('dialog[open], :popover-open')) closeThread();
}
overlay.addEventListener('change', syncThread);
$('threadShade').onclick = $('closeThread').onclick = closeThread;
document.addEventListener('keydown', onEscape);
frame.onload = () => {
  const doc = frame.contentDocument;
  if (!doc) return;
  doc.addEventListener('keydown', onEscape);
  doc.addEventListener('click', e => {
    const a = e.target.closest('a[href^="http"]');
    if (a) a.target = '_blank';
  });
};

// ---------- 메시지 ----------
const WHO = '<div class="who"><img src="assets/mongddang.png" alt="">청년몽땅 AI<button type="button" class="open-thread" data-thread aria-controls="thread" aria-expanded="false"><img src="assets/icon-file.svg" alt="">스레드 열기</button></div>';
// 개인 정보는 채팅에서 묻지 않고, 내 조건으로 확인하고 싶을 때만 비서의 로그인·프로필로 보낸다
const SECRETARY = { login: '비서에서 로그인하고 내 조건 확인하기', profile: '비서에서 내 정보 채우기' };
const secretaryButton = (kind) => SECRETARY[kind] ? `<div class="act"><button type="button" data-act="secretary">${SECRETARY[kind]}</button></div>` : '';
async function openSecretary() {
  try { (await import('./open-secretary.js')).openSecretary(); }
  catch (e) { console.error('비서를 열지 못함:', e); $('toast').textContent = '비서를 열지 못했어요. 새로고침한 뒤 다시 눌러 주세요.'; }
}
function addMine(text) {
  const div = document.createElement('div');
  div.className = 'mine'; div.textContent = text;
  $('log').append(div);
  return div;
}
function addReply(html, actions = {}) {
  const div = document.createElement('div');
  div.className = 'reply';
  div.innerHTML = WHO + html;
  div.onclick = (e) => actions[e.target.closest('[data-act]')?.dataset.act]?.();
  $('log').append(div);
  return div;
}
// 추천 질문은 마지막 답변에만 보여 주고, 선택하면 같은 대화에서 바로 보낸다.
function followUp(m) {
  if (!m.sources?.length || busy) return '';
  const history = find(current).messages.filter(x => x.role === 'user').map(x => x.content);
  const last = history.at(-1) || '';
  const candidates = [];
  if (m.sources.length > 1 && !/비교|차이|달라|다른 점|각각/.test(last))
    candidates.push('이 공고들의 신청 조건을 비교해 줘');
  if (/청년수당/.test(m.sources[0].title) && !/서류|증빙/.test(last))
    candidates.push('단기근로자는 어떤 증빙이 필요해?');
  if (/월세/.test(m.sources[0].title) && !/보증금/.test(last))
    candidates.push('보증금과 월세 기준을 자세히 알려줘');
  if (/취업날개|면접.*정장/.test(m.sources[0].title) && !/서류/.test(last))
    candidates.push('면접 정장을 예약할 때 어떤 서류가 필요해?');
  if (/마감됐|마감되었|끝났|종료됐/.test(m.content)) candidates.push('다음 모집 소식은 어디에서 확인해?');
  if (!/서류|증빙/.test(last)) candidates.push('신청할 때 어떤 서류를 준비해야 해?');
  if (!/제외/.test(last)) candidates.push('신청 대상에서 제외되는 경우를 알려줘');
  return candidates.find(q => !history.includes(q)) || '';
}
function showReply(m, last) {
  // 공고 없이 답했으면(범위 밖이거나 더 물어볼 때) 질문 예시로 가는 길을 준다. 예전 대화에는 sources가 없다
  const examples = m.sources?.length === 0 ? '<div class="act"><button type="button" data-act="examples">질문 예시 보기</button></div>' : '';
  const next = last ? followUp(m) : '';
  const suggestion = next ? `<button class="follow" type="button" data-act="follow">${esc(next)}</button>` : '';
  const html = md(m.content, m.sources) + secretaryButton(m.secretary) + sourceList(m.content, m.sources);
  return addReply(html + examples + suggestion, {
    sources: () => openSources(m), examples: newChat, secretary: openSecretary,
    follow: () => send(next),
  });
}
function showFailure(c) {
  addReply('<h2>답변을 불러오지 못했어요</h2><p class="quiet">질문은 남아 있어요. 잠시 후 다시 시도해 주세요.</p><div class="act"><button type="button" class="main" data-act="retry">다시 시도</button><button type="button" data-act="edit">질문 수정</button></div>', {
    retry: () => { if (!busy) { const text = c.messages.pop().content; openChat(c.id); send(text); } },
    edit: () => {
      if (busy) return;
      const text = c.messages.pop().content;
      if (c.messages.length) { save(); openChat(c.id); } else { chats = chats.filter((x) => x !== c); save(); newChat(); }
      $('q').value = text; sync(); $('q').focus();
    },
  });
}
// 서버가 보낸 전체 답과 출처는 먼저 저장한다. 새 답의 본문만 한 글자씩 표시한다.
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
const letters = new Intl.Segmenter('ko', { granularity: 'grapheme' });
let finishReveal = null;

// 이미 렌더링된 본문을 따라가며 한글 조합과 링크, 표의 HTML 구조를 보존한다.
function* typeNodes(parent, nodes, cursor) {
  for (const node of nodes) {
    if (node.nodeType === Node.TEXT_NODE) {
      const text = document.createTextNode('');
      parent.append(text, cursor);
      for (const { segment } of letters.segment(node.data)) {
        text.appendData(segment);
        yield;
      }
    } else {
      const element = node.cloneNode(false);
      parent.append(element);
      yield* typeNodes(element, node.childNodes, cursor);
    }
  }
}

function revealReply(reply) {
  if (reducedMotion.matches || document.hidden) return;
  const who = reply.querySelector('.who');
  const content = [...reply.children].slice(1);
  const body = content.filter(n => n.matches('h2, p:not(.quiet), dl, ul, ol'));
  if (!body.length) return;
  const skip = document.createElement('button');
  skip.type = 'button';
  skip.className = 'show-all';
  skip.textContent = '전체 보기';
  const cursor = document.createElement('span');
  cursor.className = 'caret';
  cursor.setAttribute('aria-hidden', 'true');
  const steps = typeNodes(reply, body, cursor);
  reply.setAttribute('aria-busy', 'true');
  reply.classList.add('writing');
  who.append(skip);
  reply.replaceChildren(who);
  const start = performance.now();
  const ms = Math.min(22, 5500 / Math.max(1, body.reduce((sum, n) => sum + n.textContent.length, 0)));
  let count = 0, frameId;

  function finish() {
    cancelAnimationFrame(frameId);
    if (document.activeElement === skip) {
      reply.tabIndex = -1;
      reply.focus({ preventScroll: true });
    }
    skip.remove();
    reply.replaceChildren(who, ...content);
    reply.classList.remove('writing');
    reply.removeAttribute('aria-busy');
    finishReveal = null;
  }
  function tick(now) {
    const target = Math.floor((now - start) / ms) + 1;
    while (count < target) {
      if (steps.next().done) return finish();
      count++;
    }
    frameId = requestAnimationFrame(tick);
  }
  finishReveal = skip.onclick = finish;
  tick(start);
}
reducedMotion.onchange = () => finishReveal?.();
document.addEventListener('visibilitychange', () => { if (document.hidden) finishReveal?.(); });

function openChat(id, reveal = false) {
  current = id;
  $('log').replaceChildren();
  const c = find(id);
  let question, answer;
  c.messages.forEach((m, i) => {
    if (m.role === 'user') {
      question = addMine(m.content);
    } else {
      answer = showReply(m, i === c.messages.length - 1);
    }
  });
  if (c.messages.at(-1)?.role === 'user') waiting === id ? showWaiting() : showFailure(c);
  renderHistory();
  view('chat');
  if (reveal && c.messages.at(-1)?.role === 'assistant') revealReply(answer);
  if (reveal || waiting === id) question?.scrollIntoView({ block: 'start' });
  else $('log').scrollTop = $('log').scrollHeight;
}
function newChat() { current = null; $('log').replaceChildren(); renderHistory(); view('home'); $('q').focus(); }

let waiting = null;   // 답을 기다리는 대화 id
const showWaiting = () => addReply('<p class="finding" role="status">관련 공고를 찾고 있어요…</p><div class="wait" style="width:85%"></div><div class="wait" style="width:67%"></div><div class="wait" style="width:48%"></div>');

const NO_PROFILE = '내 정보를 불러오지 못해 일반 안내로 답했어요.';

// 로그인했는지 먼저 물어본다. 이때 Spring이 준 쿠키(CSRF)가 있어야 다음 POST가 통과한다
async function ask(messages) {
  let me = null;
  try { me = await fetch(SPRING + '/api/me/profile', { credentials: 'include' }); }
  catch (e) { console.warn('Spring에 연결하지 못함:', e.message); }   // 꺼져 있어도 일반 안내는 받을 수 있게
  const headers = { 'Content-Type': 'application/json' };
  if (me?.ok) headers['X-XSRF-TOKEN'] = document.cookie.match(/(?:^|; )XSRF-TOKEN=([^;]*)/)?.[1] ?? '';
  const r = await fetch((me?.ok ? SPRING : '') + '/api/chat', {
    method: 'POST', headers, credentials: me?.ok ? 'include' : 'same-origin', body: JSON.stringify({ messages }),
  });
  const data = await r.json();
  if (!r.ok) throw new Error(data.error || data.message || r.statusText);
  // 401은 로그인하지 않은 것이라 정상이다. 내 조건을 묻는 질문일 때만 비서로 가는 버튼을 보여 준다
  if (!me?.ok && me?.status !== 401) data.reply += '\n\n' + NO_PROFILE;
  if (data.personal) data.secretary = me?.ok ? 'profile' : me?.status === 401 ? 'login' : undefined;
  return data;
}

async function send(text) {
  text = text.trim();
  if (!text || busy) return;
  let c = find(current);
  if (!c) {
    c = { id: Date.now().toString(36), title: text.slice(0, 30), updated: Date.now(), messages: [] };
    chats.push(c);
  }
  // 답을 못 받은 질문 뒤에 새 질문을 적으면 앞의 것은 지운다. 남기면 다음 질문에 섞여 들어간다
  if (c.messages.at(-1)?.role === 'user') c.messages.pop();
  c.messages.push({ role: 'user', content: text });
  c.updated = Date.now(); save();
  $('q').value = '';
  busy = true; waiting = c.id;
  openChat(c.id);
  try {
    // 최근 20개만 문맥으로. 화면용 안내는 뺀다
    const data = await ask(c.messages.slice(-20).map(({ role, content }) => ({ role, content: content.replace(NO_PROFILE, '') })));
    c.messages.push({ role: 'assistant', content: data.reply, sources: data.sources, secretary: data.secretary });
    c.updated = Date.now(); save();
  } catch (e) {
    console.error('답변 실패:', e.message);
  } finally {
    busy = false; waiting = null;
    // 기다리는 동안 다른 대화를 열었으면 그 화면을 바꾸지 않는다
    if (current === c.id && document.body.classList.contains('chat')) {
      openChat(c.id, true);
    } else { renderHistory(); sync(); }
  }
}

// ---------- 입력창 ----------
function sync() {
  const t = $('q'), home = document.body.classList.contains('home');
  t.placeholder = busy ? '답변을 준비하고 있어요…' : home ? '궁금한 정책이나 필요한 지원을 적어 주세요' : '이어서 질문하기';
  t.style.height = 'auto';
  t.style.height = Math.min(t.scrollHeight, 156) + 'px';
  $('count').textContent = t.value ? `${t.value.length} / 1,000` : 'Shift + Enter로 줄바꿈';
  $('send').disabled = busy || !t.value.trim();
}
// 열고 닫거나 창 너비가 바뀌어도 입력 중인 줄이 잘리지 않도록 다시 잰다.
let inputWidth = 0;
new ResizeObserver(([entry]) => {
  if (entry.contentRect.width === inputWidth) return;
  inputWidth = entry.contentRect.width;
  if ($('q').value) sync();
}).observe($('q'));
$('q').addEventListener('input', sync);
$('q').addEventListener('keydown', (e) => {   // Enter 보내기, Shift+Enter 줄바꿈 (한글 조합 중 제외)
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send($('q').value); }
});
$('form').onsubmit = (e) => { e.preventDefault(); send($('q').value); };
document.querySelectorAll('.examples button').forEach((b) => (b.onclick = () => send(b.querySelector('span').textContent)));

newChat();
