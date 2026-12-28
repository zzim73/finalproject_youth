// 문서 작성 스레드 화면. 나중에 채팅 옆 패널로 옮기기 쉽게 #thread 안에만 그린다
// shortcut: 내 컴퓨터의 Spring 주소, 배포하면 바꿈
const SPRING = 'http://localhost:8080';
// shortcut: 챗봇과 비서가 공고를 넘겨주기 전까지 쓰는 임시 버튼. 내 컴퓨터 DB의 가상 공고(docs/local_seed.sql)
const TEST_ITEMS = [
  ['housing_rent:test-iksan-1', 'HOUSING', '익산 행복주택 1단지'],
  ['housing_rent:test-iksan-2', 'HOUSING', '익산 행복주택 2단지 (1단지와 같은 공고)'],
  ['housing_rent:test-gwangju-1', 'HOUSING', '광주첨단 행복주택 (창업인)'],
  ['policy:test-1', 'POLICY', '청년 정책'],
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
function explain(err, where = error) {
  where.textContent = err.code ? err.message : '서버에 연결하지 못했어요. 잠시 후 다시 시도해 주세요.';
  if (err.code === 'LOGIN_REQUIRED') where.append(' ', el('a', { href: SPRING + '/login.html' }, '로그인하러 가기'));
}

const tag = (status) => el('span', { className: status === 'DONE' ? 'tag done' : 'tag' }, STATUS[status] ?? status);
const time = (iso) => new Date(iso).toLocaleString('ko-KR', { dateStyle: 'medium', timeStyle: 'short' });

// 몽땅이의 말과 그 아래 카드
function say(text, ...cards) {
  return el('div', { className: 'msg' }, el('div', { className: 'avatar' }, el('img', { src: 'assets/ai.gif', alt: '' })),
    el('div', { className: 'talk' }, el('p', { className: 'bubble' }, text), ...cards));
}

// 내가 한 일을 한 줄로
function mine(text, ...more) {
  return el('div', { className: 'msg user' }, el('div', { className: 'talk' }, el('p', { className: 'bubble' }, text), ...more));
}

function openCard([itemId, threadType, name]) {
  const button = el('button', { type: 'button' }, '스레드 열기');
  button.addEventListener('click', async () => {
    button.disabled = true;
    error.textContent = '';
    try {
      location.hash = (await api('POST', '/api/threads', { itemId, threadType })).threadId;
    } catch (err) {
      explain(err);
      button.disabled = false;
    }
  });
  return el('div', { className: 'card open' }, el('b', {}, name), button);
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
    el('h1', {}, '문서 작성'), error,
    say('어떤 공고를 준비할까요? 낼 서류와 채울 내용을 정리해 드릴게요. (시험용 공고예요)', ...TEST_ITEMS.map(openCard)),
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
    el('p', { className: 'sub' }, `HWP, HWPX, PDF · 하나에 ${MAX_MB}MB까지. 같은 공고문이 한글과 PDF로 있으면 한글 파일만 올려 주세요.`),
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

function period(from, to) {
  if (from && to) return `${from} ~ ${to}`;
  if (from) return `${from}부터 (끝나는 날은 공고문에서 확인해 주세요)`;
  return to ? `${to}까지` : '파일에서 찾지 못했어요';
}

// 접었다 펴는 상자. more는 이름 아래에 작게 보이는 글자나 태그
function fold(title, more, open, ...children) {
  return el('details', { className: 'card', open },
    el('summary', {}, title, more ? el('span', { className: 'sub' }, more) : ''), ...children);
}

// 다시 그려도 펼친 상자가 접히지 않게 기억한다
function remember(box, opened, key) {
  box.open = opened.get(key) ?? box.open;
  box.addEventListener('toggle', () => opened.set(key, box.open));
  return box;
}

// 같은 것끼리 모으기. 처음 나온 순서를 지킨다
function groupBy(list, key) {
  const groups = new Map();
  for (const x of list) groups.set(key(x), [...(groups.get(key(x)) ?? []), x]);
  return [...groups.values()];
}

// 띄어쓰기만 다른 이름은 같은 것으로 본다
const squeeze = (s) => (s ?? '').replace(/\s/g, '');

// 이름이 같은 서류는 한 줄로 묶는다. 조건과 서식 파일은 누르면 나온다
function documentRow(same) {
  const conditions = [...new Set(same.map((d) => d.condition).filter(Boolean))];
  const files = [...new Set(same.map((d) => d.formFile).filter(Boolean))];
  const doubt = !same.every((d) => d.verified);
  if (!conditions.length && !files.length && !doubt) return el('li', {}, same[0].name);
  return el('li', {}, el('details', {}, el('summary', {}, same[0].name, doubt ? el('span', { className: 'tag check' }, '확인 필요') : ''),
    ...conditions.map((c) => el('div', { className: 'sub' }, c)),
    ...files.map((f) => el('div', { className: 'sub' }, '서식: ' + f)),
    doubt ? el('div', { className: 'warn' }, '원문에서 근거를 찾지 못했어요. 공고문을 확인해 주세요.') : ''));
}

function documentList(title, list) {
  const rows = groupBy(list, (d) => squeeze(d.name));
  return rows.length ? [el('p', { className: 'group' }, `${title} ${rows.length}개`), el('ul', { className: 'docs' }, ...rows.map(documentRow))] : [];
}

// 나에게 필요한 서류만 펼치고 나머지는 한 줄로 접는다. 없애지는 않는다: AI가 유형을 잘못 읽었을 수 있다
function documentCards(documents) {
  const type = work.type, by = (need) => documents.filter((d) => d.need === need), some = by('해당자');
  const main = [...documentList('꼭 내는 서류', by('필수')), ...(type ? documentList(`${type} 유형이 내는 서류`, some.filter((d) => d.types.includes(type))) : [])];
  const rest = [
    ...documentList(type ? '상황에 따라 내는 서류' : '해당하는 사람만 내는 서류', type ? some.filter((d) => !d.types.length) : some),
    ...documentList('원하면 내는 서류', by('선택')),
    ...(type ? documentList('다른 유형의 서류', some.filter((d) => d.types.length && !d.types.includes(type))) : [])];
  const count = rest.reduce((sum, e) => sum + (e.tagName === 'UL' ? e.children.length : 0), 0);
  return [main.length ? el('div', { className: 'card' }, ...main) : '', count ? fold(`그 밖의 서류 ${count}개`, '해당되는 것이 있는지 한 번만 봐 주세요', false, ...rest) : ''];
}

// 지금 화면에서 적고 있는 것: { id, updatedAt, type, picked, common, values, questions, replies, drafts, texts, status, step, busy, dirty, changed }
// type은 고른 유형이고 "잘 모르겠어요"면 빈 글자, picked는 둘 중 하나라도 직접 골랐는지. replies는 questions와 같은 순서의 답. drafts는 최근 것부터, texts는 drafts[0]을 고치고 있는 글(칸 번호 → 글). step은 보고 있는 단계,
// busy는 AI를 기다리는 동안 보여 줄 말, changed는 값이 바뀔 때마다 개수와 버튼을 다시 그리는 일
let work = null;

function edited() {
  work.dirty = true;
  saveBar.refresh();
}

function valueInput(store, key, label) {
  const input = el('input', { type: 'text', maxLength: 500, autocomplete: 'off', value: store[key] ?? '' });
  input.addEventListener('input', () => {
    store[key] = input.value;
    edited();
  });
  return el('label', { className: 'value' }, label, input);
}

// 고른 유형이 내는 서식인지. 유형을 고르지 않았거나 서식에 유형이 없으면 모두 해당한다
const forMe = (types) => !work.type || !types?.length || types.includes(work.type);

// 고른 유형이 내는 서식의 칸
function myFields(form) {
  const types = new Map(form.forms.map((f) => [f.name, f.types]));
  return form.fields.filter((f) => forMe(types.get(f.form)));
}
const writingFields = (form) => myFields(form).filter((f) => f.fillBy === 'AI');
const valueOf = (f) => (f.fillBy === 'AI' ? work.texts[f.fieldId] : f.common ? work.common[f.common] : work.values[f.fieldId])?.trim() ?? '';

// 꼭 적을 정보. 여러 서식에 되풀이되는 값은 한 번만 센다
// 해당자만 적는 칸과, 나에게 해당하는지 모르는 서식(위임장 등)은 비어 있어도 남은 것으로 보지 않는다
function mustFill(form) {
  const sure = new Set(form.forms.filter((f) => (f.types?.length ? f.types.includes(work.type) : !f.who)).map((f) => f.name));
  const must = form.fields.filter((f) => f.fillBy === 'USER' && f.when === '항상' && sure.has(f.form));
  return groupBy(must, (f) => f.common ?? f.fieldId).map((same) => same[0]);
}

// 다 쓴 서술 칸. 안 써도 되는 칸을 건너뛴 것도 다 쓴 것으로 본다
const isWritten = (f) => (valueOf(f) && !gaps(valueOf(f)).length) || !!work.drafts[0]?.skippedFields.includes(f.fieldId);

// 아직 저장한 적 없는 스레드에 프로필 값이 미리 채워져 있으면 다음·질문·승인 전에 함께 저장한다
const needsSave = (mine) => mine.dirty || (!mine.saved && Object.values(mine.common).some(Boolean));

// 화면 아래에 붙어 있는 줄: 저장 상태, 임시저장, 다음. 저장하지 못한 까닭도 적던 자리에서 보이게 여기에 둔다
const saveBar = (() => {
  const button = el('button', { type: 'button', className: 'ghost' }, '임시저장'), note = el('span', { className: 'sub' }), next = el('span'), fault = el('p', { className: 'error' });
  const bar = el('div', { className: 'save' }, fault, note, button, next);
  fault.setAttribute('role', 'alert');
  note.setAttribute('role', 'status');
  bar.next = next;
  bar.fault = fault;
  bar.refresh = (text) => {
    root.querySelector('#status')?.replaceChildren(...(work ? [tag(work.status)] : []));
    button.disabled = !work?.dirty || !!work.busy; // AI가 쓰는 동안에는 서버도 저장을 받지 않는다
    note.textContent = text ?? (work?.dirty ? '저장하지 않은 내용이 있어요' : '');
    work?.changed?.();
  };
  // 저장했으면 true. 다음으로 갈 때, 질문과 초안을 만들기 전에도 부른다
  bar.save = async () => {
    const mine = work, now = () => JSON.stringify([mine.type, mine.common, mine.values, mine.replies, mine.texts]), sent = now(), texts = { ...mine.texts };
    button.disabled = true;
    error.textContent = fault.textContent = '';
    note.textContent = '저장하는 중';
    try {
      const saved = await api('PUT', `/api/threads/${encodeURIComponent(mine.id)}/answers`,
        { updatedAt: mine.updatedAt, applicantType: mine.type || null, common: mine.common, values: mine.values, replies: mine.replies, sections: mine.drafts.length ? texts : null });
      mine.updatedAt = saved.updatedAt;
      mine.saved = true;
      mine.status = 'OPEN'; // 저장 완료였어도 고치면 작성 중
      for (const s of mine.drafts[0]?.sections ?? []) if (texts[s.fieldId] !== s.text) Object.assign(s, { text: texts[s.fieldId], edited: true });
      mine.dirty = sent !== now(); // 저장하는 동안 더 적었으면 다시 저장할 것이 있다
      if (work === mine) bar.refresh(mine.dirty ? undefined : `저장했어요 · ${time(saved.updatedAt)}`);
      return true;
    } catch (err) {
      if (work !== mine) return false;
      explain(err, fault);
      bar.refresh('저장하지 못했어요');
      return false;
    }
  };
  button.addEventListener('click', bar.save);
  return bar;
})();

// 1단계 서류: 유형을 고르면 그 유형의 서류만 보여 준다
function docsStep(form) {
  const area = el('div', { className: 'step' }), n = form.notice, types = form.applicantTypes ?? [], warn = el('p', { className: 'warn' });
  warn.setAttribute('role', 'alert');
  function draw() {
    const chips = [...types, ''].map((t) => {
      const chip = el('button', { type: 'button', className: 'chip' }, t || '잘 모르겠어요');
      chip.setAttribute('aria-pressed', work.picked && work.type === t);
      chip.addEventListener('click', () => {
        if (work.picked && work.type === t) return;
        work.type = t;
        work.picked = true;
        warn.textContent = '';
        edited();
        draw();
        area.querySelector('.chip[aria-pressed=true]').focus();
      });
      return chip;
    });
    area.replaceChildren(
      say(types.length ? '공고를 읽었어요. 어떤 유형으로 신청하세요?' : '공고를 읽었어요.',
        form.skipped.length ? el('div', { className: 'card warn' }, el('b', {}, '읽지 못한 파일이 있어요'), ...form.skipped.map((s) => el('div', {}, `${s.file}: ${s.reason}`))) : '',
        form.applicantTypes ? '' : el('p', { className: 'card warn' }, '예전 방식으로 읽은 양식이에요. 위의 "다시 올리기"를 하면 신청 유형과 내 정보를 쓸 수 있어요.'),
        el('dl', { className: 'card' }, el('dt', {}, '접수'), el('dd', {}, period(n.applyStart, n.applyEnd)),
          ...(n.docsStart || n.docsEnd ? [el('dt', {}, '서류 제출'), el('dd', {}, period(n.docsStart, n.docsEnd))] : []),
          el('dt', {}, '방법'), el('dd', {}, n.applyMethods.join(', ') || '파일에서 찾지 못했어요')),
        ...(types.length ? [el('div', { className: 'chips' }, ...chips), warn] : [])),
      form.documents.length ? say('이 서류를 준비해 주세요. 신청 자격은 공고문에서 확인해 주세요.', ...documentCards(form.documents))
        : say('필요 서류를 찾지 못했어요. 공고문을 함께 올려 주세요.'));
  }
  // 고르지 않고 넘어가려고 할 때
  function ask() {
    warn.textContent = '신청 유형을 먼저 골라 주세요. 모르면 "잘 모르겠어요"를 눌러 주세요.';
    const chip = area.querySelector('.chip');
    chip.focus({ preventScroll: true });
    chip.scrollIntoView({ block: 'center' });
  }
  return { area, draw, ask };
}

// 2단계 내 정보: 직접 적을 값만 묻는다. 원본에 직접 쓸 칸은 마무리에서 알려 준다
const COMMON = ['성명', '생년월일', '성별', '전화번호', '이메일', '주소'];
function infoStep(form, profile) {
  const area = el('div', { className: 'step' }), counts = [];
  function draw() {
    const fields = myFields(form).filter((f) => f.fillBy === 'USER'), info = new Map(form.forms.map((f) => [f.name, f]));
    const names = COMMON.filter((n) => fields.some((f) => f.common === n));
    counts.length = 0;
    const own = groupBy(fields.filter((f) => !f.common), (f) => f.form).map((list) => {
      const count = el('span', { className: 'tag' });
      counts.push(() => { count.textContent = `${list.filter(valueOf).length}/${list.length}`; });
      return el('details', { className: 'row' }, el('summary', {}, list[0].form, count),
        info.get(list[0].form)?.who ? el('p', { className: 'sub' }, info.get(list[0].form).who) : '',
        ...list.map((f) => {
          const more = [squeeze(f.section) !== squeeze(f.label) && f.section, f.condition && '쓰는 때: ' + f.condition].filter(Boolean).join(' · ');
          return valueInput(work.values, f.fieldId, el('span', {}, f.label, more ? el('span', { className: 'sub' }, ` (${more})`) : ''));
        }));
    });
    area.replaceChildren(fields.length
      ? say('신청서에 들어갈 정보를 적어 주세요. 지금 모르는 것은 비워 두어도 돼요.',
        names.length ? el('div', { className: 'card' }, el('b', {}, '내 정보'), el('p', { className: 'sub' }, '한 번만 적으면 모든 서식에 들어가요.'),
          ...names.map((n) => valueInput(work.common, n, profile[n] && profile[n] === work.common[n] ? n + ' (프로필에서 가져옴)' : n))) : '',
        own.length ? el('div', { className: 'card' }, el('b', {}, '서식마다 따로 적을 것'), el('p', { className: 'sub' }, '내야 하는 서식만 눌러서 적어 주세요.'), ...own) : '',
        el('p', { className: 'sub' }, 'AI에는 보내지 않아요. 주민등록번호와 계좌번호는 적지 마세요.'))
      : say(form.fields.length ? '여기에서 적을 정보는 없어요. 다음으로 넘어가 주세요.' : '채울 칸을 찾지 못했어요. 신청서 양식을 함께 올려 주세요.'));
    refresh();
  }
  const refresh = () => counts.forEach((f) => f());
  return { area, draw, refresh };
}

// 답에 없는 것은 AI가 [확인 필요: 무엇]으로 남긴다
const gaps = (text) => text.match(/\[확인 필요[^\]]*\]/g) ?? [];

// AI가 짐작한 것을 확인받는 질문. "네"라고 한 것만 글에 쓰고, 다르면 직접 적는다
function confirmRow(q, i, changed) {
  const answers = [['맞아요', '네'], ['아니에요', '아니요']], own = () => !answers.some(([, value]) => value === work.replies[i]);
  const input = el('input', { type: 'text', maxLength: 2000, autocomplete: 'off', placeholder: '다르면 직접 적기' });
  input.setAttribute('aria-label', '직접 적기: ' + q.question);
  const set = (value) => {
    work.replies[i] = value;
    draw();
    changed();
  };
  const chips = answers.map(([name, value]) => {
    const chip = el('button', { type: 'button', className: 'chip' }, name);
    chip.addEventListener('click', () => {
      input.value = '';
      set(work.replies[i] === value ? '' : value); // 한 번 더 누르면 취소
    });
    return chip;
  });
  const draw = () => chips.forEach((chip, n) => chip.setAttribute('aria-pressed', work.replies[i] === answers[n][1]));
  input.value = own() ? work.replies[i] ?? '' : '';
  input.addEventListener('input', () => set(input.value));
  draw();
  const row = el('div', { className: 'value confirm' }, el('div', {}, q.question), el('div', { className: 'chips' }, ...chips), input);
  row.setAttribute('role', 'group');
  row.setAttribute('aria-label', q.question);
  return row;
}

// 한 칸의 질문들. rows는 [질문, 몇 번째 답인지]
function questionCard(f, rows, open) {
  const count = el('span', { className: 'tag' });
  const refresh = () => { count.textContent = `${rows.filter(([, i]) => work.replies[i]?.trim()).length}/${rows.length}`; };
  refresh();
  return el('details', { className: 'card', open }, el('summary', {}, f.label, count), ...rows.map(([q, i]) => {
    if (q.more) return confirmRow(q, i, () => { refresh(); edited(); });
    const input = el('textarea', { rows: 3, maxLength: 2000, value: work.replies[i] ?? '' });
    input.addEventListener('input', () => {
      work.replies[i] = input.value;
      refresh();
      edited();
    });
    return el('label', { className: 'value' }, q.question, q.example ? el('span', { className: 'sub example' }, '예(다른 분야): ' + q.example) : '', input);
  }));
}

// 초안 한 칸. 글 상자에서 바로 고친다
function draftSection(field) {
  const section = work.drafts[0].sections.find((s) => s.fieldId === field.fieldId);
  if (!section) return el('div', { className: 'sec' }, el('b', {}, field.label), el('p', { className: 'sub' }, '답이 없어서 쓰지 않았어요. 답을 적고 다시 쓰기를 눌러 주세요.'));
  const id = field.fieldId, note = el('div'), opened = new Map();
  // AI를 기다리는 동안 고치면 새 글이 올 때 사라지므로 잠근다
  const input = el('textarea', { rows: 6, maxLength: 10000, value: work.texts[id], readOnly: !!work.busy });
  input.setAttribute('aria-label', field.label);
  const doubts = work.drafts[0].review.filter((r) => r.fieldId === id && !r.passed).flatMap((r) => r.details.map((d) => `${r.criterion}: ${d}`));
  function check() {
    const text = work.texts[id], left = gaps(text), size = [...text].length, over = field.maxLength && size > field.maxLength;
    const edited = section.edited || text !== section.text;
    note.replaceChildren(
      el('p', { className: over ? 'warn' : 'sub' }, `${size}자${field.maxLength ? ` / ${field.maxLength}자까지` : ''}${edited ? ' · 직접 고친 글은 AI가 검토하지 않았어요' : doubts.length ? '' : ' · AI 검토에서 고칠 점 없음'}`),
      left.length ? el('div', { className: 'gaps' }, `직접 채울 곳 ${left.length}개`, el('ul', {}, ...left.map((g) => el('li', {}, g)))) : '',
      doubts.length ? remember(el('details', { className: 'warn' }, el('summary', {}, `${edited ? '고치기 전 글에서 ' : ''}확인할 점 ${doubts.length}개`), el('ul', {}, ...doubts.map((d) => el('li', {}, d)))), opened, 'doubts') : '');
  }
  input.addEventListener('input', () => {
    work.texts[id] = input.value;
    check();
    edited();
  });
  check();
  return el('div', { className: 'sec value' }, el('b', {}, field.label), input, note);
}

// 3단계 글쓰기: 질문 만들기 → 답 적기 → 초안. 서술 칸이 없는 양식이면 이 단계가 없다
function writeStep(form) {
  const area = el('div', { className: 'step' }), opened = new Map(), count = el('p', { className: 'sub' });
  let shown = []; // 지금 답할 질문이 몇 번째 답인지
  const refresh = () => { count.textContent = `질문 ${shown.length}개 중 ${shown.filter((i) => work.replies[i]?.trim()).length}개에 답했어요. 비워 두어도 돼요.`; };
  async function ask(path, busy, more = {}) {
    const mine = work;
    mine.busy = busy; // 두 번 누르지 못하게 먼저 막는다
    draw();
    saveBar.refresh();
    try {
      if (needsSave(mine) && !(await saveBar.save())) return;
      saveBar.refresh();
      error.textContent = '';
      const got = await api('POST', `/api/threads/${encodeURIComponent(mine.id)}/${path}`, { updatedAt: mine.updatedAt, ...more });
      mine.updatedAt = got.updatedAt;
      mine.saved = true;
      mine.status = 'OPEN';
      mine.questions = got.answers.questions; // 새 질문은 뒤에 붙으므로 적던 답의 순서는 그대로다
      mine.asked = !!got.answers.asked;
      mine.questions.forEach((q, i) => { mine.replies[i] ??= q.answer; });
      if (got.draft) {
        mine.drafts.unshift(got.draft);
        mine.texts = textsOf(got.draft);
        opened.clear(); // 새 글이 왔으니 답 상자는 접는다
      }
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
    const fields = writingFields(form);
    const has = (f) => work.questions.some((q) => q.fieldId === f.fieldId);
    const written = (f) => work.drafts[0]?.sections.some((s) => s.fieldId === f.fieldId) || work.drafts[0]?.skippedFields.includes(f.fieldId);
    const go = (text, path, busy, more) => {
      const button = el('button', { type: 'button', disabled: !!work.busy }, text);
      button.addEventListener('click', () => ask(path, busy, more));
      return button;
    };
    const status = el('p', { className: work.busy ? 'sub waiting' : 'sub' }, work.busy || '');
    status.setAttribute('role', 'status');
    const cards = (more, first) => fields.flatMap((f) => {
      const rows = work.questions.flatMap((q, i) => (q.fieldId === f.fieldId && !!q.more === more ? [[q, i]] : []));
      return rows.length ? [[f, rows]] : [];
    }).map(([f, rows]) => remember(questionCard(f, rows, more || first), opened, more + f.fieldId));
    const extra = cards(true), warn = el('p', { className: 'warn' }, '답은 AI에 보내요. 이름, 주소, 연락처는 적지 마세요.');

    if (fields.every(written)) {
      const label = new Map(form.fields.map((f) => [f.fieldId, f.label]));
      area.replaceChildren(say('초안을 썼어요. 글을 눌러 바로 고칠 수 있어요. 사실과 맞는지 꼭 확인해 주세요.',
        el('div', { className: 'card draftbox' }, el('div', { className: 'head2' }, '초안', el('span', { className: 'tag' }, `${work.drafts[0].version}번째 글`)), ...fields.map(draftSection)),
        remember(fold('답을 고쳐서 다시 쓰기', '지금 글은 이전 글에 남아요', false, warn, el('p', { className: 'sub' }, '직접 고친 글은 AI에 보내지 않아서 새 글에 들어가지 않아요.'),
          ...cards(false), ...extra, go('다시 쓰기', 'drafts', '새 글을 쓰고 있어요. 길면 1분쯤 걸려요')), opened, 'again'),
        work.drafts.length > 1 ? remember(fold(`이전 글 ${work.drafts.length - 1}개`, '', false, ...work.drafts.slice(1).map((d) => fold(`${d.version}번째 글`, time(d.createdAt), false,
          ...d.sections.flatMap((s) => [el('b', {}, label.get(s.fieldId) ?? ''), el('p', { className: 'draft' }, s.text)]),
          go('이 글로 돌아가기', 'drafts', '이전 글을 불러오고 있어요', { baseVersion: d.version })))), opened, 'old') : '', status));
    } else if (!fields.every(has)) {
      area.replaceChildren(say(`글로 써야 하는 칸이 ${fields.length}개 있어요. 칸마다 질문 하나에 짧게 답하면 초안을 써 드릴게요.`,
        el('div', { className: 'card' }, el('ul', {}, ...fields.map((f) => el('li', {}, f.label))),
          go('질문 만들기', 'questions', '질문을 만들고 있어요. 10초쯤 걸려요')), status));
    } else {
      const confirming = work.asked && extra.length > 0;
      shown = work.questions.flatMap((q, i) => (!!q.more === confirming && fields.some((f) => f.fieldId === q.fieldId) ? [i] : []));
      area.replaceChildren(say(confirming ? '적어 주신 것을 보고 짐작해 봤어요. 맞는 것만 눌러 주세요. 많이 확인해 줄수록 글이 자세해지고, "맞아요"를 누르지 않은 것은 쓰지 않아요.'
        : '편하게 답해 주세요. 짧아도 괜찮아요. 모자란 것은 제가 짐작해서 다시 여쭤볼게요.',
        warn, ...(confirming ? [...extra, remember(fold('앞에서 쓴 답', '', false, ...cards(false)), opened, 'before')] : cards(false, true)),
        count, confirming ? go('초안 만들기', 'drafts', '초안을 쓰고 검토하고 있어요. 길면 1분쯤 걸려요') : go('답 다 적었어요', 'drafts', '답을 읽고 있어요. 길면 1분쯤 걸려요'), status));
      refresh();
    }
  }
  return { area, draw, refresh };
}

// 4단계 마무리의 옮겨 적기: 적은 값과 글을 서식별로 복사한다. 원본 파일은 고치지 않는다
function copyArea(form) {
  const rows = el('div'), note = el('p', { className: 'sub' }), opened = new Map();
  note.setAttribute('role', 'status');
  // 한 서식에 같은 이름의 칸이 여러 개고 있는 곳이 다를 때만 어디 칸인지 붙인다: 성명 (대리인)
  const names = new Map(groupBy(form.fields, (f) => f.form + '\n' + squeeze(f.label)).flatMap((same) => same.map((f) => {
    const where = new Set(same.map((x) => x.section)).size > 1 && f.section ? [...f.section] : [];
    return [f, f.label + (where.length ? ` (${where.slice(0, 20).join('')}${where.length > 20 ? '…' : ''})` : '')];
  })));
  const nameOf = (f) => names.get(f), namesOf = (list) => [...new Set(list.map(nameOf))].join(', ');
  const groups = () => groupBy(myFields(form), (f) => f.form).map((fields) => {
    const mine = fields.filter((f) => f.fillBy !== 'SELF');
    return { name: fields[0].form, filled: mine.filter(valueOf), empty: mine.filter((f) => !valueOf(f)), self: fields.filter((f) => f.fillBy === 'SELF') };
  });
  // 문구는 위에 한 번만 나와서 아래쪽에서는 안 보인다. 누른 버튼에도 잠깐 결과를 적는다
  async function copy(b, text, what) {
    const left = gaps(text).length, name = b.dataset.name ??= b.textContent;
    const show = (result) => {
      b.textContent = result;
      clearTimeout(b.timer);
      b.timer = setTimeout(() => { b.textContent = name; }, 2000);
    };
    try {
      await navigator.clipboard.writeText(text);
      show('복사됨 ✓');
      note.textContent = `${what} 복사했어요.` + (left ? ` [확인 필요]가 ${left}곳 있으니 옮긴 뒤에 채워 주세요.` : '');
    } catch { // 브라우저가 복사를 막은 경우
      show('복사 실패');
      note.textContent = '복사하지 못했어요. 글을 직접 선택해서 복사해 주세요.';
    }
  }
  const button = (text, label, click) => {
    const b = el('button', { type: 'button' }, text);
    b.setAttribute('aria-label', label);
    b.addEventListener('click', () => click(b));
    return b;
  };
  const all = button('전체 복사', '전체 복사', (b) => copy(b, groups().filter((g) => g.filled.length).map((g) => [`■ ${g.name}`,
    ...g.filled.map((f) => (f.fillBy === 'AI' ? `${nameOf(f)}:\n${valueOf(f)}` : `${nameOf(f)}: ${valueOf(f)}`)),
    ...(g.empty.length ? [`(비어 있음) ${namesOf(g.empty)}`] : []), ...(g.self.length ? [`(원본에 직접 작성) ${namesOf(g.self)}`] : [])].join('\n')).join('\n\n'), '모두'));
  const area = say('적은 내용을 복사해서 원본 양식에 붙여 넣으세요. 서식을 누르면 하나씩 복사할 수 있어요.', el('div', { className: 'card' }, all, note, rows));
  function draw() {
    const list = groups();
    all.disabled = !list.some((g) => g.filled.length);
    rows.replaceChildren(...list.map((g) => {
      const count = [g.filled.length && `복사 ${g.filled.length}`, g.empty.length && `빈 칸 ${g.empty.length}`, g.self.length && `직접 쓰기 ${g.self.length}`].filter(Boolean).join(' · ');
      return remember(el('details', { className: 'row' }, el('summary', {}, g.name, el('span', { className: 'sub' }, count)),
        ...g.filled.map((f) => el('div', { className: 'copy' }, el('div', {}, el('div', { className: 'sub' }, nameOf(f)), el('div', { className: 'draft' }, valueOf(f))),
          button('복사', nameOf(f) + ' 복사', (b) => copy(b, valueOf(f), `'${f.label}'을(를)`)))),
        g.empty.length ? el('p', { className: 'sub' }, el('b', {}, '빈 칸'), namesOf(g.empty)) : '',
        g.self.length ? el('p', { className: 'sub' }, el('b', {}, '원본에 직접 쓸 칸'), namesOf(g.self)) : ''), opened, g.name);
    }));
  }
  return { area, draw };
}

// 4단계 마무리의 승인: 저장 완료로 바꾸기. 남은 것이 있으면 알려 주고, 그래도 할지는 사용자가 정한다
function finishArea(form) {
  const button = el('button', { type: 'button' }, '승인하고 저장 완료'), next = el('div'), n = form.notice;
  const area = say('', el('div', { className: 'card' }, button, next));
  function draw() {
    const done = work.status === 'DONE' && !work.dirty;
    area.querySelector('.bubble').textContent = done ? '저장 완료했어요. 이제 이렇게 하세요.' : '마지막이에요. 내용이 맞으면 승인해 주세요. 신청과 제출은 직접 하셔야 해요.';
    button.hidden = done;
    button.disabled = false;
    next.replaceChildren(...(done ? [el('ol', {},
      el('li', {}, '아래에서 복사해 원본 양식에 붙여 넣어요.'),
      el('li', {}, '서명, 날짜, 주민등록번호처럼 직접 쓸 칸을 채워요.'),
      el('li', {}, '필요 서류를 챙겨요.'),
      el('li', {}, `직접 신청해요. 접수: ${period(n.applyStart, n.applyEnd)}, 방법: ${n.applyMethods.join(', ') || '공고문에서 확인해 주세요'}`))]
      : [el('p', { className: 'sub' }, '나중에 고치면 다시 작성 중으로 바뀌어요.')]));
  }
  button.addEventListener('click', async () => {
    const mine = work;
    const need = writingFields(form);
    const skipped = new Set(mine.drafts[0]?.skippedFields ?? []);
    const left = need.filter((f) => gaps(mine.texts[f.fieldId] ?? '').length).length;
    const empty = need.filter((f) => !skipped.has(f.fieldId) && !mine.texts[f.fieldId]?.trim()).length;
    const over = need.filter((f) => f.maxLength && [...(mine.texts[f.fieldId] ?? '')].length > f.maxLength).length;
    const blank = mustFill(form).filter((f) => !valueOf(f)).length;
    const problems = [blank && `내 정보의 빈칸 ${blank}개`, empty && `글이 비어 있는 칸 ${empty}개`, left && `[확인 필요]가 남은 칸 ${left}개`, over && `글자 수를 넘은 칸 ${over}개`].filter(Boolean);
    if (problems.length && !confirm(`아직 남은 것이 있어요.\n${problems.join('\n')}\n그래도 저장 완료로 바꿀까요?`)) return;
    button.disabled = true;
    try {
      if (needsSave(mine) && !(await saveBar.save())) return;
      if (work !== mine || mine.dirty) return; // 저장하는 동안 더 고쳤으면 다시 누르게 한다
      error.textContent = saveBar.fault.textContent = '';
      const done = await api('POST', `/api/threads/${encodeURIComponent(mine.id)}/confirm`, { updatedAt: mine.updatedAt });
      Object.assign(mine, { updatedAt: done.updatedAt, status: done.status });
      if (work === mine) saveBar.refresh(mine.dirty ? undefined : '저장을 마쳤어요');
    } catch (err) {
      if (work !== mine) return;
      explain(err, saveBar.fault);
    } finally {
      if (work === mine) draw();
    }
  });
  return { draw, area };
}

function finishStep(form) {
  const approve = finishArea(form), copying = copyArea(form);
  const draw = () => {
    approve.draw();
    copying.draw();
  };
  return { area: el('div', { className: 'step' }, approve.area, copying.area), draw, refresh: draw };
}

// 한 번에 한 단계만 펼치고, 지난 단계는 말풍선 한 줄로 접는다. 양식에서 읽은 항목대로 움직이고 공고 종류로 나누지 않는다
const STEPS = { docs: '서류', info: '내 정보', write: '글쓰기', finish: '마무리' };
function conversation(form, profile) {
  const bar = el('nav', { className: 'steps' }), talk = el('div'), next = el('button', { type: 'button' });
  bar.setAttribute('aria-label', '작성 단계');
  const parts = { docs: docsStep(form), info: infoStep(form, profile), write: writeStep(form), finish: finishStep(form) };
  const steps = () => Object.keys(STEPS).filter((s) => s !== 'write' || writingFields(form).length);
  const summary = {
    docs: () => (work.type ? `${work.type} 유형으로 신청할게요` : '필요한 서류를 봤어요'),
    info: () => {
      const must = mustFill(form);
      return must.length ? `꼭 적을 정보 ${must.length}개 중 ${must.filter(valueOf).length}개를 적었어요` : '정보를 봤어요';
    },
    write: () => (work.drafts.length ? '초안을 받았어요' : '글은 나중에 쓸게요'),
  };
  const after = () => steps()[steps().indexOf(work.step) + 1];
  // 지나온 단계에 붙일 것: 다 했으면 빈 글자, 남았으면 "1/21"처럼
  const count = (list, ok) => (list.every(ok) ? '' : `${list.filter(ok).length}/${list.length}`);
  const left = {
    docs: () => (work.picked ? '' : '고르기 전'),
    info: () => count(mustFill(form), valueOf),
    write: () => count(writingFields(form), isWritten),
    finish: () => '',
  };

  function refresh() {
    const now = steps().indexOf(work.step), to = after();
    bar.replaceChildren(...steps().map((s, i) => {
      const passed = i < now || (work.status === 'DONE' && i !== now), more = passed ? left[s]() : '';
      const button = el('button', { type: 'button', className: passed ? (more ? 'left' : 'done') : '' }, STEPS[s], more ? el('span', {}, more) : '');
      if (i === now) button.setAttribute('aria-current', 'step');
      button.addEventListener('click', () => go(s));
      return button;
    }));
    next.hidden = !to;
    next.disabled = !!work.busy;
    const skip = work.step === 'write' && !work.drafts.length;
    next.className = skip ? 'ghost' : '';
    next.textContent = skip ? '글은 나중에' : `다음: ${STEPS[to]}`;
    parts[work.step].refresh?.();
  }
  function draw() {
    const now = steps().indexOf(work.step);
    talk.replaceChildren(...steps().slice(0, now).map((s) => {
      const back = el('button', { type: 'button', className: 'back' }, '고치기');
      back.setAttribute('aria-label', `${STEPS[s]} 고치기`);
      back.addEventListener('click', () => go(s));
      return mine(summary[s](), back);
    }), parts[work.step].area);
    parts[work.step].draw();
    refresh();
  }
  function go(step) {
    if (!work.picked && step !== 'docs') {
      if (work.step !== 'docs') go('docs');
      return parts.docs.ask();
    }
    work.step = step;
    draw();
    const area = parts[step].area;
    area.tabIndex = -1;
    area.focus({ preventScroll: true });
    area.scrollIntoView({ block: 'start' });
  }
  next.addEventListener('click', async () => {
    const mine = work, to = after();
    if (!mine.picked) return go(to);
    next.disabled = true;
    if (needsSave(mine) && !(await saveBar.save())) return;
    if (work === mine) go(to);
  });
  // 저장된 곳까지 왔던 단계에서 이어 쓴다
  work.step = work.status === 'DONE' ? 'finish' : work.questions.length && steps().includes('write') ? 'write' : work.saved ? 'info' : 'docs';
  work.changed = refresh;
  draw();
  return { bar, talk, next };
}

const textsOf = (draft) => Object.fromEntries((draft?.sections ?? []).map((s) => [s.fieldId, s.text]));

async function showDetail(id) {
  const box = el('div');
  root.replaceChildren(el('a', { className: 'sub', href: '#' }, '← 내 문서'), error, box);
  try {
    const t = await api('GET', '/api/threads/' + encodeURIComponent(id));
    if (location.hash !== '#' + id) return; // 기다리는 동안 다른 화면으로 넘어감
    // 저장한 적이 있으면 유형을 고르고 넘어간 것이다
    work = { id, updatedAt: t.updatedAt, type: t.answers?.applicantType ?? '', picked: !!t.answers || !t.form?.applicantTypes?.length, common: { ...t.profile, ...t.answers?.common }, values: { ...t.answers?.values }, saved: !!t.answers,
      questions: t.answers?.questions ?? [], replies: (t.answers?.questions ?? []).map((q) => q.answer), asked: !!t.answers?.asked, drafts: t.drafts ?? [], texts: textsOf(t.drafts?.[0]), status: t.status, busy: '', dirty: false };
    // 양식에 없는 프로필 값은 보내지 않는다
    for (const name of Object.keys(work.common)) if (!t.form?.fields.some((f) => f.common === name)) delete work.common[name];
    const head = el('header', {}, el('h1', {}, t.title, ' ', el('span', { id: 'status' }, tag(t.status))));
    box.append(head);
    if (!t.form) return box.append(say('신청서 양식과 공고문을 함께 올려 주세요. 낼 서류와 채울 칸을 정리해 드릴게요.', uploadCard(id, false)));
    const { bar, talk, next } = conversation(t.form, t.profile);
    head.append(bar);
    box.append(mine(`파일 ${t.form.files.length}개를 올렸어요`, el('details', {}, el('summary', {}, '보기 · 다시 올리기'),
      el('ul', {}, ...t.form.files.map((f) => el('li', {}, f))), uploadCard(id, true))), talk,
      el('p', { className: 'sub notice' }, 'AI가 정리한 내용이라 틀릴 수 있어요. 내기 전에 공고문을 꼭 확인해 주세요.'), saveBar);
    saveBar.next.replaceChildren(next);
    saveBar.fault.textContent = '';
    saveBar.refresh();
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
