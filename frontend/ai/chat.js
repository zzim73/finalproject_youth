// 청년몽땅 AI 채팅: 대화 기록은 브라우저(localStorage)에 저장, 답변은 /api/chat(app/routes/chat.py → 공고 검색 → OpenAI)
const KEY = 'youth-ai-chats';
const $ = (id) => document.getElementById(id);
let chats = JSON.parse(localStorage.getItem(KEY) || '[]');
let current = null;   // 현재 대화 id
let busy = false;

const save = () => localStorage.setItem(KEY, JSON.stringify(chats));
const esc = (s) => s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

// 최소한의 마크다운: 굵게, 링크, 목록, 줄바꿈 (HTML은 먼저 이스케이프)
function md(text) {
  const lines = esc(text).split('\n');
  let html = '', list = null;
  for (const raw of lines) {
    const ul = raw.match(/^\s*[-*•]\s+(.*)/), ol = raw.match(/^\s*\d+[.)]\s+(.*)/);
    const kind = ul ? 'ul' : ol ? 'ol' : null;
    if (list && kind !== list) { html += `</${list}>`; list = null; }
    if (kind && !list) { html += `<${kind}>`; list = kind; }
    html += kind ? `<li>${inline((ul || ol)[1])}</li>` : (raw.trim() ? inline(raw) + '<br>' : '<br>');
  }
  if (list) html += `</${list}>`;
  return html.replace(/(<br>){3,}/g, '<br><br>');
}
function inline(s) {
  return s
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
    .replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, '$1<a href="$2" target="_blank" rel="noopener">$2</a>');
}

// 답에 쓴 공고 목록. 예전에 저장된 대화에는 sources가 없다
function sourceList(sources = []) {
  if (!sources.length) return '';
  const items = sources.map((s) => {
    const title = esc(s.title);
    return `<li>[${s.number}] ` + (/^https?:\/\//.test(s.url || '')
      ? `<a href="${esc(s.url)}" target="_blank" rel="noopener">${title}</a>` : `${title} (링크 없음)`) + '</li>';
  });
  return `<div class="sources"><strong>출처</strong><ul>${items.join('')}</ul></div>`;
}

// ---------- 상단 인사 멘트 (원본처럼 타이핑) ----------
function typeGreeting() {
  const parts = [['궁금한 ', ''], ['청년정책', 'blue'], [', 편하게 물어보세요. 딱 맞는 ', ''], ['지원', 'blue'], ['을 찾아드릴게요.', '']];
  const el = $('typing');
  let i = 0, j = 0;
  (function tick() {
    if (i >= parts.length) return el.classList.add('done');
    const [text, cls] = parts[i];
    if (j === 0) el.insertAdjacentHTML('beforeend', cls ? `<span class="${cls}"></span>` : '<span></span>');
    el.lastElementChild.textContent += text[j++];
    if (j >= text.length) { i++; j = 0; }
    setTimeout(tick, 45);
  })();
}

// ---------- 왼쪽 대화 기록 ----------
function ago(t) {
  const m = Math.floor((Date.now() - t) / 60000);
  if (m < 1) return '방금 전';
  if (m < 60) return `${m}분 전`;
  if (m < 1440) return `${Math.floor(m / 60)}시간 전`;
  return new Date(t).toLocaleDateString('ko-KR', { month: 'long', day: 'numeric' });
}
function renderHistory() {
  const ul = $('histChats');
  const sorted = [...chats].sort((a, b) => b.updated - a.updated);
  ul.innerHTML = sorted.length ? '' : '<li class="hist-empty">아직 대화가 없어요.</li>';
  for (const c of sorted) {
    const li = document.createElement('li');
    li.className = 'lnb-item';
    li.innerHTML = `<a href="#" class="hist-link${c.id === current ? ' active' : ''}">
        <span class="hist-title">${esc(c.title)}</span><span class="hist-time">${ago(c.updated)}</span></a>
      <button type="button" class="hist-del" aria-label="대화 삭제"><i class="bi bi-x"></i></button>`;
    li.querySelector('a').onclick = (e) => { e.preventDefault(); openChat(c.id); };
    li.querySelector('.hist-del').onclick = () => {
      if (!confirm('이 대화를 삭제할까요?')) return;
      chats = chats.filter((x) => x.id !== c.id); save();
      if (current === c.id) newChat(); else renderHistory();
    };
    ul.appendChild(li);
  }
}
// 대화 목록 / 제작 문서 탭 (제작 문서는 문서 작성 AI 연결 후 채움)
document.querySelectorAll('.side-tab').forEach((t) => (t.onclick = () => {
  document.querySelectorAll('.side-tab').forEach((x) => { x.classList.toggle('on', x === t); x.setAttribute('aria-selected', x === t); });
  $('histChats').hidden = t.dataset.tab !== 'chats';
  $('histDocs').hidden = t.dataset.tab !== 'docs';
}));

// ---------- 메시지 ----------
function addMsg(role, text, sources) {
  $('empty').style.display = 'none';
  const div = document.createElement('div');
  div.className = `msg ${role}`;
  div.innerHTML = role === 'user'
    ? `<div class="bubble"></div>`
    : `<div class="avatar"><img src="assets/ai.gif" alt=""></div><div class="bubble"></div>`;
  const b = div.querySelector('.bubble');
  if (role === 'user') b.textContent = text; else b.innerHTML = text === null ? '<span class="dots"><span></span><span></span><span></span></span>' : md(text) + sourceList(sources);
  $('log').appendChild(div);
  $('log').scrollTop = $('log').scrollHeight;
  return b;
}
function openChat(id) {
  $('side').hidePopover();   // 좁은 화면에서 열어 둔 메뉴 닫기
  current = id;
  const c = chats.find((x) => x.id === id);
  $('log').querySelectorAll('.msg').forEach((m) => m.remove());
  $('empty').style.display = c && c.messages.length ? 'none' : '';
  (c ? c.messages : []).forEach((m) => addMsg(m.role, m.content, m.sources));
  renderHistory();
}
function newChat() { current = null; openChat(null); $('q').focus(); }

async function send(text) {
  text = text.trim();
  if (!text || busy) return;
  let c = chats.find((x) => x.id === current);
  if (!c) {
    c = { id: Date.now().toString(36), title: text.slice(0, 30), updated: Date.now(), messages: [] };
    chats.push(c); current = c.id;
  }
  c.messages.push({ role: 'user', content: text });
  c.updated = Date.now(); save(); renderHistory();
  addMsg('user', text);
  $('q').value = ''; resize();
  busy = true; $('send').disabled = true;
  const bubble = addMsg('assistant', null);
  try {
    const r = await fetch('/api/chat', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ messages: c.messages.slice(-20) }),   // 최근 20개만 문맥으로
    });
    const data = await r.json();
    if (!r.ok) throw new Error(data.error || r.statusText);
    bubble.innerHTML = md(data.reply) + sourceList(data.sources);
    c.messages.push({ role: 'assistant', content: data.reply, sources: data.sources });
    c.updated = Date.now(); save(); renderHistory();
  } catch (e) {
    bubble.classList.add('error');
    bubble.textContent = '답변을 받지 못했어요. 잠시 후 다시 시도해 주세요. (' + e.message + ')';
  } finally {
    busy = false; $('send').disabled = false;
    $('log').scrollTop = $('log').scrollHeight;
  }
}

function resize() { const t = $('q'); t.style.height = 'auto'; t.style.height = Math.min(t.scrollHeight, 160) + 'px'; }
$('q').addEventListener('input', resize);
$('q').addEventListener('keydown', (e) => {   // Enter 보내기, Shift+Enter 줄바꿈 (한글 조합 중 제외)
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send($('q').value); }
});
$('form').onsubmit = (e) => { e.preventDefault(); send($('q').value); };
$('newChat').onclick = newChat;
document.querySelectorAll('.suggest button').forEach((b) => (b.onclick = () => send(b.textContent)));

typeGreeting();
renderHistory();
$('q').focus();
