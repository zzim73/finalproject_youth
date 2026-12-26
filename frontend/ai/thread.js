// 문서 작성 스레드 화면. 나중에 채팅 옆 패널로 옮기기 쉽게 #thread 안에만 그린다
// shortcut: 내 컴퓨터의 Spring 주소, 배포하면 바꿈
const SPRING = 'http://localhost:8080';
// shortcut: 챗봇과 비서가 공고를 넘겨주기 전까지 쓰는 임시 버튼. 내 컴퓨터 DB의 가상 공고(docs/local_seed.sql)
const TEST_ITEMS = [
  ['housing_rent:test-iksan-1', '익산 행복주택 1단지'],
  ['housing_rent:test-iksan-2', '익산 행복주택 2단지 (1단지와 같은 공고)'],
  ['housing_rent:test-gwangju-1', '광주첨단 행복주택 (창업인)'],
];
// Spring의 업로드 제한과 같은 값. Spring이 다시 확인한다
const MAX_FILES = 10, MAX_MB = 1, MAX_TOTAL_MB = 10;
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
  const headers = {}, upload = body instanceof FormData; // 파일은 브라우저가 알아서 모양을 정한다
  if (body && !upload) headers['Content-Type'] = 'application/json';
  if (method !== 'GET') headers['X-XSRF-TOKEN'] = document.cookie.match(/(?:^|; )XSRF-TOKEN=([^;]*)/)?.[1] ?? '';
  const res = await fetch(SPRING + path, { method, headers, credentials: 'include', body: upload ? body : body && JSON.stringify(body) });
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

// 올리기 전에 거를 것. 문제가 없으면 빈 글자
function fileProblem(files) {
  if (!files.length) return '양식 파일을 골라 주세요.';
  if (files.length > MAX_FILES) return `파일은 ${MAX_FILES}개까지 올릴 수 있어요.`;
  const wrong = files.find((f) => !/\.(hwpx?|pdf)$/i.test(f.name));
  if (wrong) return `'${wrong.name}'은(는) 올릴 수 없어요. HWP, HWPX, PDF 파일만 올릴 수 있어요.`;
  const big = files.find((f) => f.size > MAX_MB * 1024 * 1024);
  if (big) return `'${big.name}'이(가) ${MAX_MB}MB를 넘어요. 공고문이 PDF라면 한글 파일로 올려 보세요.`;
  // 파일 말고 함께 보내는 글자도 있어서 조금 여유를 둔다
  if (files.reduce((sum, f) => sum + f.size, 0) > (MAX_TOTAL_MB - 0.1) * 1024 * 1024) return `파일을 모두 합쳐 ${MAX_TOTAL_MB}MB보다 작아야 해요.`;
  return '';
}

function uploadCard(id, uploaded) {
  const input = el('input', { type: 'file', multiple: true, accept: '.hwp,.hwpx,.pdf' });
  input.setAttribute('aria-label', '양식과 공고문 파일');
  const button = el('button', { type: 'submit' }, uploaded ? '다시 올리기' : '올리고 정리하기');
  const waiting = el('p', { className: 'sub' });
  waiting.setAttribute('role', 'status');
  const form = el('form', { className: 'card' },
    el('b', {}, '신청서 양식과 공고문을 함께 올려 주세요'),
    el('p', { className: 'sub' }, '공고문도 올리면 필요 서류까지 정리해 드려요. 같은 공고문이 한글과 PDF로 있으면 한글 파일 하나만 올려 주세요.'),
    el('p', { className: 'warn' }, '아무것도 적지 않은 빈 양식만 올려 주세요. 적힌 이름이나 주소가 AI에 전달될 수 있어요.'),
    input, button, waiting);
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const files = [...input.files];
    error.textContent = fileProblem(files);
    if (error.textContent) return;
    if (uploaded && !confirm('다시 올리면 지금 정리한 내용과 적어 둔 답이 지워져요. 계속할까요?')) return;
    const data = new FormData();
    files.forEach((f) => data.append('files', f));
    input.disabled = button.disabled = true;
    waiting.textContent = '파일을 읽고 있어요. 1분쯤 걸려요. 이 화면을 닫지 말고 기다려 주세요.';
    try {
      await api('POST', `/api/threads/${encodeURIComponent(id)}/form`, data);
      if (location.hash === '#' + id) await showDetail(id);
    } catch (err) {
      if (location.hash === '#' + id) explain(err);
    }
    input.disabled = button.disabled = false;
    waiting.textContent = '';
  });
  return form;
}

const FILL = { AI: '초안을 도와줄 칸', USER: '직접 적을 값', SELF: '원본에 직접 작성' };
const NEED = { 필수: '꼭 내는 서류', 해당자: '해당하는 사람만 내는 서류', 선택: '원하면 내는 서류' };
const period = (from, to) => (from || to ? `${from ?? '?'} ~ ${to ?? '?'}` : '파일에서 찾지 못했어요');

// 접었다 펴는 상자
function fold(title, sub, open, ...children) {
  return el('details', { className: 'card', open },
    el('summary', {}, title, sub ? el('div', { className: 'sub' }, sub) : ''), ...children);
}

// 같은 것끼리 모으기. 처음 나온 순서를 지킨다
function groupBy(list, key) {
  const groups = new Map();
  for (const x of list) groups.set(key(x), [...(groups.get(key(x)) ?? []), x]);
  return [...groups.values()];
}

// 띄어쓰기만 다른 이름은 같은 것으로 본다
const squeeze = (s) => (s ?? '').replace(/\s/g, '');

// 이름이 같은 서류는 한 줄로 묶고 조건을 아래에 모은다
function documentRow(same) {
  const conditions = [...new Set(same.map((d) => d.condition).filter(Boolean))];
  const files = [...new Set(same.map((d) => d.formFile).filter(Boolean))];
  return el('li', {}, same[0].name,
    ...conditions.map((c) => el('div', { className: 'sub' }, conditions.length > 1 ? '· ' + c : c)),
    ...files.map((f) => el('div', { className: 'sub file', title: f }, '서식: ' + f)),
    same.every((d) => d.verified) ? '' : el('div', { className: 'warn' }, '원문에서 근거를 찾지 못했어요. 공고문을 확인해 주세요.'));
}

function documentCard(need, title, documents) {
  const list = documents.filter((d) => d.need === need);
  if (!list.length) return '';
  const rows = groupBy(list, (d) => squeeze(d.name));
  const doubt = rows.filter((same) => !same.every((d) => d.verified)).length;
  return fold(`${title} ${rows.length}개`, doubt ? `공고문에서 확인할 것 ${doubt}개` : '', need === '필수', el('ul', {}, ...rows.map(documentRow)));
}

function fieldRow(f) {
  const more = [squeeze(f.section) !== squeeze(f.label) && f.section, f.condition && '쓰는 때: ' + f.condition, f.fillBy === 'AI' && f.lengthGuide].filter(Boolean).join(' · ');
  return el('li', {}, f.label, more ? el('span', { className: 'sub' }, ` (${more})`) : '');
}

function fieldGroups(fields) {
  return Object.entries(FILL).flatMap(([by, title]) => {
    const rows = fields.filter((f) => f.fillBy === by);
    return rows.length ? [el('p', { className: 'group' }, el('span', { className: 'tag ' + by.toLowerCase() }, `${title} ${rows.length}`)), el('ul', {}, ...rows.map(fieldRow))] : [];
  });
}

// 양식에서 읽은 항목대로 그린다. 공고 종류에 따라 나누지 않는다
function formResult(form) {
  const out = [];
  if (form.skipped.length) {
    out.push(el('div', { className: 'card warn skipped' }, el('b', {}, '읽지 못한 파일이 있어요'),
      ...form.skipped.map((s) => el('div', {}, `${s.file}: ${s.reason}`))));
  }
  const n = form.notice;
  out.push(el('h2', {}, '공고에서 읽은 내용'), el('dl', { className: 'card' },
    el('dt', {}, '접수 기간'), el('dd', {}, period(n.applyStart, n.applyEnd)),
    ...(n.docsStart || n.docsEnd ? [el('dt', {}, '서류 제출'), el('dd', {}, period(n.docsStart, n.docsEnd))] : []),
    el('dt', {}, '신청 방법'), el('dd', {}, n.applyMethods.join(', ') || '파일에서 찾지 못했어요')));

  out.push(el('h2', {}, '필요 서류'));
  if (!form.documents.length) out.push(el('p', { className: 'card sub' }, '필요 서류를 찾지 못했어요. 공고문을 함께 올려 주세요.'));
  out.push(...Object.entries(NEED).map(([need, title]) => documentCard(need, title, form.documents)));

  out.push(el('h2', {}, '채울 칸'));
  if (!form.fields.length) out.push(el('p', { className: 'card sub' }, '채울 칸을 찾지 못했어요. 신청서 양식을 함께 올려 주세요.'));
  const who = new Map(form.forms.map((f) => [f.name, f.who]));
  out.push(...groupBy(form.fields, (f) => f.form).map((fields) =>
    fold(`${fields[0].form} ${fields.length}칸`, who.get(fields[0].form), fields.some((f) => f.fillBy === 'AI'), ...fieldGroups(fields))));
  out.push(el('p', { className: 'sub' }, 'AI가 정리한 내용이라 틀릴 수 있어요. 내기 전에 공고문을 꼭 확인해 주세요. 값 적기와 초안은 다음 단계에서 만들 예정이에요.'));
  return out;
}

async function showDetail(id) {
  const box = el('div');
  root.replaceChildren(el('a', { className: 'sub', href: '#' }, '← 내 문서'), error, box);
  try {
    const t = await api('GET', '/api/threads/' + encodeURIComponent(id));
    if (location.hash !== '#' + id) return; // 기다리는 동안 다른 화면으로 넘어감
    box.append(el('h1', {}, t.title), tag(t.status),
      el('span', { className: 'sub' }, `문서 ${t.threadId} · ${time(t.updatedAt)} 수정`),
      ...(t.form ? formResult(t.form) : [el('h2', {}, '양식 올리기'), uploadCard(id, false)]));
    if (t.form) {
      box.append(el('h2', {}, '올린 파일'), fold(`파일 ${t.form.files.length}개 · 다시 올리기`, '', false,
        el('ul', {}, ...t.form.files.map((f) => el('li', { className: 'file', title: f }, f))), uploadCard(id, true)));
    }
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
