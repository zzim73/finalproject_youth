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
  text = text.replace(/(?:문서\s*(\d+)|(\d+)번\s*문서)(은|는|에서|의|에|를|을|가|이|보다)/g, (original, after, before, particle) => {
    const source = sources.find(s => s.number === Number(after ?? before));
    if (!source) return original;
    return '‘' + source.title + '’' + (['은', '는'].includes(particle) ? '의 경우' : particle);
  });
  const lines = esc(plain(text)).split('\n').filter((l) => l.trim());
  let html = '';
  const first = lines[0]?.replace(/^#+\s*|\*\*/g, '').trim() ?? '';
  if (lines.length > 1 && first.length <= HEADLINE_MAX && !/^([-*•]|\d+[.)])\s/.test(first)) { html = `<h2>${inline(first)}</h2>`; lines.shift(); }
  const kindOf = (l) => /^\s*[-*•]\s/.test(l) ? 'ul' : /^\s*\d+[.)]\s/.test(l) ? 'ol' : /^\s*\|.*\|\s*$/.test(l) ? 'table' : 'p';
  while (lines.length) {
    const kind = kindOf(lines[0]), group = [];
    do group.push(lines.shift()); while (kind !== 'p' && lines.length && kindOf(lines[0]) === kind);
    if (kind === 'table') { html += table(group); continue; }
    const facts = group.map((l) => l.match(FACT));
    if (kind === 'p') html += `<p>${inline(group[0].replace(/^#+\s*/, ''))}</p>`;
    else if (group.length > 1 && facts.every(Boolean)) html += `<dl class="facts${facts.some(f => f[2].length > 60) ? ' long' : ''}">${facts.map((f) => `<dt>${f[1]}</dt><dd>${inline(f[2])}</dd>`).join('')}</dl>`;
    else html += `<${kind}>${group.map((l) => `<li>${inline(l.replace(/^\s*([-*•]|\d+[.)])\s+/, ''))}</li>`).join('')}</${kind}>`;
  }
  return html;
}
function table(lines) {
  const [head, ...rows] = lines.filter((l) => !/^[\s|:-]+$/.test(l)).map((l) => l.trim().slice(1, -1).split('|').map((c) => inline(c.trim())));
  if (!head) return '';
  // 좁은 화면에서는 표만 옆으로 밀리게 감싼다
  return `<div class="table" tabindex="0" role="region" aria-label="비교 표"><table><thead><tr>${head.map((c) => `<th scope="col">${c}</th>`).join('')}</tr></thead><tbody>${
    rows.map((r) => `<tr>${r.map((c, i) => i ? `<td>${c}</td>` : `<th scope="row">${c}</th>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}
function inline(s) {
  return s
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
    .replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, '$1<a href="$2" target="_blank" rel="noopener">$2</a>');
}

// ---------- 출처 ----------
const KIND = { policy: '정책', recruit: '채용', training: '훈련', culture: '문화행사', housing_rent: '임대주택', housing_sale: '분양주택' };
const dayKey = () => new Date().toLocaleDateString('sv');
// 값은 서버가 공고에서 읽은 것(app/rag/card.py). 예전에 저장한 대화에는 없어 이름과 링크만 보여 준다
function sourceCard(s, today) {
  const status = today && s.card?.status;   // "오늘 마감"은 답한 날에만 맞는 말이라 다음 날부터는 뺀다
  const link = /^https?:\/\//.test(s.url || '')
    ? `<a href="${esc(s.url)}" target="_blank" rel="noopener" aria-label="${esc(s.title)} 원문 보기, 새 탭에서 열기">${s.kind === 'culture' ? '행사 정보' : '공고 원문'} 보기<img src="assets/icon-link.svg" alt=""></a>`
    : '<small>연결된 공고 링크가 없어요</small>';
  return `<article class="card"><p>${KIND[s.kind] ?? '공고'}${status ? `<b class="${esc(status.tone)}">${esc(status.text)}</b>` : ''}</p><h3>${esc(s.title)}</h3>${
    s.card?.facts.length ? `<dl>${s.card.facts.map((f) => `<dt>${esc(f.label)}</dt><dd>${esc(f.value)}</dd>`).join('')}</dl>` : ''}${link}</article>`;
}
// 답에 이미 적은 내용을 되풀이하지 않게, 카드는 누르면 오른쪽(휴대폰은 아래)에서 연다
function sourceList(sources = []) {
  if (!sources.length) return '';
  return `<button type="button" class="many" data-act="sources"><img src="assets/icon-file.svg" alt=""><b>공고 ${sources.length}건</b><span>${esc(sources[0].title)}</span><img src="assets/icon-chevron-blue.svg" alt=""></button>`;
}
function openSources(m) {
  $('sources').querySelector('div').innerHTML = m.sources.map((s) => sourceCard(s, m.day === dayKey())).join('');
  $('sources').showModal();
  $('sources').scrollTop = 0;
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
  else prepare(find(current)?.messages.at(-1), b);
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
  document.querySelectorAll('[data-thread]').forEach(b => {
    b.setAttribute('aria-expanded', String(!thread.inert));
    b.disabled = !toPrepare(find(current)?.messages.at(-1)).length;   // 마지막 답이 신청 서류가 있는 공고를 안내했을 때만
  });
}
// 신청 서류가 있는 공고만. 어느 공고인지는 주소로 넘기고, 여는 일은 thread.html이 한다
const toPrepare = (m) => (m?.sources ?? []).filter((s) => s.prepare);
function prepare(m, button) {
  const items = toPrepare(m), box = $('prepare');
  if (items.length < 2) { if (items.length) openThread(button, items[0].prepare); return; }
  box.querySelector('div').innerHTML = items.map((s, i) => `<button type="button" class="source" data-pick="${i}"><span>${esc(s.title)}</span><img src="assets/icon-chevron-blue.svg" alt=""></button>`).join('');
  box.onclick = (e) => {
    const pick = e.target.closest('[data-pick]');
    if (pick || e.target === box) box.close();
    if (pick) openThread(button, items[pick.dataset.pick].prepare);
  };
  box.showModal();
}
function openThread(button, item) {
  opener = button;
  const src = 'thread.html?' + new URLSearchParams({ itemId: item.item_id, threadType: item.thread_type });
  if (frame.getAttribute('src') !== src) frame.src = src;  // 같은 공고면 닫았다 열어도 작성 중인 화면을 유지한다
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
const PREPARE = '<button type="button" class="open-thread" data-act="prepare" aria-haspopup="dialog"><img src="assets/icon-file.svg" alt="">신청 준비하기</button>';
const who = (ready) => `<div class="who"><img src="assets/mongddang.png" alt="">청년몽땅 AI${ready ? PREPARE : ''}</div>`;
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
function addReply(html, actions = {}, ready = false) {
  const div = document.createElement('div');
  div.className = 'reply';
  div.innerHTML = who(ready) + html;
  div.onclick = (e) => actions[e.target.closest('[data-act]')?.dataset.act]?.(e.target.closest('[data-act]'));
  $('log').append(div);
  return div;
}

// ---------- 다른 조건으로 확인하기: 그 답의 판정에 쓴 조건만 바꿔 같은 질문을 다시 한다 ----------
const YES_NO = (yes, no) => [['true', yes], ['false', no]];
const list = (...names) => names.map((n) => [n, n]);
// 이름은 Spring의 프로필(ProfileDto)과 가구 조건(Household)의 칸 이름, 고를 말은 그 칸이 받는 말과 같다
const CONDITIONS = {
  birthDate: ['나이', '세'],
  regionSido: ['사는 곳', list('서울', '부산', '대구', '인천', '광주', '대전', '울산', '세종', '경기', '강원', '충북', '충남', '전북', '전남', '경북', '경남', '제주')],
  schoolStatus: ['학력', list('고졸 미만', '고교 재학', '고졸 예정', '고교 졸업', '대학 재학', '대졸 예정', '대학 졸업', '석·박사', '기타')],
  major: ['전공', list('인문계열', '사회계열', '상경계열', '이학계열', '공학계열', '예체능계열', '농산업계열', '기타')],
  jobStatus: ['취업 상태', list('미취업자', '재직자', '단기근로자', '일용근로자', '프리랜서', '자영업자', '(예비)창업자', '영농종사자', '기타')],
  hasWorkHistory: ['일한 경험', YES_NO('있음', '없음')],
  maritalStatus: ['결혼 여부', list('미혼', '기혼')],
  annualIncome: ['내 연소득', '만원'],
  medianIncome: ['가구 소득 (기준 중위소득 대비)', list('50% 이하', '50% 초과 100% 이하', '100% 초과 150% 이하', '150% 초과')],
  homeless: ['무주택', YES_NO('집이 없어요', '집이 있어요')],
  hasChildren: ['자녀', YES_NO('있음', '없음')],
};
const HOUSEHOLD = ['medianIncome', 'homeless', 'hasChildren'];
const MAN = 10000;
const trying = new Map();   // 대화 id → { 칸: 값 }. 저장하지 않으므로 새로고침하면 내 조건으로 돌아간다

// 나이는 생일로 판정한다. 오늘이 생일인 사람으로 바꾸면 꼭 그 나이가 된다
const bornAt = (age) => { const d = new Date(); d.setFullYear(d.getFullYear() - age); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
function ageOf(birth) {
  const [y, m, d] = birth.split('-').map(Number), now = new Date();
  return now.getFullYear() - y - (now.getMonth() + 1 < m || (now.getMonth() + 1 === m && now.getDate() < d) ? 1 : 0);
}
const toField = (key, value) => value == null ? '' : key === 'birthDate' ? ageOf(value) : key === 'annualIncome' ? value / MAN : value;
function fromField(key, text) {
  if (text === '') return null;
  if (key === 'birthDate') return bornAt(Number(text));
  if (key === 'annualIncome') return Math.round(Number(text) * MAN);
  return text === 'true' ? true : text === 'false' ? false : text;
}
function showCondition(key, value) {
  const [name, options] = CONDITIONS[key], text = String(toField(key, value));
  return `${name} ${text === '' ? '모름' : Array.isArray(options) ? options.find(([v]) => v === text)[1] : text + options}`;
}
async function openConditions(c, m) {
  let mine;
  try {
    const me = await fetch(SPRING + '/api/me/profile', { credentials: 'include' });
    if (!me.ok) throw new Error(me.status);
    mine = await me.json();
  } catch (e) {
    console.warn('프로필을 읽지 못함:', e.message);
    $('toast').textContent = '내 정보를 불러오지 못했어요. 로그인했는지 확인해 주세요.';
    return;
  }
  const now = { ...mine, ...trying.get(c.id) }, form = $('fields');
  form.innerHTML = m.conditions.map((key) => {
    const [name, options] = CONDITIONS[key], value = String(toField(key, now[key]));
    const field = Array.isArray(options)
      ? `<select name="${key}"><option value="">모름</option>${options.map(([v, label]) => `<option value="${v}"${v === value ? ' selected' : ''}>${label}</option>`).join('')}</select>`
      : `<span><input name="${key}" type="number" min="0" max="${key === 'birthDate' ? 120 : 100000}" value="${value}" placeholder="모름">${options}</span>`;
    return `<label><b>${name}</b>${field}</label>`;
  }).join('') + '<p class="error" role="alert"></p><button>이 조건으로 다시 확인하기</button>';
  form.oninput = () => { form.querySelector('.error').textContent = ''; };
  form.onsubmit = (e) => {
    e.preventDefault();
    // 앞에서 바꾼 조건 중 이번 답에 안 쓰인 것도 이어 가고, 내 정보와 같아진 칸은 뺀다
    const changed = { ...trying.get(c.id) };
    for (const key of m.conditions) {
      const text = form.elements[key].value;
      if (text === String(toField(key, mine[key]))) delete changed[key];
      else changed[key] = fromField(key, text);
    }
    if (!Object.keys(changed).length && !trying.has(c.id)) { form.querySelector('.error').textContent = '내 정보와 다른 조건을 하나 이상 골라 주세요.'; return; }
    if (Object.keys(changed).length) trying.set(c.id, changed); else trying.delete(c.id);   // 모두 되돌렸으면 내 조건으로 다시 답한다
    $('conditions').close();
    // "더 보기"는 앞 질문이 있어야 뜻이 통하므로 원래 질문으로 묻는다. 그 질문부터의 말은 빼야 앞 답의 공고도 다시 판정한다
    // 여러 번 바꿨으면 같은 질문이 이어져 있으므로 맨 처음 물은 자리까지 올라간다
    const asked = (end) => c.messages.slice(0, end).findLastIndex((x) => x.role === 'user' && x.content !== MORE);
    let at = asked();
    for (let i = asked(at); i >= 0 && c.messages[i].content === c.messages[at].content; i = asked(at)) at = i;
    send(c.messages[at].content, at);
  };
  $('conditions').showModal();
}
$('conditions').onclick = (e) => { if (e.target === $('conditions')) $('conditions').close(); };
$('untry').onclick = () => { trying.delete(current); sync(); $('q').focus(); $('toast').textContent = '다음 질문부터 내 조건으로 답해요.'; setTimeout(() => ($('toast').textContent = ''), 3000); };

const MORE = '더 보기';   // 답변 지시(app/rag/answer.py)가 이 말로 앞 답과 겹치지 않는 공고를 이어 보여 준다
function showReply(m, last) {
  // 공고 없이 답했으면(범위 밖이거나 더 물어볼 때) 질문 예시로 가는 길을 준다. 예전 대화에는 sources가 없다
  const examples = m.sources?.length === 0 ? '<div class="act"><button type="button" data-act="examples">질문 예시 보기</button></div>' : '';
  // 추천 질문은 마지막 답변에만 보여 주고, 선택하면 같은 대화에서 바로 보낸다. 이어서 물을 질문은 서버가 정하고, 마땅한 것이 없으면 비어 있다
  const next = last && !busy ? [m.more && MORE, m.follow].filter(Boolean) : [];
  const suggestion = next.map((q, i) => `<button class="follow" type="button" data-act="follow${i}">${esc(q)}</button>`).join('');
  const tried = m.tried ? '<p class="tried">바꾼 조건으로 확인한 답이에요.</p>' : '';
  const change = last && !busy && m.conditions?.length ? `<div class="change"><p>${m.conditions.map((key) => CONDITIONS[key][0].replace(/ \(.*/, '')).join(', ')}에 따라 결과가 달라질 수 있어요.</p><button type="button" data-act="conditions">${m.tried ? '또 다른 조건으로 확인하기' : '다른 조건으로 확인하기'}</button></div>` : '';
  const html = md(m.content, m.sources) + tried + secretaryButton(m.secretary) + sourceList(m.sources) + change;
  return addReply(html + examples + suggestion, {
    sources: () => openSources(m), conditions: () => openConditions(find(current), m), examples: newChat, secretary: openSecretary,
    follow0: () => send(next[0]), follow1: () => send(next[1]), prepare: (button) => prepare(m, button),
  }, toPrepare(m).length > 0);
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
function newChat() { current = null; $('log').replaceChildren(); renderHistory(); view('home'); loadQuestions(); $('q').focus(); }

let waiting = null;   // 답을 기다리는 대화 id
const showWaiting = () => addReply('<p class="finding" role="status">관련 공고를 찾고 있어요…</p><div class="wait" style="width:85%"></div><div class="wait" style="width:67%"></div><div class="wait" style="width:48%"></div>');

// 동의는 사람마다 이 브라우저에만 남는다. 동의서 내용을 바꾸면 버전을 올려 다시 받는다
// shortcut: 다른 기기에서는 다시 묻고 서버에 동의 기록이 없음, 실제로 공개하기 전에 DB에 남길 것
const CONSENT = 'youth-ai-consent-v1';
const consents = () => JSON.parse(localStorage.getItem(CONSENT) || '{}');
const agreements = ['use', 'abroad', 'sensitive'];

function syncConsent() {
  const box = $('consentForm').elements;
  $('agreeAll').checked = agreements.every((name) => box[name].checked);
  $('consentYes').disabled = !(box.use.checked && box.abroad.checked);
}
$('consentForm').addEventListener('change', (e) => {
  if (e.target === $('agreeAll')) agreements.forEach((name) => { $('consentForm').elements[name].checked = e.target.checked; });
  syncConsent();
});

// 답: { profile: 내 정보를 써도 되는지, sensitive: 장애인 여부도 써도 되는지 }. 고르지 않고 닫으면 저장하지 않아 다음에 다시 묻는다
function askConsent(userId) {
  const box = $('consent'), fields = $('consentForm').elements, saved = consents()[userId];
  agreements.forEach((name) => { fields[name].checked = Boolean(name === 'sensitive' ? saved?.sensitive : saved?.profile); });
  syncConsent();
  box.returnValue = '';
  return new Promise((done) => {
    box.onclose = () => {
      const agreed = box.returnValue === 'yes', choice = { profile: agreed, sensitive: agreed && fields.sensitive.checked };
      if (box.returnValue) localStorage.setItem(CONSENT, JSON.stringify({ ...consents(), [userId]: { ...choice, at: new Date().toISOString() } }));
      else if (saved) return done(saved);
      $('openConsent').hidden = !consents()[userId];
      done(choice);
    };
    box.querySelectorAll('details').forEach((d) => { d.open = false; });
    box.showModal();
    box.querySelector('.terms').scrollTop = 0;
  });
}
async function whoami() {
  const r = await fetch(SPRING + '/api/me', { credentials: 'include' });
  if (!r.ok) throw new Error('로그인한 사람을 확인하지 못함: ' + r.status);
  return (await r.json()).userId;
}
$('openConsent').addEventListener('click', async () => {
  try { await askConsent(await whoami()); }
  catch (e) { console.warn(e.message); $('openConsent').hidden = true; }   // 로그아웃했으면 바꿀 동의도 없다
});

const NO_PROFILE = '내 정보를 불러오지 못해 일반 안내로 답했어요.';

// 로그인했는지 먼저 물어본다. 이때 Spring이 준 쿠키(CSRF)가 있어야 다음 POST가 통과한다
async function ask(messages, changed) {
  let me = null;
  try { me = await fetch(SPRING + '/api/me/profile', { credentials: 'include' }); }
  catch (e) { console.warn('Spring에 연결하지 못함:', e.message); }   // 꺼져 있어도 일반 안내는 받을 수 있게
  const guest = me?.status === 401;
  let choice = { profile: false, sensitive: false };
  if (me?.ok) {
    const userId = await whoami();
    choice = consents()[userId] ?? await askConsent(userId);
    $('openConsent').hidden = !consents()[userId];
  }
  const headers = { 'Content-Type': 'application/json' };
  // 동의하지 않았으면 로그인 전과 같은 길로 보낸다. 내 정보로 만든 앞 답에도 나이 같은 정보가 있어 공고 이름만 남긴다
  const personal = choice.profile;
  const body = { messages: messages.map(({ role, content, sources, mine }) => ({ role, content: (mine && !personal ? '앞에서 안내한 답' : content) + sourceNames({ sources }) })) };
  if (personal) headers['X-XSRF-TOKEN'] = document.cookie.match(/(?:^|; )XSRF-TOKEN=([^;]*)/)?.[1] ?? '';
  if (personal) {
    const saved = await me.json(), profile = { ...saved }, household = {};
    for (const [key, value] of Object.entries(changed ?? {})) (HOUSEHOLD.includes(key) ? household : profile)[key] = value;
    if (changed?.regionSido !== undefined) profile.regionGu = null;   // 다른 시·도에 내 구가 붙지 않게
    // 장애인만 빼면 "장애인이 아님"으로 판정되므로 특별 조건 전체를 "모름"으로 둔다
    const hidden = !choice.sensitive && profile.specialConditions?.includes('장애인');
    if (hidden) profile.specialConditions = null;
    if (changed || hidden) Object.assign(body, { profile, household });
  }
  const r = await fetch((personal ? SPRING : '') + '/api/chat', {
    method: 'POST', headers, credentials: personal ? 'include' : 'same-origin', body: JSON.stringify(body),
  });
  const data = await r.json();
  if (!r.ok) throw new Error(data.error || data.message || r.statusText);
  // 401은 로그인하지 않은 것이라 정상이다. 내 조건을 묻는 질문일 때만 비서로 가는 버튼을 보여 준다
  if (!me?.ok && !guest) data.reply += '\n\n' + NO_PROFILE;
  if (data.personal) data.secretary = personal ? 'profile' : guest ? 'login' : undefined;
  data.tried = Boolean(personal && changed);
  data.mine = personal;
  return data;
}

// 답이 공고 이름을 줄여 말해도 "이 공고들"이 무엇인지 서버가 알 수 있게 출처 이름을 붙인다. 서버(app/rag/answer.py)가 답할 때는 뗀다
const sourceNames = (m) => m.sources?.length ? `\n\n[출처] ${m.sources.map((s) => s.title).join(' / ')}` : '';

// until: 다시 물을 때 문맥으로 보낼 앞 말의 수. 비우면 모두
async function send(text, until) {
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
  // 바꾼 조건이 맞으면 서버는 더 바꿀 것이 없다고 보지만, 견줘 보는 중이므로 앞에서 고르던 조건을 이어서 보여 준다
  const before = until === undefined ? [] : c.messages.findLast((m) => m.role === 'assistant')?.conditions ?? [];
  try {
    // 최근 20개만 문맥으로. 화면용 안내는 뺀다
    const data = await ask([...c.messages.slice(0, until ?? -1), c.messages.at(-1)].slice(-20).map((m) => ({ role: m.role, content: m.content.replace(NO_PROFILE, ''), sources: m.sources, mine: m.mine })), trying.get(c.id));
    c.messages.push({ role: 'assistant', content: data.reply, sources: data.sources, secretary: data.secretary, more: data.more, follow: data.follow, conditions: Object.keys(CONDITIONS).filter((key) => before.includes(key) || data.conditions?.includes(key)), tried: data.tried, mine: data.mine, day: dayKey() });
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
  const changed = document.body.classList.contains('chat') && trying.get(current);
  $('trying').hidden = !changed;
  if (changed) $('trying').querySelector('span').textContent = Object.entries(changed).map(([key, value]) => showCondition(key, value)).join(', ');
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

// ---------- 첫 화면 질문 ----------
// 로그인 전에는 누구인지 묻지 않고 나이대만 고르게 한다
const AGE_QUESTIONS = {
  20: [['자격증', '자격증 시험 응시료 지원받을 수 있어?'], ['취업', '취업 준비할 때 들을 수 있는 교육 있어?'], ['저축', '청년 청약통장은 어떤 혜택이 있어?']],
  30: [['주거', '청년이 신청할 수 있는 공공임대 있어?'], ['전세', '전세보증보험 보증료 지원받을 수 있어?'], ['육아', '아기를 키우면 매달 받는 지원금 있어?']],
};
const AGE_BASIS = { 20: '19~29세', 30: '30~34세' };   // 자료가 나이를 나눈 구간
const SHOWN_QUESTIONS = 3;
function showQuestions(questions) {
  $('qs').innerHTML = questions.map(([label, text]) => `<button type="button"><b>${esc(label)}</b><span>${esc(text)}</span></button>`).join('');
  $('qs').querySelectorAll('button').forEach((b) => (b.onclick = () => send(b.querySelector('span').textContent)));
}
function showAge(age) {
  $('ages').hidden = false;
  $('ages').querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', b.dataset.age === String(age)));
  $('exTitle').textContent = `${age}대라면 이런 질문은 어때요?`;
  $('basis').innerHTML = `국민권익위원회가 분석한 청년 민원 41만여 건(2025년 7월~2026년 6월)에서 ${AGE_BASIS[age]}가 많이 낸 분야를 참고했어요. <a href="https://www.korea.kr/briefing/pressReleaseView.do?newsId=156772695" target="_blank" rel="noopener">자료 보기</a>`;
  showQuestions(AGE_QUESTIONS[age]);
}
$('ages').onclick = (e) => { if (e.target.dataset.age) showAge(e.target.dataset.age); };

// 로그인했으면 내 조건으로 고른 질문으로 바꾼다. 로그인하지 않았거나 Spring이 꺼져 있으면 나이대 질문을 그대로 둔다
async function loadQuestions() {
  showAge(20);
  let mine;
  try {
    const r = await fetch(SPRING + '/api/chat/starters', { credentials: 'include' });
    if (!r.ok) { if (r.status !== 401) console.warn('내 조건에 맞는 질문을 받지 못함:', r.status); return; }
    mine = await r.json();
    $('openConsent').hidden = !consents()[await whoami()];
  } catch (e) { console.warn('내 조건에 맞는 질문을 받지 못함:', e.message); return; }
  const age = mine.thirties ? 30 : 20, questions = mine.questions.map((q) => [q.label, q.question]);
  if (!questions.length) { showAge(age); return; }
  const rest = AGE_QUESTIONS[age].filter(([, text]) => !questions.some(([, mineText]) => mineText === text)).slice(0, SHOWN_QUESTIONS - questions.length);
  $('ages').hidden = true;
  $('exTitle').textContent = '이런 질문은 어때요?';
  // 다른 조건이 더 있을 수 있어 "받을 수 있다"고 말하지 않는다. 채워 넣은 질문이 섞이면 모두 내 조건으로 고른 것이 아니다
  $('basis').textContent = `비서에 저장한 내 조건과 어긋나지 않는 정책에서 ${rest.length ? questions.length + '개를 ' : ''}골랐어요.`;
  showQuestions([...questions, ...rest]);
}

newChat();
