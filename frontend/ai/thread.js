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
    if (uploaded && !confirm('다시 올리면 지금 정리한 내용과 적어 둔 답, 초안이 모두 지워져요. 계속할까요?')) return;
    const data = new FormData();
    files.forEach((f) => data.append('files', f));
    input.disabled = button.disabled = true;
    waiting.textContent = '파일을 읽고 있어요. 1분쯤 걸려요. 이 화면을 닫지 말고 기다려 주세요.';
    try {
      await api('POST', `/api/threads/${encodeURIComponent(id)}/form`, data);
      work = null; // 예전 양식에 적던 값은 버린다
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

function documentCard(title, open, list) {
  if (!list.length) return '';
  const rows = groupBy(list, (d) => squeeze(d.name));
  const doubt = rows.filter((same) => !same.every((d) => d.verified)).length;
  return fold(`${title} ${rows.length}개`, doubt ? `공고문에서 확인할 것 ${doubt}개` : '', open, el('ul', {}, ...rows.map(documentRow)));
}

// 유형을 고르면 그 유형의 서류를 펼친다. 나머지도 접어서 남겨 둔다: AI가 유형을 잘못 읽었을 수 있다
function documentCards(documents) {
  const type = work.type, by = (need) => documents.filter((d) => d.need === need), some = by('해당자');
  const must = documentCard('꼭 내는 서류', true, by('필수')), may = documentCard('원하면 내는 서류', false, by('선택'));
  if (!type) return [must, documentCard('해당하는 사람만 내는 서류', false, some), may];
  return [must,
    documentCard(`'${type}'(으)로 신청하면 확인할 서류`, true, some.filter((d) => d.types.includes(type))),
    documentCard('상황에 따라 내는 서류', false, some.filter((d) => !d.types.length)), may,
    documentCard('다른 유형의 서류', false, some.filter((d) => d.types.length && !d.types.includes(type)))];
}

// 지금 화면에서 적고 있는 것: { id, updatedAt, type, common, values, questions, replies, draft, busy, dirty }
// replies는 questions와 같은 순서의 답. busy는 AI를 기다리는 동안 보여 줄 말
let work = null;

function edited() {
  work.dirty = true;
  saveBar.refresh();
}

function valueInput(store, key, label) {
  const input = el('input', { type: 'text', maxLength: 500, autocomplete: 'off', value: store[key] ?? '' });
  input.addEventListener('input', () => {
    store[key] = input.value;
    if (store === work.common) root.querySelectorAll('[data-common]').forEach((e) => { if (e.dataset.common === key) e.textContent = input.value || '위의 내 정보에 적어 주세요'; });
    edited();
  });
  return el('label', { className: 'value' }, label, input);
}

function fieldRow(f) {
  const more = [squeeze(f.section) !== squeeze(f.label) && f.section, f.condition && '쓰는 때: ' + f.condition,
    f.fillBy === 'AI' && f.lengthGuide, f.kind === '작성일' && '내는 날 적어요'].filter(Boolean).join(' · ');
  const label = el('span', {}, f.label, more ? el('span', { className: 'sub' }, ` (${more})`) : '');
  if (f.fillBy !== 'USER') return el('li', {}, label);
  if (!f.common) return el('li', {}, valueInput(work.values, f.fieldId, label));
  const value = el('div', { className: 'filled' }, work.common[f.common] || '위의 내 정보에 적어 주세요');
  value.dataset.common = f.common;
  return el('li', {}, label, value);
}

function fieldGroups(fields) {
  return Object.entries(FILL).flatMap(([by, title]) => {
    const rows = fields.filter((f) => f.fillBy === by);
    return rows.length ? [el('p', { className: 'group' }, el('span', { className: 'tag ' + by.toLowerCase() }, `${title} ${rows.length}`)), el('ul', {}, ...rows.map(fieldRow))] : [];
  });
}

// 고른 유형이 내는 서식인지. 유형을 고르지 않았거나 서식에 유형이 없으면 모두 해당한다
const forMe = (types) => !work.type || !types?.length || types.includes(work.type);

function formCards(form) {
  const info = new Map(form.forms.map((f) => [f.name, f]));
  const mine = [], others = [];
  for (const fields of groupBy(form.fields, (f) => f.form)) {
    const name = fields[0].form, types = info.get(name)?.types ?? [];
    if (!forMe(types)) others.push(el('li', {}, name, el('div', { className: 'sub' }, types.join(', '))));
    else mine.push(fold(`${name} ${fields.length}칸`, info.get(name)?.who, fields.some((f) => f.fillBy === 'AI'), ...fieldGroups(fields)));
  }
  return [...mine, others.length ? fold(`다른 유형의 서식 ${others.length}개`, '', false, el('ul', {}, ...others)) : ''];
}

// 양식에 유형이 있을 때만 묻는다
function typeCard(types, redraw) {
  if (!types.length) return [];
  const select = el('select', {}, el('option', { value: '' }, '잘 모르겠어요 (모두 보기)'), ...types.map((t) => el('option', { value: t }, t)));
  select.value = work.type;
  select.addEventListener('change', () => {
    work.type = select.value;
    edited();
    redraw();
  });
  return [el('h2', {}, '신청 유형'), el('div', { className: 'card' },
    el('label', { className: 'value' }, '어떤 유형으로 신청하나요?', select),
    el('p', { className: 'sub' }, '고른 유형에 필요한 서류를 먼저 보여 드려요. 신청 자격이 되는지는 공고문에서 확인해 주세요.'))];
}

function commonCard(form, profile) {
  const names = [...new Set(form.fields.map((f) => f.common).filter(Boolean))];
  if (!names.length) return [];
  return [el('h2', {}, '내 정보'), el('div', { className: 'card' },
    el('p', { className: 'sub' }, '한 번만 적으면 신청자 칸에 모두 들어가요. 이 문서에만 저장하고 AI에는 보내지 않아요. 주민등록번호와 계좌번호는 적지 마세요.'),
    ...names.map((n) => valueInput(work.common, n, profile[n] && profile[n] === work.common[n] ? n + ' (프로필에서 가져옴)' : n)))];
}

// 화면 아래에 붙어 있는 임시저장 줄
const saveBar = (() => {
  const button = el('button', { type: 'button' }, '임시저장'), note = el('span', { className: 'sub' });
  const bar = el('div', { className: 'save' }, note, button);
  note.setAttribute('role', 'status');
  bar.refresh = (text) => {
    button.disabled = !work?.dirty || !!work.busy; // AI가 쓰는 동안에는 서버도 저장을 받지 않는다
    note.textContent = text ?? (work?.dirty ? '저장하지 않은 내용이 있어요' : '');
  };
  // 저장했으면 true. 질문과 초안을 만들기 전에도 부른다
  bar.save = async () => {
    const mine = work, now = () => JSON.stringify([mine.type, mine.common, mine.values, mine.replies]), sent = now();
    button.disabled = true;
    error.textContent = '';
    note.textContent = '저장하는 중';
    try {
      const saved = await api('PUT', `/api/threads/${encodeURIComponent(mine.id)}/answers`,
        { updatedAt: mine.updatedAt, applicantType: mine.type || null, common: mine.common, values: mine.values, replies: mine.replies });
      mine.updatedAt = saved.updatedAt;
      mine.dirty = sent !== now(); // 저장하는 동안 더 적었으면 다시 저장할 것이 있다
      if (work === mine) bar.refresh(mine.dirty ? undefined : `저장했어요 · ${time(saved.updatedAt)}`);
      return true;
    } catch (err) {
      if (work !== mine) return false;
      explain(err);
      bar.refresh('저장하지 못했어요');
      error.scrollIntoView({ block: 'center' });
      return false;
    }
  };
  button.addEventListener('click', bar.save);
  return bar;
})();

// 답에 없는 것은 AI가 [확인 필요: 무엇]으로 남긴다. 눈에 띄게 칠한다
const marked = (text) => text.split(/(\[확인 필요[^\]]*\])/).map((t, i) => (i % 2 ? el('mark', {}, t) : t));

function questionRow(q, i) {
  const input = el('textarea', { rows: 3, maxLength: 2000, value: work.replies[i] ?? '' });
  input.addEventListener('input', () => {
    work.replies[i] = input.value;
    edited();
  });
  return el('label', { className: 'value' }, q.question, q.example ? el('span', { className: 'sub example' }, '예(다른 분야): ' + q.example) : '', input);
}

function draftCard(field) {
  const text = work.draft.sections.find((s) => s.fieldId === field.fieldId)?.text;
  if (text === undefined) return el('div', { className: 'card' }, el('b', {}, field.label), el('p', { className: 'sub' }, '답이 없어서 쓰지 않았어요.'));
  const doubts = work.draft.review.filter((r) => r.fieldId === field.fieldId && !r.passed).flatMap((r) => r.details.map((d) => `${r.criterion}: ${d}`));
  return el('div', { className: 'card' }, el('b', {}, field.label), el('p', { className: 'draft' }, ...marked(text)),
    el('p', { className: 'sub' }, `${[...text].length}자${field.maxLength ? ` / ${field.maxLength}자까지` : ''}`),
    doubts.length ? el('div', { className: 'warn' }, '내기 전에 확인해 주세요', el('ul', {}, ...doubts.map((d) => el('li', {}, d))))
      : el('p', { className: 'sub' }, 'AI 검토에서 고칠 점을 찾지 못했어요. 사실과 맞는지는 직접 확인해 주세요.'));
}

// 서술 칸: 질문 만들기 → 답 적기 → 초안. 서술 칸이 없는 양식이면 아무것도 그리지 않는다
function writingArea(form) {
  const area = el('div');
  async function ask(path, busy) {
    const mine = work;
    mine.busy = busy; // 두 번 누르지 못하게 먼저 막는다
    draw();
    try {
      if (mine.dirty && !(await saveBar.save())) return;
      saveBar.refresh();
      error.textContent = '';
      const got = await api('POST', `/api/threads/${encodeURIComponent(mine.id)}/${path}`, { updatedAt: mine.updatedAt });
      mine.updatedAt = got.updatedAt;
      mine.questions = got.answers.questions; // 새 질문은 뒤에 붙으므로 적던 답의 순서는 그대로다
      mine.questions.forEach((q, i) => { mine.replies[i] ??= q.answer; });
      if (got.draft) mine.draft = got.draft;
    } catch (err) {
      if (work === mine) {
        explain(err);
        error.scrollIntoView({ block: 'center' });
      }
      return;
    } finally {
      mine.busy = '';
      if (work === mine) {
        draw();
        saveBar.refresh();
      }
    }
    if (work === mine) area.scrollIntoView({ block: 'start' });
  }
  function draw() {
    const types = new Map(form.forms.map((f) => [f.name, f.types]));
    const fields = form.fields.filter((f) => f.fillBy === 'AI' && forMe(types.get(f.form)));
    if (!fields.length) return area.replaceChildren();
    const has = (f) => work.questions.some((q) => q.fieldId === f.fieldId);
    const written = (f) => work.draft?.sections.some((s) => s.fieldId === f.fieldId) || work.draft?.skippedFields.includes(f.fieldId);
    const go = (text, path, busy) => {
      const button = el('button', { type: 'button', disabled: !!work.busy }, text);
      button.addEventListener('click', () => ask(path, busy));
      return button;
    };
    const status = el('p', { className: 'sub' }, work.busy || '');
    status.setAttribute('role', 'status');

    // 추가 질문은 따로 모아서 먼저 보여 준다
    const rows = (f, more) => work.questions.flatMap((q, i) => (q.fieldId === f.fieldId && !!q.more === more ? [questionRow(q, i)] : []));
    const cards = (more) => fields.flatMap((f) => {
      const list = rows(f, more);
      return list.length ? [el('div', { className: 'card' }, el('b', {}, f.label), ...list)] : [];
    });
    const extra = cards(true), first = cards(false), out = [el('h2', {}, '글쓰기')];
    if (fields.every(written)) {
      out.push(el('p', { className: 'sub lead' }, 'AI가 쓴 초안이에요. 노란 곳은 직접 채워야 해요. 고치기와 다시 쓰기는 다음 단계에서 만들 예정이에요.'),
        ...fields.map(draftCard), fold('내가 쓴 답', '', false, ...first, ...extra), status);
    } else if (!fields.every(has)) {
      out.push(...first, ...extra, el('div', { className: 'card' }, el('b', {}, `글로 써야 하는 칸이 ${fields.length}개 있어요`),
        el('ul', {}, ...fields.map((f) => el('li', {}, f.label))),
        el('p', { className: 'sub' }, '질문에 짧게 답하면 AI가 초안을 써 드려요.'),
        go('질문 만들기', 'questions', '질문을 만들고 있어요. 10초쯤 걸려요.'), status));
    } else {
      out.push(el('p', { className: 'warn lead' }, '여기 적은 답은 AI에 보내요. 이름, 주소, 연락처는 적지 마세요.'),
        ...(extra.length ? [el('p', { className: 'lead' }, '조금만 더 알려 주세요. 모르면 비워 두어도 돼요.'), ...extra, fold('앞에서 쓴 답', '', false, ...first)] : first),
        go('초안 만들기', 'drafts', '초안을 쓰고 검토하고 있어요. 길면 1분쯤 걸려요.'), status);
    }
    area.replaceChildren(...out);
  }
  return { area, draw };
}

// 양식에서 읽은 항목대로 그린다. 공고 종류에 따라 나누지 않는다
function formResult(form, profile) {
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

  if (!form.applicantTypes) out.push(el('p', { className: 'card warn skipped' }, '예전 방식으로 읽은 양식이에요. 맨 아래에서 다시 올리면 신청 유형과 내 정보를 쓸 수 있어요.'));

  // 유형을 바꾸면 이 세 곳만 다시 그린다. 적은 값은 work에 있어서 남는다
  const documents = el('div'), fields = el('div'), writing = writingArea(form);
  function redraw() {
    documents.replaceChildren(...documentCards(form.documents));
    fields.replaceChildren(...formCards(form));
    writing.draw();
  }
  redraw();
  out.push(...typeCard(form.applicantTypes ?? [], redraw),
    el('h2', {}, '필요 서류'), form.documents.length ? documents : el('p', { className: 'card sub' }, '필요 서류를 찾지 못했어요. 공고문을 함께 올려 주세요.'),
    ...commonCard(form, profile),
    el('h2', {}, '채울 칸'), form.fields.length ? fields : el('p', { className: 'card sub' }, '채울 칸을 찾지 못했어요. 신청서 양식을 함께 올려 주세요.'),
    writing.area, el('p', { className: 'sub lead' }, 'AI가 정리한 내용이라 틀릴 수 있어요. 내기 전에 공고문을 꼭 확인해 주세요.'));
  return out;
}

async function showDetail(id) {
  const box = el('div');
  root.replaceChildren(el('a', { className: 'sub', href: '#' }, '← 내 문서'), error, box);
  try {
    const t = await api('GET', '/api/threads/' + encodeURIComponent(id));
    if (location.hash !== '#' + id) return; // 기다리는 동안 다른 화면으로 넘어감
    work = { id, updatedAt: t.updatedAt, type: t.answers?.applicantType ?? '', common: { ...t.profile, ...t.answers?.common }, values: { ...t.answers?.values },
      questions: t.answers?.questions ?? [], replies: (t.answers?.questions ?? []).map((q) => q.answer), draft: t.drafts?.[0], busy: '', dirty: false };
    // 양식에 없는 프로필 값은 보내지 않는다
    for (const name of Object.keys(work.common)) if (!t.form?.fields.some((f) => f.common === name)) delete work.common[name];
    box.append(el('h1', {}, t.title), tag(t.status),
      el('span', { className: 'sub' }, `문서 ${t.threadId} · ${time(t.updatedAt)} 수정`),
      ...(t.form ? formResult(t.form, t.profile) : [el('h2', {}, '양식 올리기'), uploadCard(id, false)]));
    if (t.form) {
      box.append(el('h2', {}, '올린 파일'), fold(`파일 ${t.form.files.length}개 · 다시 올리기`, '', false,
        el('ul', {}, ...t.form.files.map((f) => el('li', { className: 'file', title: f }, f))), uploadCard(id, true)), saveBar);
      saveBar.refresh();
    }
  } catch (err) {
    explain(err);
  }
}

function show() {
  const id = location.hash.slice(1);
  if (work?.dirty) {
    if (id === work.id) return; // 아래에서 되돌린 주소
    if (!confirm('저장하지 않은 내용이 있어요. 저장하지 않고 나갈까요?')) {
      location.hash = work.id;
      return;
    }
  }
  work = null;
  error.textContent = '';
  return id ? showDetail(id) : showList();
}
addEventListener('hashchange', show);
addEventListener('beforeunload', (e) => { if (work?.dirty) e.preventDefault(); });
show();
