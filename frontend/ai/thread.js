// 문서 작성 스레드 화면. 나중에 채팅 옆 패널로 옮기기 쉽게 #thread 안에만 그린다
// shortcut: 내 컴퓨터의 Spring 주소, 배포하면 바꿈
const SPRING = 'http://localhost:8080';
// shortcut: 챗봇과 비서가 공고를 넘겨주기 전까지 쓰는 임시 버튼. 내 컴퓨터 DB의 가상 공고(docs/local_seed.sql)
const TEST_ITEMS = [
  ['housing_rent:test-iksan-1', '익산 행복주택 1단지'],
  ['housing_rent:test-iksan-2', '익산 행복주택 2단지 (1단지와 같은 공고)'],
  ['housing_rent:test-gwangju-1', '광주첨단 행복주택 (창업인)'],
];
const STATUS = { OPEN: '작성 중', DONE: '저장 완료' };
const root = document.getElementById('thread');

// 태그 하나 만들기. 글자는 항상 글자로만 넣어서 공고 제목에 든 HTML이 실행되지 않는다
function el(tag, props = {}, ...children) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...children);
  return e;
}

// Spring에 부탁하기. 쿠키를 같이 보내고, GET이 아니면 CSRF 값도 붙인다
async function api(method, path, body) {
  const headers = {};
  if (body) headers['Content-Type'] = 'application/json';
  if (method !== 'GET') headers['X-XSRF-TOKEN'] = document.cookie.match(/(?:^|; )XSRF-TOKEN=([^;]*)/)?.[1] ?? '';
  const res = await fetch(SPRING + path, { method, headers, credentials: 'include', body: body && JSON.stringify(body) });
  const data = await res.json();
  if (!res.ok) throw data;
  return data;
}

const error = el('p', { className: 'error' });
error.setAttribute('role', 'alert');
function explain(err) {
  error.textContent = err.code ? err.message : '서버에 연결하지 못했어요. 잠시 후 다시 시도해 주세요.';
  if (err.code === 'LOGIN_REQUIRED') error.append(' ', el('a', { href: SPRING + '/login.html' }, '로그인하러 가기'));
}

const tag = (status) => el('span', { className: status === 'DONE' ? 'tag done' : 'tag' }, STATUS[status] ?? status);
const time = (iso) => new Date(iso).toLocaleString('ko-KR', { dateStyle: 'medium', timeStyle: 'short' });

function openCard([itemId, name]) {
  const button = el('button', { type: 'button' }, '스레드 열기');
  button.addEventListener('click', async () => {
    button.disabled = true;
    error.textContent = '';
    try {
      location.hash = (await api('POST', '/api/threads', { itemId, threadType: 'HOUSING' })).threadId;
    } catch (err) {
      explain(err);
      button.disabled = false;
    }
  });
  return el('div', { className: 'card' }, el('b', {}, name), button);
}

async function showList() {
  const rows = el('div'), more = el('button', { type: 'button', hidden: true }, '더 보기');
  let cursor = '0';
  async function load() {
    more.disabled = true;
    try {
      const page = await api('GET', '/api/threads?cursor=' + cursor);
      rows.append(...page.items.map((t) => el('a', { className: 'card', href: '#' + t.threadId },
        el('b', {}, t.title), tag(t.status), el('span', { className: 'sub' }, time(t.updatedAt)))));
      if (!rows.children.length) rows.append(el('p', { className: 'sub' }, '아직 만든 문서가 없어요. 위에서 공고를 골라 시작해 보세요.'));
      cursor = page.nextCursor;
      more.hidden = !cursor;
    } catch (err) {
      explain(err);
    }
    more.disabled = false;
  }
  more.addEventListener('click', load);
  root.replaceChildren(
    el('h1', {}, '문서 작성'), el('p', { className: 'sub' }, '공고를 고르면 낼 서류와 채울 내용을 정리해 드려요.'),
    el('h2', {}, '공고 고르기 (시험용)'), error, ...TEST_ITEMS.map(openCard),
    el('h2', {}, '내 문서'), rows, more);
  await load();
}

async function showDetail(id) {
  const box = el('div');
  root.replaceChildren(el('a', { className: 'sub', href: '#' }, '← 내 문서'), error, box);
  try {
    const t = await api('GET', '/api/threads/' + encodeURIComponent(id));
    if (location.hash !== '#' + id) return; // 기다리는 동안 다른 화면으로 넘어감
    box.append(el('h1', {}, t.title), tag(t.status),
      el('h2', {}, '문서 정보'),
      el('dl', { className: 'card' }, el('dt', {}, '문서 번호'), el('dd', {}, String(t.threadId)),
        el('dt', {}, '만든 날'), el('dd', {}, time(t.createdAt)), el('dt', {}, '수정한 날'), el('dd', {}, time(t.updatedAt))),
      el('h2', {}, '양식 올리기'), el('p', { className: 'card sub' }, '다음 단계에서 만들 예정이에요.'));
  } catch (err) {
    explain(err);
  }
}

function show() {
  error.textContent = '';
  const id = location.hash.slice(1);
  return id ? showDetail(id) : showList();
}
addEventListener('hashchange', show);
show();
