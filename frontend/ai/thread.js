// 문서 작성 스레드 화면. 나중에 채팅 옆 패널로 옮기기 쉽게 #thread 안에만 그린다
// shortcut: 내 컴퓨터의 Spring 주소, 배포하면 바꿈
const SPRING = 'http://localhost:8080';
// 시험할 때만 쓰는 버튼. 주소에 ?test=1을 붙여야 보인다(thread.html?test=1). 내 컴퓨터 DB의 가상 공고(docs/local_seed.sql)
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

// 파일 받기. 주소로 바로 이동하지 않아서, 실패해도 쓰던 화면이 남고 까닭을 보여 줄 수 있다
async function download(path, name) {
  const res = await fetch(SPRING + path, { credentials: 'include' });
  if (!res.ok) throw await res.json();
  const link = el('a', { href: URL.createObjectURL(await res.blob()), download: name });
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 60000);
}

// SSE로 진행 단계(step)와 글자 조각(draft.delta)을 받는다. 끝(done)의 결과를 돌려준다
async function streamApi(path, body, on = {}) {
  const headers = { Accept: 'text/event-stream, application/json;q=0.9' }, upload = body instanceof FormData;
  if (body && !upload) headers['Content-Type'] = 'application/json';
  headers['X-XSRF-TOKEN'] = document.cookie.match(/(?:^|; )XSRF-TOKEN=([^;]*)/)?.[1] ?? '';
  const res = await fetch(SPRING + path, { method: 'POST', headers, credentials: 'include', body: upload ? body : body && JSON.stringify(body) });
  if (!res.ok) throw await res.json();
  if (!res.headers.get('content-type')?.includes('text/event-stream')) return res.json();
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  for (let rest = ''; ;) {
    const { done, value } = await reader.read();
    if (done) throw {}; // done 이벤트 전에 연결이 끊김
    const blocks = (rest + value).replace(/\r\n/g, '\n').split('\n\n');
    rest = blocks.pop();
    for (const block of blocks) {
      let name = '', lines = [];
      for (const line of block.split('\n')) {
        if (line.startsWith('event:')) name = line.slice(6).trim();
        else if (line.startsWith('data:')) lines.push(line.slice(5).trimStart());
      }
      if (!name || !lines.length) continue;
      const data = JSON.parse(lines.join('\n'));
      if (name === 'done') return data;
      if (name === 'error') throw data;
      on[name]?.(data);
    }
  }
}

// 아이콘. 뜻은 옆의 글자나 aria-label로 알린다
function icon(name) {
  const i = el('i', { className: 'bi bi-' + name });
  i.setAttribute('aria-hidden', 'true');
  return i;
}

const fileChip = (name) => el('li', {}, icon('file-earmark-text'), name);
// 카드의 제목 줄. more는 오른쪽에 붙는 태그
const cardHead = (name, text, more = '') => el('div', { className: 'cardhead' }, icon(name), text, more);

const error = el('p', { className: 'error' });
error.setAttribute('role', 'alert');
function explain(err, where = error) {
  where.textContent = err.code ? err.message : '서버에 연결하지 못했어요. 잠시 후 다시 시도해 주세요.';
  if (err.code === 'LOGIN_REQUIRED') where.append(' ', el('a', { href: SPRING + '/login.html', target: '_blank', rel: 'noopener' }, '새 탭에서 로그인하기'), ' 로그인한 뒤 여기로 돌아와 다시 시도해 주세요.');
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
  const button = el('button', { type: 'button' }, '작성하기');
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
  return el('div', { className: 'card open' }, icon(threadType === 'POLICY' ? 'person-badge' : 'house-door'), el('b', {}, name), button);
}

// 내 문서 목록
function docList(failed) {
  const rows = el('div', { className: 'rows' }), more = el('button', { type: 'button', className: 'ghost', hidden: true }, '더 보기');
  let cursor = '0';
  async function load() {
    more.disabled = true;
    try {
      const page = await api('GET', '/api/threads?cursor=' + cursor);
      rows.append(...page.items.map((t) => {
        return el('a', { className: 'card doc', href: '#' + t.threadId }, icon('file-earmark-text'),
          el('span', {}, el('b', {}, t.title), tag(t.status), el('span', { className: 'sub' }, time(t.updatedAt))));
      }));
      if (!rows.children.length) rows.append(el('p', { className: 'sub' }, '아직 만든 문서가 없어요.'));
      cursor = page.nextCursor;
      more.hidden = !cursor;
    } catch (err) {
      failed(err);
    }
    more.disabled = false;
  }
  more.addEventListener('click', load);
  load();
  return el('div', {}, rows, more);
}

function showList() {
  root.replaceChildren(
    el('div', { className: 'hero' }, el('img', { src: 'assets/ai.gif', alt: '' }), el('h1', {}, '어떤 ', el('em', {}, '신청서'), '를 준비할까요?'),
      el('p', {}, '낼 서류를 정리하고, 채울 내용을 함께 써 드릴게요.')),
    error, el('section', { className: 'mydocs' }, el('h2', {}, '내 문서'), docList(explain)));
  if (new URLSearchParams(location.search).get('test') === '1') {
    root.append(el('h2', {}, '시험용 공고'), el('div', { className: 'opens' }, ...TEST_ITEMS.map(openCard)));
  }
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

// 진행 바와 단계 체크리스트, 회전 아이콘를 함께 보여 주는 로딩 카드
function makeProgress(stages, initialMessage, { persistNote = false } = {}) {
  const msg = el('span', { className: 'prog-msg' }, initialMessage);
  msg.setAttribute('role', 'status');
  const fill = el('div', { className: 'pfill' });
  const list = el('ul', { className: 'psteps' });
  const box = el('div', { className: 'prog' },
    el('div', { className: 'prog-top' }, el('span', { className: 'spin' }), msg),
    el('div', { className: 'pbar' }, fill),
    ...(stages.length > 1 ? [list] : []),
    ...(persistNote ? [el('p', { className: 'sub' }, '이 화면을 닫아도 결과는 저장돼요.')] : []));
  let pct = 10, active = stages[0]?.[0] ?? '';
  const items = stages.map(([key, label]) => {
    const ic = icon('circle');
    const li = el('li', {}, ic, label);
    return { key, li, ic };
  });
  list.append(...items.map((x) => x.li));
  function paint() {
    fill.style.width = Math.max(8, Math.min(96, pct)) + '%';
    const idx = items.findIndex((x) => x.key === active);
    items.forEach((x, i) => {
      const state = idx < 0 ? '' : i < idx ? 'done' : i === idx ? 'now' : '';
      x.li.className = state;
      x.ic.className = 'bi bi-' + (state === 'done' ? 'check-circle-fill' : state === 'now' ? 'record-circle' : 'circle');
    });
  }
  const timer = setInterval(() => {
    if (pct < 92) { pct += 0.7; fill.style.width = Math.min(92, pct) + '%'; } // AI가 생각하는 동안에도 멈춘 느낌을 줄인다
  }, 1000);
  paint();
  return {
    box,
    update(stage, message, current, total) {
      if (message) msg.textContent = message;
      if (stage) active = stage;
      const idx = items.findIndex((x) => x.key === active);
      if (stage === 'extract' && current && total) pct = Math.max(pct, 8 + Math.round((current / total) * 24));
      else if (idx >= 0) pct = Math.max(pct, Math.round(((idx + 0.45) / items.length) * 90));
      paint();
    },
    bump(max = 72) {
      if (pct < max) { pct = Math.min(max, pct + 1.2); fill.style.width = pct + '%'; }
    },
    stop() { clearInterval(timer); },
  };
}

// 어절 순서를 맞춰 수정본에서 달라진 구간만 찾는다. 긴 글은 전체 문장 비교만 제공한다.
function changedRanges(before, after) {
  const split = (text) => text.match(/\S+|\s+/gu) ?? [];
  const a = split(before), b = split(after), n = a.length, m = b.length;
  if (!n || !m || n * m > 160000 || n + m > 10000) return [];
  const dp = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i--)
    for (let j = m - 1; j >= 0; j--)
      dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
  const ranges = [];
  for (let i = 0, j = 0, pos = 0; j < m;) {
    const token = b[j];
    if (i < n && a[i] === token) i++;
    else if (i < n && dp[i + 1][j] > dp[i][j + 1]) { i++; continue; }
    else if (token.trim()) {
      const last = ranges.at(-1);
      if (last && !after.slice(last[1], pos).trim()) last[1] = pos + token.length;
      else ranges.push([pos, pos + token.length]);
    }
    pos += token.length;
    j++;
  }
  return ranges;
}

// 글 상자 뒤에는 배경과 밑줄만 그린다. [확인 필요] 표시는 변경 강조보다 우선한다.
function renderChanges(text, ranges, overlay = false) {
  const nodes = [];
  const plain = (value) => nodes.push(...value.split(/(\[확인 필요[^\]]*\])/).map((p, i) => i % 2 ? el('mark', {}, p) : p));
  let cursor = 0;
  for (const [start, end] of ranges) {
    plain(text.slice(cursor, start));
    nodes.push(el(overlay ? 'span' : 'ins', { className: 'added' }, text.slice(start, end)));
    cursor = end;
  }
  plain(text.slice(cursor));
  return nodes;
}

// talk를 주면 기다리는 동안 카드를 감추고 거기에 주고받는 말로 보여 준다
function uploadCard(id, uploaded, talk) {
  const input = el('input', { type: 'file', multiple: true, accept: '.hwp,.hwpx,.pdf' });
  input.setAttribute('aria-label', '양식과 공고문 파일');
  const button = el('button', { type: 'submit' }, uploaded ? '다시 올리기' : '올리고 정리하기');
  const waiting = el('div'), localError = el('p', { className: 'error' });
  localError.setAttribute('role', 'alert');
  const names = el('ul', { className: 'files' }), drop = el('label', { className: 'drop' }, icon('cloud-arrow-up'), el('b', {}, '파일을 끌어다 놓거나 눌러서 고르세요'),
    el('span', { className: 'sub' }, `HWP, HWPX, PDF · 하나에 ${MAX_MB}MB까지 · 최대 ${MAX_FILES}개`), input);
  const picked = () => names.replaceChildren(...[...input.files].map((f) => fileChip(f.name)));
  input.addEventListener('change', picked);
  for (const type of ['dragover', 'dragleave', 'drop']) drop.addEventListener(type, (e) => {
    e.preventDefault();
    drop.classList.toggle('over', type === 'dragover');
    if (type !== 'drop' || input.disabled) return;
    input.files = e.dataTransfer.files;
    picked();
  });
  const form = el('form', { className: 'card' }, drop, names,
    el('p', { className: 'warn' }, '아무것도 적지 않은 빈 양식만 올려 주세요. 적힌 이름이나 주소가 AI에 전달될 수 있어요.'),
    el('p', { className: 'sub' }, '같은 공고문이 한글과 PDF로 있으면 한글 파일만 올려 주세요.'), localError, button, waiting);
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (work?.busy || work?.sending) return;
    const files = [...input.files], errWhere = uploaded ? localError : error;
    errWhere.textContent = fileProblem(files);
    if (errWhere.textContent) return;
    if (uploaded && !confirm('다시 올리면 지금 정리한 내용과 적어 둔 답, 초안이 모두 지워져요. 계속할까요?')) return;
    const data = new FormData();
    files.forEach((f) => data.append('files', f));
    input.disabled = button.disabled = true;
    const currentWork = work;
    const prog = makeProgress([['extract', '파일 읽기'], ['analyze', '서류·칸 정리'], ['verify', '원문 확인'], ['save', '저장']], '파일을 올리고 있어요', {
      persistNote: true,
    });
    const dialog = form.closest('dialog');
    const moveProgress = () => {
      if (work === currentWork && work.busy && prog.box.isConnected) saveBar.prepend(prog.box);
    };
    if (uploaded && work === currentWork) {
      currentWork.reloading = true;
      currentWork.busy = '양식을 다시 읽고 있어요';
      saveBar.fault.textContent = '';
      saveBar.refresh();
      dialog.addEventListener('close', moveProgress);
    }
    const turns = [];
    if (talk) {
      turns.push(mine(`파일 ${files.length}개를 올렸어요`, el('ul', { className: 'files' }, ...files.map((f) => fileChip(f.name)))),
        say('파일을 읽고 정리하고 있어요.', prog.box));
      form.hidden = true;
      talk.append(...turns);
      turns[1].scrollIntoView({ block: 'end' });
    } else waiting.replaceChildren(prog.box);
    try {
      await streamApi(`/api/threads/${encodeURIComponent(id)}/form`, data, {
        step: ({ stage, message, current, total }) => {
          prog.update(stage, message, current, total);
          if (uploaded && work === currentWork && message) {
            currentWork.busy = message;
            saveBar.refresh();
          }
        },
      });
      checks.delete(id);
      dialog?.close();
      if (work?.id === id) work = null; // 예전 양식에 적던 값은 버린다. 그사이 다른 문서로 갔으면 그 문서는 건드리지 않는다
      if (location.hash === '#' + id) await showDetail(id);
    } catch (err) {
      if (uploaded && work === currentWork) {
        currentWork.reloading = false;
        currentWork.busy = '';
        saveBar.refresh();
      }
      if (location.hash === '#' + id) explain(err, uploaded && !dialog.open ? saveBar.fault : errWhere);
    } finally {
      dialog?.removeEventListener('close', moveProgress);
      prog.stop();
      prog.box.remove();
    }
    turns.forEach((t) => t.remove());
    form.hidden = input.disabled = button.disabled = false;
    waiting.replaceChildren();
  });
  return form;
}

function period(from, to) {
  if (from && to) return `${from} ~ ${to}`;
  if (from) return `${from}부터 (끝나는 날은 공고문에서 확인해 주세요)`;
  return to ? `${to}까지` : '파일에서 찾지 못했어요';
}

// 보조 작업은 대화 위치를 보존하는 대화상자에서 처리한다.
function sheet(title, more, ...children) {
  const launch = el('button', { type: 'button', className: 'linkAction' }, title);
  const close = el('button', { type: 'button', className: 'plain' }, '닫기');
  const box = el('dialog', { className: 'sheet' },
    el('div', { className: 'sheetHead' }, el('b', {}, title), close),
    more ? el('p', { className: 'sub' }, more) : '', ...children);
  box.setAttribute('aria-label', title);
  launch.setAttribute('aria-haspopup', 'dialog');
  launch.addEventListener('click', () => {
    if (work?.busy || work?.sending) return;
    box.showModal();
    box.scrollTop = 0;
  });
  close.addEventListener('click', () => box.close());
  return el('div', { className: 'sheetWrap' }, launch, box);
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
// 체크 상태는 현재 페이지에서만 문서별로 유지한다. 신청 유형으로 탭이 바뀌어도 같은 항목을 찾는다.
const checks = new Map();
function documentRow(same) {
  const id = work.id;
  if (!checks.has(id)) checks.set(id, new Set());
  const checked = checks.get(id);
  const key = JSON.stringify([same[0].need, squeeze(same[0].name), same.map((d) => [d.condition, d.formFile, d.types]).sort()]);
  const box = el('input', { type: 'checkbox', checked: checked.has(key) });
  const info = el('span', {}, el('span', { className: 'docname' }, same[0].name));
  for (const condition of new Set(same.map((d) => d.condition).filter(Boolean))) info.append(el('small', {}, condition));
  for (const file of new Set(same.map((d) => d.formFile).filter(Boolean))) info.append(el('small', {}, '서식 · ' + file));
  if (same.some((d) => !d.verified)) info.append(el('small', { className: 'warn' }, '원문에서 근거를 찾지 못했어요. 공고문을 확인해 주세요.'));
  box.addEventListener('change', () => {
    if (box.checked) checked.add(key);
    else checked.delete(key);
  });
  return el('li', {}, el('label', {}, box, info));
}

function documentList(title, list) {
  const rows = groupBy(list, (d) => squeeze(d.name));
  return rows.length ? [el('p', { className: 'group' }, title), el('ul', { className: 'docs' }, ...rows.map(documentRow))] : [];
}

function documentCards(documents) {
  const type = work.type, by = (need) => documents.filter((d) => d.need === need), some = by('해당자');
  const lists = [
    ['필수', [...documentList('꼭 내는 서류', by('필수')), ...(type ? documentList(type + ' 유형이 내는 서류', some.filter((d) => d.types?.includes(type))) : [])]],
    ['해당자', [...documentList('상황에 따라 내는 서류', some.filter((d) => !type || !d.types?.length)),
      ...documentList('다른 유형의 서류', some.filter((d) => type && d.types?.length && !d.types?.includes(type)))]],
    ['선택', documentList('원하면 내는 서류', by('선택'))],
  ];
  const tabs = el('div', { className: 'tabs' }), body = el('div'), count = el('b'), track = el('progress');
  const card = el('div', { className: 'card' }, tabs, el('div', { className: 'docMeter' }, count, track), body,
    el('p', { className: 'sub checkHint' }, '체크는 새로고침하면 사라져요.'));
  tabs.setAttribute('role', 'group');
  tabs.setAttribute('aria-label', '서류 구분');
  count.setAttribute('role', 'status');
  function update() {
    const boxes = [...body.querySelectorAll('input')];
    track.max = boxes.length;
    track.value = boxes.filter((box) => box.checked).length;
    count.textContent = track.getAttribute('aria-label') + ' ' + track.value + ' / ' + track.max;
  }
  for (const [name, list] of lists) {
    if (!list.length) continue;
    const total = list.reduce((sum, node) => sum + (node.tagName === 'UL' ? node.children.length : 0), 0);
    const button = el('button', { type: 'button' }, name + ' ' + total);
    button.addEventListener('click', () => {
      for (const b of tabs.children) b.setAttribute('aria-pressed', b === button);
      track.setAttribute('aria-label', name + ' 서류 준비');
      body.replaceChildren(...(list.length === 2 && name !== '해당자' ? [list[1]] : list));
      update();
    });
    tabs.append(button);
  }
  body.addEventListener('change', update);
  tabs.firstElementChild?.click();
  return [card];
}

// 지금 화면에서 적고 있는 것: { id, updatedAt, type, picked, common, values, questions, replies, drafts, texts, status, step, busy, dirty, prefilled, changed, at, skipped, said, typed, sending, chat, asking }
// type은 고른 유형이고 "잘 모르겠어요"면 빈 글자, picked는 둘 중 하나라도 직접 골랐는지. replies는 questions와 같은 순서의 답. drafts는 최근 것부터, texts는 drafts[0]을 고치고 있는 글(칸 번호 → 글). step은 보고 있는 단계,
// at은 고치려고 다시 연 질문(없으면 null), skipped는 이번에 건너뛴 질문, said는 이번에 답한 내 정보, typed는 입력창에 쓰고 아직 보내지 않은 글, sending은 보낸 답을 저장하는 중인지,
// prefilled는 미리 채웠지만 아직 서버에 저장하지 않은 공통 값이 있는지,
// chat은 초안을 고치며 주고받은 말({ agreed, turns }), asking은 보내고 답을 기다리는 말,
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

// 미리 채운 값이 아직 서버에 없으면 다음·질문·승인 전에 함께 저장한다. 서버는 저장된 값만 가리고, 받는 파일에도 저장된 값만 넣는다
const needsSave = (mine) => mine.dirty || mine.prefilled;

// 답하거나 수정 요청을 보낼 때만 입력창을 보여 준다.
// set에 주는 것: { key 무엇에 답하는지, label, hint, value 처음 글, send, secret AI에 보내지 않는 값인지, max 글자 수 } 또는 잠글 때 { hint }
const composer = (() => {
  const PREFIX = /^('[^']*' 칸:\s*)+/;
  const input = el('textarea', { rows: 1, maxLength: 2000 }), button = el('button', { type: 'submit' });
  const form = el('form', { className: 'composer' }, el('div', { className: 'type' }, input, button));
  button.setAttribute('aria-label', '보내기');
  let mode = {};
  // 앞에 붙인 칸 이름을 뺀 실제 내용. 칸 이름만 있을 때는 보내기를 막고 나가기 경고도 띄우지 않는다
  const said = () => input.value.replace(PREFIX, '').trim();
  const ready = () => { button.disabled = !mode.send || !said(); };
  form.set = (next) => {
    // 저장 실패 후 같은 질문이 다시 열려도 보내기 전의 답을 복원한다.
    if (next.key !== mode.key || !mode.send || !next.send) input.value = next.send ? work.typed[next.key] ?? next.value : '';
    mode = next;
    form.hidden = !next.send;
    input.setAttribute('aria-description', next.secret ? 'AI에 보내지 않는 답이에요.' : 'AI에 보내는 답이에요. 이름, 주소, 연락처는 빼 주세요.');
    input.maxLength = next.max ?? (next.secret ? 500 : 2000);
    input.inputMode = next.inputMode ?? 'text';
    input.disabled = !next.send;
    input.placeholder = next.hint;
    input.setAttribute('aria-label', next.label ?? next.hint);
    ready();
  };
  form.isOpen = () => !input.disabled;
  form.focusInput = () => input.focus({ preventScroll: true });
  form.prefill = (prefix) => {
    if (input.disabled) return;
    const body = said();
    input.value = prefix + body;
    if (body) work.typed[mode.key] = input.value;
    else delete work.typed[mode.key];
    saveBar.showStatus();
    ready();
    input.focus({ preventScroll: true });
    input.setSelectionRange(input.value.length, input.value.length);
  };
  input.addEventListener('input', () => {
    if (said() && input.value !== mode.value) work.typed[mode.key] = input.value;
    else delete work.typed[mode.key];
    saveBar.showStatus();
    ready();
  });
  input.addEventListener('keydown', (e) => {
    // 한글 조합 중이거나 휴대폰(터치 기기)이면 Enter를 줄바꿈으로 둔다
    if (e.key !== 'Enter' || e.shiftKey || e.isComposing || matchMedia('(pointer: coarse)').matches) return;
    e.preventDefault();
    form.requestSubmit();
  });
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    if (mode.send && said()) mode.send(input.value.trim());
  });
  return form;
})();
// 저장하지 않았거나 쓰고 보내지 않은 것이 있는지
const unsaved = () => !!work && (work.dirty || work.sending || Object.keys(work.typed).length > 0);

// 저장 상태와 버튼은 상단에, 입력창과 오류는 하단에 둔다.
const saveBar = (() => {
  const button = el('button', { type: 'button', hidden: true });
  const note = el('span'), fault = el('p', { className: 'error' });
  const bar = el('div', { className: 'save' }, fault, composer);
  fault.setAttribute('role', 'alert');
  note.setAttribute('role', 'status');
  note.setAttribute('aria-atomic', 'true');
  bar.header = el('div', { className: 'saveState' }, note, button);
  bar.fault = fault;
  const labels = {
    saving: '저장 중', busy: '', save: '임시저장', retry: '다시 저장', failed: '전송 실패',
    pending: '보내기 전', done: '승인 완료', saved: '저장됨', form: '양식 저장됨',
  };
  // 서버에 저장된 답과 아직 보내지 않은 입력은 서로 다르다.
  function status() {
    if (work.saving || work.sending) return 'saving';
    if (work.busy) return 'busy';
    if (work.dirty || (work.saved && work.prefilled)) return work.saveFailed ? 'retry' : 'save';
    if (work.sendFailed) return 'failed';
    if (Object.keys(work.typed).length) return 'pending';
    if (work.status === 'DONE') return 'done';
    return work.saved ? 'saved' : 'form';
  }
  // 타이핑할 때는 단계와 본문을 다시 그리지 않고 상태가 바뀔 때만 알린다.
  bar.showStatus = () => {
    if (!work) return;
    const state = status();
    if (bar.header.dataset.state === state) return;
    bar.header.dataset.state = state;
    const action = state === 'save' || state === 'retry';
    button.hidden = !action;
    button.disabled = !action;
    button.className = state === 'save' ? 'ghost' : ''; // 다음 단계 버튼보다 튀지 않게. 저장에 실패했을 때만 진하게
    note.textContent = action ? (work.saveFailed ? '저장 실패' : '') : labels[state];
    if (action) button.textContent = labels[state];
  };
  bar.refresh = () => {
    bar.showStatus();
    work?.changed?.();
  };
  // 저장했으면 true. 다음으로 갈 때, 질문과 초안을 만들기 전에도 부른다
  // 한 번에 하나씩 저장한다. 겹쳐 보내면 뒤의 것이 "다른 곳에서 바뀌었어요"로 막힌다
  let last = Promise.resolve();
  bar.save = () => {
    const mine = work;
    return (last = last.then(() => work === mine && write(mine)));
  };
  async function write(mine) {
    const now = () => JSON.stringify([mine.type, mine.common, mine.values, mine.replies, mine.texts]), sent = now(), texts = { ...mine.texts };
    mine.saving = true;
    bar.showStatus();
    error.textContent = fault.textContent = '';
    try {
      const saved = await api('PUT', `/api/threads/${encodeURIComponent(mine.id)}/answers`,
        { updatedAt: mine.updatedAt, applicantType: mine.type || null, common: mine.common, values: mine.values, replies: mine.replies, sections: mine.drafts.length ? texts : null });
      mine.updatedAt = saved.updatedAt;
      mine.saved = true;
      mine.prefilled = false;
      mine.status = 'OPEN'; // 저장 완료였어도 고치면 작성 중
      for (const s of mine.drafts[0]?.sections ?? []) if (texts[s.fieldId] !== s.text) Object.assign(s, { text: texts[s.fieldId], edited: true });
      mine.dirty = sent !== now(); // 저장하는 동안 더 적었으면 다시 저장할 것이 있다
      mine.saveFailed = false;
      mine.sendFailed = false;
      return true;
    } catch (err) {
      if (work !== mine) return false;
      explain(err, fault);
      if (!mine.sending) mine.saveFailed = true;
      return false;
    } finally {
      mine.saving = false;
      if (work === mine) bar.refresh();
    }
  }
  button.addEventListener('click', bar.save);
  return bar;
})();

// 답 하나를 넣고 바로 저장한다. 저장하지 못하면 되돌리고 false. 쓴 글은 입력창에 남는다
async function keep(store, key, text, draw) {
  const mine = work, before = store[key] ?? '';
  if (text === before) {
    if (mine.sendFailed) saveBar.fault.textContent = '';
    mine.sendFailed = false;
    return true;
  }
  // 전송 중에는 sending으로 이탈을 막고, 다른 항목의 미저장 여부는 따로 유지한다.
  mine.sending = true;
  store[key] = text;
  draw();
  saveBar.refresh();
  const ok = await saveBar.save();
  mine.sending = false;
  if (!ok) {
    store[key] = before;
    mine.sendFailed = true;
  }
  if (work !== mine) return false;
  if (!ok) {
    draw();
    saveBar.fault.append(' 답을 다시 보내 주세요.');
    saveBar.refresh();
    composer.focusInput();
  }
  return ok;
}

// 말풍선 아래에 누르는 버튼. AI나 저장을 기다리는 동안에는 막는다
function chipButton(text, click, className = 'chip') {
  const b = el('button', { type: 'button', className, disabled: !!work.busy || work.sending }, text);
  b.addEventListener('click', click);
  return b;
}

// 양식의 칸을 어떻게 채우는지 한눈에. 이름이 같은 칸은 하나로 세고, 많으면 앞의 몇 개만 적는다
function fieldCard(form, profile) {
  const kinds = [['자동 채움', 'pf', '프로필이나 이전 문서에서 미리 채웠어요'], ['직접 입력', 'ask', '내 정보에서 채울 수 있어요'], ['답하면 AI가 작성', 'ai', '짧게 답하면 글로 써요'], ['본인이 직접', '', '원본에 직접 써요']];
  const kindOf = (f) => (f.fillBy === 'SELF' ? 3 : f.fillBy === 'AI' ? 2 : f.common && profile?.[f.common] ? 0 : 1);
  const names = kinds.map((_, k) => [...new Set(myFields(form).filter((f) => kindOf(f) === k).map((f) => f.common ?? f.label))]);
  const rows = kinds.flatMap(([name, className, hint], k) => (names[k].length ? [el('li', {},
    el('span', {}, names[k].slice(0, 4).join(' · ') + (names[k].length > 4 ? ` 외 ${names[k].length - 4}개` : '')), el('span', { className: 'src ' + className, title: hint }, name))] : []));
  return rows.length ? say('양식의 칸은 이렇게 채워요. 비어 있는 것만 확인해 주세요.', el('div', { className: 'card parsed' }, cardHead('list-check', '양식 항목', el('span', { className: 'tag' }, `${names.flat().length}개`)), el('ul', {}, ...rows))) : '';
}

// 1단계 서류: 유형을 고르면 그 유형의 서류만 보여 준다
function docsStep(form, profile) {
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
        el('dl', { className: 'card origin' }, el('dt', {}, '접수'), el('dd', {}, period(n.applyStart, n.applyEnd)),
          ...(n.docsStart || n.docsEnd ? [el('dt', {}, '서류 제출'), el('dd', {}, period(n.docsStart, n.docsEnd))] : []),
          el('dt', {}, '방법'), el('dd', {}, n.applyMethods.join(', ') || '파일에서 찾지 못했어요')),
        ...(types.length ? [el('div', { className: 'chips' }, ...chips), warn] : [])),
      form.documents.length ? say('준비한 서류를 체크해 주세요. 신청 자격은 공고문에서 확인해 주세요.', ...documentCards(form.documents))
        : say('필요 서류를 찾지 못했어요. 공고문을 함께 올려 주세요.'), fieldCard(form, profile));
  }
  // 고르지 않고 넘어가려고 할 때
  function ask() {
    warn.textContent = '신청 유형을 먼저 골라 주세요. 모르면 "잘 모르겠어요"를 눌러 주세요.';
    const chip = area.querySelector('.chip');
    chip.focus({ preventScroll: true });
    chip.scrollIntoView({ block: 'center' });
  }
  const input = () => ({ hint: form.applicantTypes?.length && !work.picked ? '위에서 신청 유형을 골라 주세요' : '서류를 확인하고 다음을 눌러 주세요' });
  return { area, draw, ask, input };
}

// 2단계 내 정보: 공통 개인정보(비어 있는 것만)는 대화로 짧게 묻고, 양식 고유 칸은 한눈에 보고 골라 적는다. AI에는 보내지 않는다.
const COMMON = ['성명', '생년월일', '성별', '전화번호', '이메일', '주소'];
const EXAMPLES = { 생년월일: '예: 1999-01-31', 전화번호: '예: 010-0000-0000', 이메일: '예: name@example.com', 주소: '예: 서울시 마포구 ...' };
const INPUT_MODES = { 전화번호: 'tel', 이메일: 'email' };
// 받침에 맞는 조사. 한글이 아니면 둘 다 적는다
const eul = (word) => word + (/[가-힣]$/.test(word) ? ((word.charCodeAt(word.length - 1) - 0xac00) % 28 ? '을' : '를') : '을(를)');
function infoStep(form, profile) {
  const area = el('div', { className: 'step' }), counts = [];
  let commonItems = [], target = null, current = null, bulkSkipped = [], onlyBlank = false;
  const valueAt = (it) => it.store[it.key]?.trim() ?? '';
  const done = (it) => !!valueAt(it) || work.skipped.has(it.id);

  // 여러 서식에 같은 이름으로 되풀이되는 양식 고유 칸(예: 동아리명, 업체명)은 한 번만 적어 같이 채운다
  // 항목이나 적어 둔 값이 조금이라도 다르면 묶지 않는다. "금액"처럼 이름만 같은 다른 칸에 엉뚱한 값이 들어가지 않게 한다
  function mergeSame(fields) {
    const out = [];
    for (const f of fields) {
      const sec = squeeze(f.section), lbl = squeeze(f.label), val = work.values[f.fieldId]?.trim() ?? '';
      const match = out.find((g) => g.labelKey === lbl && !g.forms.has(f.form) && g.secKey === sec && g.val === val);
      if (match) {
        match.fields.push(f);
        match.forms.add(f.form);
      } else {
        out.push({ labelKey: lbl, secKey: sec, val, fields: [f], forms: new Set([f.form]) });
      }
    }
    return out;
  }

  // 공통 개인정보(모든 서식에서 함께 쓰는 값)
  function commonList() {
    const fields = myFields(form).filter((f) => f.fillBy === 'USER');
    return COMMON.filter((n) => fields.some((f) => f.common === n))
      .map((n) => ({ id: 'i:' + n, key: n, store: work.common, label: n, where: '모든 서식에 들어가요' }));
  }

  // 빈 글자는 건너뛰기나 지우기다
  async function answer(it, text) {
    const mine = work, tapped = !composer.contains(document.activeElement);
    if (mine.busy || mine.sending || !(await keep(it.store, it.key, text, draw))) return;
    delete mine.typed[it.id];
    mine.at = null;
    if (text) mine.skipped.delete(it.id);
    else mine.skipped.add(it.id);
    if (!mine.said.includes(it.id)) mine.said.push(it.id);
    move();
    if (target && !(tapped && target.key === '성별')) composer.focusInput();
    else current?.querySelector('button')?.focus({ preventScroll: true });
  }
  function move() {
    draw();
    saveBar.refresh();
    reveal();
  }
  function fixButton(it) {
    const back = el('button', { type: 'button', className: 'back', disabled: !!work.busy || work.sending }, valueAt(it) ? '고치기' : '적기');
    back.setAttribute('aria-label', it.label + (valueAt(it) ? ' 고치기' : ' 적기'));
    back.addEventListener('click', () => {
      work.at = it.id;
      move();
      composer.focusInput();
    });
    return back;
  }

  // 양식 고유 필수 칸을 한눈에 보고 골라 적는 카드
  function formFieldsCard(fields) {
    const groups = mergeSame(fields), count = el('span', { className: 'tag' }), remain = el('p', { className: 'sub remainBar' });
    const filter = groups.length >= 4 ? el('button', { type: 'button', className: 'ghost filterBtn' }, onlyBlank ? '전체 보기' : '빈 칸만 보기') : null;
    const rows = [];
    const groupValue = (g) => g.fields.map((f) => work.values[f.fieldId]?.trim() ?? '').find(Boolean) ?? '';
    const render = () => {
      const filled = groups.filter((g) => !!groupValue(g)).length, empty = groups.filter((g) => !groupValue(g));
      count.className = empty.length ? 'tag check' : 'tag done';
      count.textContent = empty.length ? `${filled}/${groups.length}` : '입력 완료';
      remain.textContent = empty.length
        ? `남은 빈 칸 ${empty.length}개: ${empty.slice(0, 4).map((g) => g.fields[0].label).join(' · ')}${empty.length > 4 ? ` 외 ${empty.length - 4}개` : ''}`
        : '이 양식의 필수 칸을 모두 채웠어요.';
      if (filter) {
        filter.textContent = onlyBlank ? `전체 보기 (${groups.length})` : `빈 칸만 보기 (${empty.length})`;
        filter.setAttribute('aria-pressed', onlyBlank);
        filter.hidden = !empty.length && !onlyBlank;
      }
    };
    // 누를 때만 거른다. 적는 동안 거르면 첫 글자를 치자마자 쓰던 칸이 사라진다
    const hideFilled = () => rows.forEach(({ node, g }) => { node.hidden = onlyBlank && !!groupValue(g); });
    if (filter) {
      filter.addEventListener('click', () => {
        onlyBlank = !onlyBlank;
        render();
        hideFilled();
      });
    }
    const multiForm = new Set(fields.map((f) => f.form)).size > 1;
    const body = groups.map((g) => {
      const first = g.fields[0];
      const hintParts = [];
      if (g.forms.size > 1) hintParts.push(`서식 ${g.forms.size}곳에 함께 들어가요`);
      else if (multiForm) hintParts.push(first.form);
      if (first.section && squeeze(first.section) !== squeeze(first.label)) hintParts.push(first.section);
      const input = el('input', { type: 'text', maxLength: 500, autocomplete: 'off', value: groupValue(g), disabled: !!work.busy });
      if (/전화|연락|휴대/.test(first.label)) input.inputMode = 'tel';
      else if (/이메일|메일|e-?mail/i.test(first.label)) input.inputMode = 'email';
      input.addEventListener('input', () => {
        g.fields.forEach((f) => { work.values[f.fieldId] = input.value; });
        edited();
      });
      const node = el('label', { className: 'value' },
        el('span', {}, first.label, hintParts.length ? el('span', { className: 'sub' }, ` (${hintParts.join(' · ')})`) : ''), input);
      rows.push({ node, g });
      return node;
    });
    counts.push(render);
    render();
    hideFilled();
    const head = cardHead('card-checklist', '이 양식에서 적을 칸', count);
    return el('div', { className: 'card formCard' }, head,
      el('div', { className: 'remainRow' }, remain, filter ?? ''), ...body);
  }

  function draw() {
    commonItems = commonList();
    const formRequired = mustFill(form).filter((f) => !f.common);
    const requiredIds = new Set(formRequired.map((f) => f.fieldId));
    current = null;
    target = commonItems.find((it) => it.id === work.at) ?? commonItems.find((it) => !done(it)) ?? null;
    // 이번에 답한 공통 정보는 주고받은 말로, 미리 채워졌거나 전에 저장한 것은 표 하나로 보여 준다
    const said = work.said.map((id) => commonItems.find((it) => it.id === id)).filter((it) => it && it !== target && done(it));
    const known = commonItems.filter((it) => it !== target && valueAt(it) && !said.includes(it));
    const rest = commonItems.filter((it) => !done(it));
    const info = new Map(form.forms.map((f) => [f.name, f]));
    counts.length = 0;
    const own = groupBy(myFields(form).filter((f) => f.fillBy === 'USER' && !f.common && !requiredIds.has(f.fieldId)), (f) => f.form).map((fields) => {
      const count = el('span', { className: 'tag' });
      counts.push(() => { count.textContent = `${fields.filter(valueOf).length}/${fields.length}`; });
      return el('div', { className: 'row' }, el('div', { className: 'rowTitle' }, fields[0].form, count),
        info.get(fields[0].form)?.who ? el('p', { className: 'sub' }, info.get(fields[0].form).who) : '',
        ...fields.map((f) => {
          const more = [squeeze(f.section) !== squeeze(f.label) && f.section, f.condition && '쓰는 때: ' + f.condition].filter(Boolean).join(' · ');
          return valueInput(work.values, f.fieldId, el('span', {}, f.label, more ? el('span', { className: 'sub' }, ` (${more})`) : ''));
        }));
    });
    // 채운 공통 값을 상자로 모아 보여 준다. 묻는 동안에는 미리 채워 둔 것만, 다 물은 뒤에는 모두
    const filled = (title, list) => el('div', { className: 'card' }, cardHead('ui-checks', title, el('span', { className: target ? 'tag' : list.every(valueAt) ? 'tag done' : 'tag check' },
      target ? `${list.length}개` : list.every(valueAt) ? '입력 완료' : `${list.filter(valueAt).length}/${list.length}`)),
      el('div', { className: 'boxes' }, ...list.map((it) => el('div', {}, el('div', { className: 'sub' }, it.label,
        valueAt(it) && profile?.[it.key] === it.store[it.key] ? el('em', {}, '자동 채움') : '', fixButton(it)),
        el('div', { className: valueAt(it) ? 'in' : 'in empty' }, valueAt(it) || '비어 있음')))));
    const question = (it) => el('span', {}, el('span', { className: 'sub where' }, `${it.where} · ${commonItems.indexOf(it) + 1}/${commonItems.length}`), eul(it.label) + ' 알려 주세요.');
    const anyRequired = commonItems.length + formRequired.length > 0;
    const autoCount = commonItems.filter((it) => valueAt(it) && profile?.[it.key] === it.store[it.key]).length;
    const intro = !form.fields.length ? '채울 칸을 찾지 못했어요. 신청서 양식을 함께 올려 주세요.'
      : !anyRequired ? '꼭 적을 정보는 없어요. 준비되면 아래에서 이어 갈게요.'
        : autoCount ? '프로필과 이전 문서에서 가져온 값은 미리 채워 뒀어요. 틀린 것만 고치고, 비어 있는 칸만 적어 주세요. 이 답은 AI에 보내지 않아요.'
          : '이 답은 AI에 보내지 않아요. 모르면 건너뛰어도 돼요. 주민등록번호와 계좌번호는 적지 마세요.';
    area.replaceChildren(
      say(intro, target && known.length ? filled('미리 채워 둔 기본 정보', known) : ''),
      ...said.flatMap((it) => [say(question(it)), mine(valueAt(it) || '건너뛸게요', fixButton(it))]));
    if (target) {
      const it = target, chips = it.key === '성별' ? ['남성', '여성'].map((t) => chipButton(t, () => answer(it, t))) : [];
      chips.push(chipButton(valueAt(it) ? '지우기' : '건너뛰기', () => answer(it, ''), 'chip quiet'));
      if (done(it)) chips.push(chipButton('그대로 두기', () => {
        delete work.typed[it.id];
        work.at = null;
        move();
      }, 'chip quiet'));
      else if (rest.length > 1) chips.push(chipButton(`남은 ${rest.length}개 모두 건너뛰기`, () => {
        bulkSkipped = rest.map((x) => x.id);
        bulkSkipped.forEach((id) => work.skipped.add(id));
        work.at = null;
        move();
      }, 'chip quiet'));
      const others = rest.filter((x) => x !== target);
      const upcoming = others.length ? el('div', { className: 'upcoming' },
        el('span', { className: 'sub' }, `다음에 물을 기본 정보 (${others.length}개):`),
        ...others.map((x) => {
          const jump = el('button', { type: 'button', className: 'jumpChip', disabled: !!work.busy || work.sending }, x.label);
          jump.addEventListener('click', () => {
            work.at = x.id;
            move();
            composer.focusInput();
          });
          return jump;
        })) : '';
      area.append(current = say(question(it), el('div', { className: 'chips' }, ...chips), upcoming));
    } else if (commonItems.length) {
      const undo = bulkSkipped.some((id) => {
        const it = commonItems.find((x) => x.id === id);
        return it && work.skipped.has(id) && !valueAt(it);
      });
      const missingCommon = commonItems.filter((it) => !valueAt(it));
      const summaryText = missingCommon.length
        ? `기본 정보 ${commonItems.length}개 중 ${commonItems.length - missingCommon.length}개를 채웠어요. 비어 있는 칸(${missingCommon.map((x) => x.label).join(', ')})은 아래에서 바로 적을 수 있어요.`
        : `기본 정보 ${commonItems.length}개를 모두 확인했어요.`;
      area.append(current = say(summaryText,
        undo ? el('div', { className: 'chips' }, chipButton('빈 것부터 다시 묻기', () => {
          bulkSkipped.forEach((id) => work.skipped.delete(id));
          bulkSkipped = [];
          move();
          composer.focusInput();
        })) : '', filled('기본 정보', commonItems)));
    }
    if (formRequired.length) {
      const card = formFieldsCard(formRequired);
      const msg = say('이 양식에만 들어가는 칸이에요. 필요한 칸만 골라 적고, 나중에 쓸 칸은 비워 둬도 돼요.', card);
      if (!target) current = msg;
      area.append(msg);
    }
    if (own.length) area.append(say('해당하는 것이 있으면 여기에 적어 주세요. 없으면 넘어가도 돼요.', sheet('그 밖에 적을 칸', `서식 ${own.length}개 · AI에 보내지 않아요`, ...own)));

    refresh();
  }
  const refresh = () => counts.forEach((f) => f());
  const reveal = () => {
    current?.scrollIntoView({ block: 'end' });
    return !!current;
  };
  const input = () => {
    if (work.busy) return { hint: '몽땅이가 글을 쓰고 있어요. 끝나면 고칠 수 있어요' };
    if (!target) return { hint: '위에서 바로 적거나 고치기를 눌러 주세요' };
    const it = target;
    return { key: it.id, label: it.label, hint: EXAMPLES[it.key] ?? eul(it.label) + ' 적어 주세요', value: it.store[it.key] ?? '', inputMode: INPUT_MODES[it.key], secret: true, send: work.sending ? null : (t) => answer(it, t) };
  };
  return { area, draw, refresh, input, reveal, pending: () => !!target };
}

// 짧은 글에 AI가 붙이는 제안의 이름 (Python drafts.py의 MORE와 같은 글자). 고칠 점이 아니라서 따로 보여 준다
const MORE = '더 알려 주면 글이 풍부해지는 것';
// 답에 없는 것은 AI가 [확인 필요: 무엇]으로 남긴다
const gaps = (text) => text.match(/\[확인 필요[^\]]*\]/g) ?? [];

// AI가 짐작한 것을 확인받는 질문. "네"라고 한 것만 글에 쓰고, 다르면 직접 적는다
function confirmRow(q, i, changed) {
  const answers = [['맞아요', '네'], ['아니에요', '아니요']], own = () => !answers.some(([, value]) => value === work.replies[i]);
  const input = el('input', { type: 'text', maxLength: 2000, autocomplete: 'off', placeholder: '다르거나 덧붙일 것 적기' });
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
function questionCard(f, rows) {
  const count = el('span', { className: 'tag' });
  const refresh = () => { count.textContent = `${rows.filter(([, i]) => work.replies[i]?.trim()).length}/${rows.length}`; };
  refresh();
  return el('div', { className: 'card' }, el('div', { className: 'rowTitle' }, f.label, count), ...rows.map(([q, i]) => {
    if (q.more) return confirmRow(q, i, () => { refresh(); edited(); });
    const input = el('textarea', { rows: 3, maxLength: 2000, value: work.replies[i] ?? '' });
    input.addEventListener('input', () => {
      work.replies[i] = input.value;
      refresh();
      edited();
    });
    return el('label', { className: 'value' }, q.question, q.example ? el('span', { className: 'sub example' }, '예: ' + q.example) : '', input);
  }));
}

// 초안 한 칸. 문서처럼 보이고, 누르면 그 자리에서 고친다. changed는 고칠 때마다 부를 일
function draftSection(field, changed, liveNodes, sectionUndo) {
  const id = field.fieldId, liveText = work.live?.texts?.[id];
  if (work.live?.revising && liveText !== undefined) {
    const pre = el('div', { className: 'live-text' }, liveText);
    const box = el('div', { className: 'sec live' }, el('h3', {}, field.label, el('span', { className: 'tag live' }, '고치는 중 · 검토 전')), pre);
    liveNodes?.set(id, { pre, box });
    return box;
  }
  const section = work.drafts[0].sections.find((s) => s.fieldId === id);
  if (!section) return el('div', { className: 'sec' }, el('b', {}, field.label), el('p', { className: 'sub' }, '답이 없어서 쓰지 않았어요. 답을 적고 다시 쓰기를 눌러 주세요.'));
  const note = el('div'), fresh = !work.live && work.drafts[0].changed?.includes(id);
  const prevText = fresh ? work.drafts[1]?.sections.find((s) => s.fieldId === id)?.text : null;
  const hasDiff = prevText != null && prevText !== section.text;
  // AI를 기다리는 동안 고치면 새 글이 올 때 사라지므로 잠근다
  const input = el('textarea', { rows: 1, maxLength: 10000, value: work.texts[id], readOnly: !!work.busy });
  // 글 상자 뒤에 같은 글을 깔아 높이를 맞추고 [확인 필요]에 색을 칠한다
  const back = el('div', { className: 'back-text' }), size = el('span', { className: 'sub' });
  back.setAttribute('aria-hidden', 'true');
  input.setAttribute('aria-label', field.label);
  const found = work.drafts[0].review.filter((r) => r.fieldId === id && !r.passed), ideas = found.filter((r) => r.criterion === MORE).flatMap((r) => r.details);
  const doubts = found.filter((r) => r.criterion !== MORE).flatMap((r) => r.details.map((d) => `${r.criterion}: ${d}`));

  const ranges = hasDiff && !gaps(section.text).length ? changedRanges(prevText, section.text) : [];
  const legend = el('p', { className: 'compareLegend' }, ranges.length ? '밑줄은 새로 쓰거나 바꾼 표현이에요.' : '이전 글과 비교할 수 있어요.');
  const badge = el('span', { className: 'tag' }, '방금 고침');
  let comparison;
  if (hasDiff) {
    const part = (title, style, text, nodes) => el('section', { className: 'comparePart ' + style },
      el('h3', {}, title, el('small', {}, [...text].length + '자')), el('p', {}, ...nodes));
    const undo = el('button', { type: 'button', className: 'ghost' }, '이전 글로 되돌리기');
    const content = el('div', { className: 'comparison' }, el('b', {}, field.label),
      part('수정 전', 'before', prevText, [prevText]),
      part('수정 후', 'after', section.text, renderChanges(section.text, ranges)),
      ranges.length ? el('p', { className: 'compareLegend' }, '수정 후 문장에서 밑줄 친 부분이 달라졌어요.') : '',
      sectionUndo ? undo : '');
    comparison = sheet('수정 전후 비교', '', content);
    undo.addEventListener('click', () => {
      comparison.querySelector('dialog').close();
      sectionUndo?.();
    });
  }
  const undoBtn = fresh && sectionUndo ? el('button', { type: 'button', className: 'ghost quick' }, '되돌리기') : null;
  if (undoBtn) {
    undoBtn.setAttribute('aria-label', '이번 수정 되돌리기');
    undoBtn.addEventListener('click', sectionUndo);
  }
  const quickEdit = el('button', { type: 'button', className: 'ghost quick', disabled: !!work.busy }, icon('stars'), ' AI 수정');
  quickEdit.setAttribute('aria-label', `${field.label} 칸 AI에게 고쳐 달라기`);
  quickEdit.addEventListener('click', () => composer.prefill(`'${field.label}' 칸: `));
  function check() {
    const text = work.texts[id], left = gaps(text), length = [...text].length, over = field.maxLength && length > field.maxLength;
    const edited = section.edited || text !== section.text;
    size.className = over ? 'warn' : 'sub';
    size.textContent = field.maxLength ? `${length} / ${field.maxLength}자` : `${length}자`;
    const comparable = hasDiff && !edited;
    back.replaceChildren(...renderChanges(text, comparable ? ranges : [], true), ' ');
    if (comparison) comparison.hidden = !comparable;
    legend.hidden = !comparable;
    badge.hidden = !fresh || edited;
    note.replaceChildren(
      edited ? el('p', { className: 'sub' }, '직접 고친 글은 AI가 검토하지 않았어요') : '',
      left.length ? el('div', { className: 'gaps' }, `직접 채울 곳 ${left.length}개`, el('ul', {}, ...left.map((g) => el('li', {}, g)))) : '',
      doubts.length ? el('div', { className: 'warn' }, el('div', {}, `${edited ? '고치기 전 글에서 ' : ''}확인할 점 ${doubts.length}개`), el('ul', {}, ...doubts.map((d) => el('li', {}, d)))) : '',
      ideas.length && !edited ? el('div', { className: 'ideas' }, '알려 주시면 글이 더 좋아져요', el('ul', {}, ...ideas.map((d) => el('li', {}, d))), '아래 "AI 수정"을 누르고 적어 주세요. 없으면 그대로 두셔도 돼요.') : '');
  }
  input.addEventListener('input', () => {
    work.texts[id] = input.value;
    check();
    changed();
    edited();
  });
  check();
  return el('div', { className: fresh ? 'sec fresh' : 'sec' },
    el('h3', {}, field.label, size, badge),
    el('div', { className: 'paper' }, back, input), legend, note,
    el('div', { className: 'edits' }, comparison ?? '', undoBtn ?? '', quickEdit));
}

// 초안을 처음 쓰거나 다시 쓰는 동안 실시간으로 보여 주는 미리보기 카드 (검토 전)
function liveDraftCard(fields, liveNodes) {
  const shown = fields.filter((f) => work.live.texts[f.fieldId] !== undefined);
  return el('div', { className: 'card draftbox' },
    cardHead('file-earmark-text', '초안', el('span', { className: 'tag live' }, '초안 쓰는 중 · 검토 전')),
    ...shown.map((f) => {
      const pre = el('div', { className: 'live-text' }, work.live.texts[f.fieldId]);
      const box = el('div', { className: 'sec live' }, el('h3', {}, f.label), pre);
      liveNodes.set(f.fieldId, { pre, box });
      return box;
    }),
    el('div', { className: 'foot' }, el('span', { className: 'sub' }, '검토가 끝나면 최종 글로 바뀌고 저장돼요')));
}

// 초안 카드: 글, AI 검토 결과, 수정 요청
function draftCard(fields, liveNodes, onUndo) {
  const draft = work.drafts[0], review = el('div', { className: 'review' });
  // 검토한 뒤에 직접 고친 칸은 결과에서 뺀다. 자세한 내용은 칸마다 글 아래에 나온다
  function draw() {
    const same = new Set(draft.sections.filter((s) => !s.edited && work.texts[s.fieldId] === s.text).map((s) => s.fieldId));
    const rows = groupBy(draft.review.filter((r) => same.has(r.fieldId) && r.criterion !== MORE), (r) => r.criterion).map((list) => [list[0].criterion, list.filter((r) => !r.passed).reduce((sum, r) => sum + Math.max(1, r.details.length), 0)]);
    const total = rows.reduce((sum, [, n]) => sum + n, 0);
    review.hidden = !rows.length;
    review.replaceChildren(el('div', { className: 'reviewhead' }, icon('clipboard-check'), 'AI 검토', el('b', { className: total ? 'check' : '' }, total ? `확인할 점 ${total}개` : '고칠 점 없음'),
      same.size < draft.sections.length ? el('span', { className: 'sub' }, '직접 고친 칸은 뺐어요') : ''),
      el('ul', {}, ...rows.map(([name, n]) => el('li', { className: n ? 'check' : '' }, icon(n ? 'exclamation-circle-fill' : 'check-circle-fill'), el('span', {}, name, n ? ` (${n}개)` : '')))));
  }
  draw();
  const talk = el('button', { type: 'button', className: 'ghost', disabled: !!work.busy || !draft.sections.length }, icon('pencil'), ' 수정 요청');
  talk.addEventListener('click', () => composer.focusInput());
  const changedIds = !work.live && draft.changed?.length ? draft.changed : [];
  const canUndo = changedIds.length > 0 && !!work.drafts[1] && !work.busy && !!onUndo;
  const headUndo = canUndo && changedIds.length > 1 ? el('button', { type: 'button', className: 'ghost quick' }, '이번 수정 되돌리기') : null;
  headUndo?.addEventListener('click', onUndo);
  const headTag = work.live?.revising ? el('span', { className: 'tag live' }, '고치는 중 · 검토 전') : el('span', { className: 'tag' }, `${draft.version}번째 글`);
  const head = cardHead('file-earmark-text', '초안', headTag);
  if (headUndo) head.append(headUndo);
  return el('div', { className: 'card draftbox' }, head,
    ...fields.map((f) => draftSection(f, draw, liveNodes, canUndo && changedIds.length === 1 ? onUndo : null)), review, el('div', { className: 'foot' }, talk, el('span', { className: 'sub' }, '글을 누르면 직접 고칠 수 있어요')));
}

// 3단계 글쓰기: 질문 만들기 → 하나씩 묻고 답하기 → 초안 → 채팅으로 고치기. 서술 칸이 없는 양식이면 이 단계가 없다
function writeStep(form) {
  const area = el('div', { className: 'step' }), liveNodes = new Map();
  let drafted = false; // 초안이 있어서 채팅으로 고칠 수 있는지
  let shown = [], target = -1, current = null, bulkSkipped = []; // 이번에 묻는 질문들, 지금 답할 질문(없으면 -1), 지금 답하거나 누를 말풍선
  const answered = (i) => !!work.replies[i]?.trim(), handled = (i) => answered(i) || work.skipped.has(i);
  const labelOf = (id) => form.fields.find((f) => f.fieldId === id)?.label ?? '';

  // 답 하나를 받아 바로 저장하고 다음 질문으로. 빈 글자는 건너뛰기다. 저장하지 못하면 쓴 글이 입력창에 그대로 남는다
  async function answer(i, text) {
    const mine = work, tapped = !composer.contains(document.activeElement);
    if (mine.busy || mine.sending) return;
    if (mine.questions[i].more) text = { 맞아요: '네', 아니에요: '아니요' }[text] ?? text;
    if (!(await keep(mine.replies, i, text, draw))) return;
    delete mine.typed['q' + i];
    mine.at = null;
    if (text) mine.skipped.delete(i);
    else mine.skipped.add(i);
    draw();
    saveBar.refresh();
    reveal();
    if (target >= 0 && !(tapped && mine.questions[target].more)) composer.focusInput();
    else current?.querySelector('button')?.focus({ preventScroll: true });
  }

  // 질문 하나와 내 답. 지금 답할 질문이면 답 대신 누를 버튼이 나온다
  function turn(i, buttons) {
    const q = work.questions[i], bubble = el('span', {}, el('span', { className: 'sub where' }, `${labelOf(q.fieldId)} · ${shown.indexOf(i) + 1}/${shown.length}`), q.question,
      q.example ? el('span', { className: 'sub example' }, '예: ' + q.example) : '');
    if (i === target) return [current = say(bubble, el('div', { className: 'chips' }, ...buttons))];
    const back = el('button', { type: 'button', className: 'back', disabled: !!work.busy || work.sending }, '고치기');
    back.setAttribute('aria-label', '답 고치기: ' + q.question);
    back.addEventListener('click', () => {
      work.at = i;
      draw();
      saveBar.refresh();
      reveal();
      composer.focusInput();
    });
    const text = work.replies[i];
    return [say(bubble), mine(!answered(i) ? '건너뛸게요' : q.more && text === '네' ? '맞아요' : q.more && text === '아니요' ? '아니에요' : text, back)];
  }

  function turnButtons() {
    const i = target, more = work.questions[i].more, rest = shown.filter((n) => !handled(n));
    return [
      ...(more ? [chipButton('맞아요', () => answer(i, '네')), chipButton('아니에요', () => answer(i, '아니요'))] : []),
      chipButton(answered(i) ? '답 지우기' : '건너뛰기', () => answer(i, ''), 'chip quiet'),
      ...(handled(i) ? [chipButton('그대로 두기', () => {
        delete work.typed['q' + i];
        work.at = null;
        draw();
        saveBar.refresh();
        reveal();
      }, 'chip quiet')] : rest.length > 1 && shown.some(answered) ? [chipButton(`남은 ${rest.length}개 모두 건너뛰기`, () => {
        bulkSkipped = [...rest];
        bulkSkipped.forEach((n) => work.skipped.add(n));
        draw();
        saveBar.refresh();
        reveal();
      }, 'chip quiet')] : [])];
  }

  const input = () => {
    if (work.busy) return { hint: '몽땅이가 쓰고 있어요' };
    if (drafted) return { key: 'feedback', label: '초안을 어떻게 고칠지', hint: 'AI에게 수정 요청하기', value: '', max: 1000, send: tell };
    if (target < 0) return { hint: '위의 버튼을 눌러 주세요' };
    const i = target, q = work.questions[i], text = work.replies[i] ?? '';
    return { key: 'q' + i, label: '답: ' + q.question, hint: q.more ? '다르거나 덧붙일 것을 적어 주세요' : '답을 적어 주세요',
      value: q.more && ['네', '아니요'].includes(text) ? '' : text, send: work.sending ? null : (t) => answer(i, t) };
  };
  // 채팅으로 고치기. 직접 고친 글은 이름이나 주소를 다 가리지 못할 수 있어서 처음 한 번 물어본다
  function tell(text) {
    const mine = work, touched = mine.drafts[0].sections.some((s) => s.edited || mine.texts[s.fieldId] !== s.text);
    if (mine.busy || mine.sending) return;
    if (touched && !mine.chat.agreed && !confirm('직접 고친 글도 AI에 보내야 고칠 수 있어요.\n저장된 내 정보와 전화번호, 이메일은 가리지만, 글에 새로 적은 이름이나 주소는 가리지 못할 수 있어요.\n보내도 될까요?')) return;
    mine.asking = text;
    ask('drafts', '글을 고치고 있어요.', { instruction: text, ...(touched ? { agreed: true } : {}) });
  }

  // 주고받은 말. 최근 것만 펼친다. 마지막으로 고친 것은 바로 되돌릴 수 있다
  function talkTurns() {
    const turns = work.chat.turns, recent = 6, last = turns.length - 1;
    const bubbles = turns.map((t, i) => {
      if (t.who === 'me') return mine(t.text);
      const undo = i === last && t.version && t.version === work.drafts[0].version && work.drafts[1];
      const b = say(t.text, undo && !work.drafts[0].changed?.length ? el('div', { className: 'chips' }, chipButton('되돌리기', () => ask('drafts', '이전 글을 불러오고 있어요', { baseVersion: work.drafts[1].version }))) : '');
      if (i === last) current = b;
      return b;
    });
    const old = bubbles.slice(0, -recent);
    return [old.length ? sheet(`앞에서 나눈 말 ${old.length}개`, '', ...old) : '', ...bubbles.slice(-recent)];
  }

  // 지금 답할 곳이 보이게 한다. 없으면 false
  const reveal = () => {
    current?.scrollIntoView({ block: 'end' });
    return !!current;
  };
  async function ask(path, busy, more = {}) {
    const mine = work, streaming = path === 'drafts' && !more.baseVersion;
    const stages = more.instruction ? [['revise', '수정 작성'], ['review', '사실 확인'], ['save', '저장']]
      : streaming ? (mine.asked ? [['write', '초안 작성'], ['review', '사실 검토'], ['save', '저장']] : [['confirm', '확인할 점 찾기'], ['write', '초안 작성'], ['review', '사실 검토'], ['save', '저장']])
      : [[path, busy]];
    let userScrolled = false;
    const markScrolled = () => { userScrolled = true; };
    addEventListener('wheel', markScrolled, { passive: true });
    addEventListener('touchmove', markScrolled, { passive: true });
    mine.busy = busy; // 두 번 누르지 못하게 먼저 막는다
    mine.live = streaming ? { revising: !!more.instruction, pass: {}, texts: {} } : null;
    mine.progress = makeProgress(stages, busy, {
      persistNote: streaming,
    });
    saveBar.fault.textContent = '';
    draw();
    saveBar.refresh();
    if (mine.asking || (streaming && mine.drafts.length)) reveal();
    try {
      if (needsSave(mine) && !(await saveBar.save())) return;
      saveBar.refresh();
      error.textContent = '';
      const payload = { updatedAt: mine.updatedAt, ...more };
      const followBox = (box) => {
        if (userScrolled || !box) return;
        const limit = (saveBar.offsetHeight ? saveBar.getBoundingClientRect().top : window.innerHeight) - 12;
        if (box.getBoundingClientRect().bottom > limit) box.scrollIntoView({ block: 'end' });
      };
      const got = streaming ? await streamApi(`/api/threads/${encodeURIComponent(mine.id)}/${path}`, payload, {
        step: ({ stage, message, current, total }) => {
          if (work !== mine) return;
          if (message) mine.busy = message;
          mine.progress?.update(stage, message, current, total);
          saveBar.refresh();
        },
        'draft.delta': ({ fieldId, text, pass = 1 }) => {
          if (work !== mine || !mine.live || !fieldId) return;
          const isNew = mine.live.texts[fieldId] === undefined;
          if (mine.live.pass[fieldId] !== pass) {
            mine.live.pass[fieldId] = pass;
            mine.live.texts[fieldId] = '';
          }
          mine.live.texts[fieldId] += text ?? '';
          mine.progress?.bump();
          if (isNew || !liveNodes.has(fieldId)) {
            draw();
            followBox(liveNodes.get(fieldId)?.box);
          } else {
            const node = liveNodes.get(fieldId);
            node.pre.textContent = mine.live.texts[fieldId];
            followBox(node.box); // 스크롤하지 않았을 때만 쓰는 문장 끝이 아래 고정 줄에 가리지 않게 따라간다
          }
        },
      }) : await api('POST', `/api/threads/${encodeURIComponent(mine.id)}/${path}`, payload);
      mine.updatedAt = got.updatedAt;
      mine.saved = true;
      mine.status = 'OPEN';
      mine.questions = got.answers.questions; // 새 질문은 뒤에 붙으므로 적던 답의 순서는 그대로다
      mine.asked = !!got.answers.asked;
      mine.questions.forEach((q, i) => { mine.replies[i] ??= q.answer; });
      if (got.draft) {
        mine.drafts.unshift(got.draft);
        mine.texts = textsOf(got.draft);
      }
      if (more.instruction) {
        mine.chat.turns.push({ who: 'me', text: more.instruction }, { who: 'ai', text: got.reply, version: got.draft?.version });
        mine.chat.agreed ||= !!more.agreed;
        delete mine.typed.feedback;
      }
    } catch (err) {
      if (work === mine) {
        explain(err, saveBar.fault); // 모든 AI 오류를 아래 저장 줄에 보이고 스크롤을 옮기지 않는다
        if (err.code !== 'LOGIN_REQUIRED') saveBar.fault.append(' 적은 내용은 그대로예요. 다시 시도해 주세요.');
      }
      return;
    } finally {
      removeEventListener('wheel', markScrolled);
      removeEventListener('touchmove', markScrolled);
      mine.progress?.stop();
      mine.progress = null;
      mine.busy = mine.asking = '';
      mine.live = null;
      if (work === mine) {
        draw();
        saveBar.refresh();
      }
    }
    if (work !== mine) return;
    if (!userScrolled) {
      const written = streaming && !more.instruction && area.querySelector('.draftbox');
      if (written) written.closest('.msg').scrollIntoView({ block: 'start' }); // 앞의 채팅이 아니라 새로 쓴 글을 보여 준다
      else if (more.instruction && mine.drafts[0].changed?.length) {
        area.querySelector('.sec.fresh')?.scrollIntoView({ block: 'center' });
      } else if (!reveal()) area.scrollIntoView({ block: 'start' });
    }
    if (composer.isOpen()) composer.focusInput();
    else {
      area.tabIndex = -1;
      area.focus({ preventScroll: true });
    }
  }
  function draw() {
    target = -1;
    drafted = false;
    current = null;
    liveNodes.clear();
    const fields = writingFields(form);
    const has = (f) => work.questions.some((q) => q.fieldId === f.fieldId);
    const written = (f) => work.drafts[0]?.sections.some((s) => s.fieldId === f.fieldId) || work.drafts[0]?.skippedFields.includes(f.fieldId);
    const go = (text, path, busy, more) => {
      const button = el('button', { type: 'button', disabled: !!work.busy }, text);
      button.addEventListener('click', () => {
        button.closest('dialog')?.close();
        ask(path, busy, more);
      });
      return button;
    };
    const status = work.progress ? work.progress.box : '';
    const cards = (more) => fields.flatMap((f) => {
      const rows = work.questions.flatMap((q, i) => (q.fieldId === f.fieldId && !!q.more === more ? [[q, i]] : []));
      return rows.length ? [[f, rows]] : [];
    }).map(([f, rows]) => questionCard(f, rows));
    const extra = cards(true), warn = el('p', { className: 'warn' }, '답은 AI에 보내요. 이름, 주소, 연락처는 적지 마세요.');
    const hasLiveDraft = !!work.live && !work.live.revising && Object.keys(work.live.texts).length > 0;

    if (fields.every(written)) {
      const label = new Map(form.fields.map((f) => [f.fieldId, f.label]));
      drafted = work.drafts[0].sections.length > 0;
      const talked = talkTurns(), intro = '사실과 맞는지 확인해 주세요. AI에 수정을 요청할 때는 이름과 연락처, 주소를 빼 주세요.';
      const chatting = work.asking || work.chat.turns.length;
      const rewriting = !!work.busy && !work.asking;
      const onUndo = work.drafts[1] ? () => ask('drafts', '이전 글을 불러오고 있어요', { baseVersion: work.drafts[1].version }) : null;
      const draftTurn = say(rewriting ? '새 글을 쓰고 있어요.' : chatting ? '지금 글이에요.' : intro,
        rewriting ? status : '',
        hasLiveDraft ? liveDraftCard(fields, liveNodes) : draftCard(fields, liveNodes, onUndo),
        sheet('답을 고쳐서 다시 쓰기', '지금 글은 이전 글에 남아요', warn, el('p', { className: 'sub' }, '질문의 답으로 처음부터 새로 써요. 직접 고치거나 채팅으로 고친 내용은 새 글에 들어가지 않아요.'),
          ...cards(false), ...extra, go('다시 쓰기', 'drafts', '새 글을 쓰고 있어요.')),
        work.drafts.length > 1 ? sheet(`이전 글 ${work.drafts.length - 1}개`, '', ...work.drafts.slice(1).map((d) => el('section', { className: 'pastVersion' }, el('b', {}, `${d.version}번째 글`), el('p', { className: 'sub' }, time(d.createdAt)),
          ...d.sections.flatMap((s) => [el('b', {}, label.get(s.fieldId) ?? ''), el('p', { className: 'draft' }, s.text)]),
          go('이 글로 돌아가기', 'drafts', '이전 글을 불러오고 있어요', { baseVersion: d.version })))) : '');
      const lastReply = work.chat.turns.at(-1);
      if (!work.busy && lastReply?.who === 'ai' && lastReply.version === work.drafts[0].version && work.drafts[0].changed?.length) {
        talked.pop();
        draftTurn.querySelector('.bubble').textContent = lastReply.text || '수정한 글이에요.';
        current = draftTurn.querySelector('.bubble');
      }
      if (rewriting) current = draftTurn;
      area.replaceChildren(...(chatting ? [say(intro), ...talked] : []), ...(work.asking ? [mine(work.asking), current = say('요청을 반영하고 있어요.', status)] : []), draftTurn);
    } else if (!fields.every(has)) {
      area.replaceChildren(say(`글로 써야 하는 칸이 ${fields.length}개 있어요. 칸마다 질문 하나에 짧게 답하면 초안을 써 드릴게요.`,
        el('div', { className: 'card parsed' }, cardHead('pencil-square', '글로 쓰는 칸', el('span', { className: 'tag' }, `${fields.length}개`)), el('ul', {}, ...fields.map((f) => el('li', {}, el('span', {}, f.label), f.maxLength ? el('span', { className: 'src' }, `${f.maxLength}자까지`) : ''))),
          go('질문 만들기', 'questions', '질문을 만들고 있어요.')), status));
    } else {
      const confirming = work.asked && extra.length > 0;
      shown = work.questions.flatMap((q, i) => (!!q.more === confirming && fields.some((f) => f.fieldId === q.fieldId) ? [i] : []));
      target = shown.includes(work.at) ? work.at : shown.find((i) => !handled(i)) ?? -1;
      const buttons = target < 0 ? [] : turnButtons();
      area.replaceChildren(say(confirming ? '꼭 필요한 것만 하나씩 더 여쭤볼게요. 맞으면 "맞아요"를 누르고, 다르거나 덧붙일 것이 있으면 아래에 적어 주세요. 건너뛴 것은 글에 쓰지 않아요.'
        : '하나씩 여쭤볼게요. 짧게 답해도 괜찮아요. 꼭 필요한 것이 빠졌을 때만 칸마다 하나 더 여쭤볼게요.',
        warn, confirming ? sheet('앞에서 쓴 답', '', ...cards(false)) : ''),
        ...shown.filter((i) => i === target || handled(i)).flatMap((i) => turn(i, buttons)));
      if (work.busy) area.append(current = say('잠시만 기다려 주세요.', status, hasLiveDraft ? liveDraftCard(fields, liveNodes) : ''));
      else if (target < 0) {
        const undo = bulkSkipped.some((n) => shown.includes(n) && work.skipped.has(n) && !answered(n));
        area.append(current = say(`질문 ${shown.length}개 중 ${shown.filter(answered).length}개에 답해 주셨어요. 고칠 답이 있으면 지금 고쳐 주세요.`,
          undo ? el('div', { className: 'chips' }, chipButton('빈 것부터 다시 묻기', () => {
            bulkSkipped.forEach((n) => work.skipped.delete(n));
            bulkSkipped = [];
            draw();
            saveBar.refresh();
            reveal();
            composer.focusInput();
          })) : '',
          confirming ? go('초안 만들기', 'drafts', '초안을 쓰고 검토하고 있어요.') : go('답 다 적었어요', 'drafts', '답을 읽고 있어요.')));
      }
    }
  }
  return { area, draw, input, reveal, pending: () => target >= 0 };
}

// 4단계 마무리의 양식으로 받기: 승인한 뒤에 파일마다 채운 HWPX를 받는다. 자리를 찾는 중이면 목록이 늦게 온다
function receiveArea(form) {
  const card = el('div', { className: 'card' }), fault = el('p', { className: 'error' });
  const area = say('', card), bubble = area.querySelector('.bubble');
  let shown = ''; // 목록을 받아 온 때의 updatedAt. 고치고 다시 승인하면 새로 받아 온다
  fault.setAttribute('role', 'alert');
  const again = () => {
    const b = el('button', { type: 'button', className: 'ghost' }, '다시 시도');
    b.addEventListener('click', load);
    return b;
  };
  async function load() {
    const mine = work, at = shown = mine.updatedAt, waiting = el('p', { className: 'sub waiting' }, '양식에서 채울 자리를 확인하고 있어요.');
    waiting.setAttribute('role', 'status');
    fault.textContent = '';
    bubble.textContent = '적은 내용을 양식에 채워 드릴게요.';
    card.replaceChildren(waiting);
    let list;
    try {
      list = await api('GET', `/api/threads/${encodeURIComponent(mine.id)}/files`);
    } catch (err) {
      if (work !== mine || shown !== at) return;
      explain(err, fault);
      return card.replaceChildren(fault, again());
    }
    if (work === mine && shown === at) paint(list);
  }
  function fileRow(f) {
    const info = el('div', {}, el('b', {}, f.name), el('div', { className: 'sub' }, f.ready ? `${f.filled}칸을 채웠어요` : f.message));
    if (!f.ready) return el('div', { className: 'receive' }, info);
    const b = el('button', { type: 'button' }, '양식으로 받기');
    b.setAttribute('aria-label', `${f.name} 양식으로 받기`);
    b.addEventListener('click', async () => {
      const mine = work;
      b.disabled = true;
      fault.textContent = '';
      try {
        await download(`/api/threads/${encodeURIComponent(mine.id)}/files/${f.no}`, f.name.replace(/\.[^.]*$/, '') + '_작성.hwpx');
      } catch (err) {
        if (work === mine) explain(err, fault);
      }
      b.disabled = false;
    });
    if (f.replaced.length) info.append(el('p', { className: 'warn' }, `안내나 예시 글을 지우고 내 내용을 넣은 칸이 있으니 원본과 비교해 주세요: ${[...new Set(f.replaced)].join(', ')}`));
    return el('div', { className: 'receive' }, info, b);
  }
  function paint(list) {
    const ready = list.files.some((f) => f.ready), marks = writingFields(form).reduce((n, f) => n + gaps(valueOf(f)).length, 0);
    const move = list.left.filter((f) => f.why === 'NO_SPOT');
    bubble.textContent = ready ? '양식에 채워 뒀어요. 필요한 파일을 받으세요.' : '지금은 양식에 채워 드릴 수 있는 파일이 없어요.';
    card.replaceChildren(ready ? el('p', { className: 'warn' }, '성명처럼 여러 곳에 적는 칸은 일부만 채워질 수 있어요. 받은 파일에 빈칸이 없는지 확인해 주세요.') : '',
      ...list.files.map(fileRow), fault, list.retry ? again() : '',
      ready && marks ? el('p', { className: 'warn' }, `[확인 필요]가 ${marks}곳 있어요. 받은 파일에도 그대로 들어가니 채운 뒤에 내 주세요.`) : '',
      ready && move.length ? el('div', { className: 'row' }, el('div', { className: 'rowTitle' }, `직접 옮길 칸 ${move.length}개`, el('span', { className: 'sub' }, '적은 값은 있지만 양식에서 자리를 찾지 못했어요. 아래에서 복사해 주세요.')),
        ...groupBy(move, (f) => f.form).map((same) => el('p', { className: 'sub' }, el('b', {}, same[0].form), [...new Set(same.map((f) => f.label))].join(', ')))) : '',

      ready ? el('p', { className: 'sub' }, '한글 파일(HWPX)로 받아요. 내기 전에 열어서 칸이 맞는지, 글이 길어 쪽이 밀리지 않았는지 확인해 주세요.') : '');
  }
  return { area, draw: () => { if (shown !== work.updatedAt) load(); } };
}

// 4단계 마무리의 옮겨 적기: 적은 값과 글을 서식별로 복사한다. 원본 파일은 고치지 않는다
function copyArea(form) {
  const rows = el('div'), note = el('p', { className: 'sub' });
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
  all.className = 'ghost';
  const card = el('div', { className: 'card' });
  const area = say('', card);
  function draw(done) {
    const list = groups();
    area.querySelector('.bubble').textContent = done
      ? '양식에 채우지 못한 칸은 여기서 복사해 붙여 넣으세요.'
      : '적은 내용을 확인해 주세요. 맞으면 맨 아래에서 승인할 수 있어요.';
    all.disabled = !!work.busy || !list.some((g) => g.filled.length);
    card.replaceChildren(...(done ? [all, note, rows] : [rows, all, note]));
    rows.replaceChildren(...list.map((g) => {
      const count = [g.filled.length && `복사 ${g.filled.length}`, g.empty.length && `빈 칸 ${g.empty.length}`, g.self.length && `직접 쓰기 ${g.self.length}`].filter(Boolean).join(' · ');
      return el('div', { className: 'row' }, el('div', { className: 'rowTitle' }, g.name, el('span', { className: 'sub' }, count)),
        ...g.filled.map((f) => {
          const b = button('복사', nameOf(f) + ' 복사', (btn) => copy(btn, valueOf(f), `'${f.label}'을(를)`));
          b.disabled = !!work.busy;
          return el('div', { className: 'copy' }, el('div', {}, el('div', { className: 'sub' }, nameOf(f)), el('div', { className: 'draft' }, valueOf(f))), b);
        }),
        g.empty.length ? el('p', { className: 'sub' }, el('b', {}, '빈 칸'), namesOf(g.empty)) : '',
        g.self.length ? el('p', { className: 'sub' }, el('b', {}, '원본에 직접 쓸 칸'), namesOf(g.self)) : '');
    }));
  }
  return { area, draw };
}

// 4단계 마무리의 승인: 저장 완료로 바꾸기. 남은 것이 있으면 알려 주고, 그래도 할지는 사용자가 정한다
function finishArea(form, onShowDocs) {
  const button = el('button', { type: 'button' }, '승인하고 저장 완료'), next = el('div'), n = form.notice;
  const area = say('', el('div', { className: 'card' }, button, next));
  function draw(done) {
    area.querySelector('.bubble').textContent = done ? '저장 완료했어요. 이제 이렇게 하세요.' : '내용이 맞으면 승인해 주세요. 신청과 제출은 직접 하셔야 해요.';
    button.hidden = done;
    button.disabled = !!work.busy;
    const showDocs = el('button', { type: 'button', className: 'back', hidden: !form.documents.length }, '서류 다시 보기');
    showDocs.addEventListener('click', onShowDocs);
    next.replaceChildren(...(done ? [el('ol', {},
      el('li', {}, '아래에서 양식으로 받고, 못 채운 칸은 복사해 붙여 넣어요.'),
      el('li', {}, '서명, 날짜, 주민등록번호처럼 직접 쓸 칸을 채워요.'),
      el('li', {}, '필요 서류를 챙겨요. ', showDocs),
      el('li', {}, `직접 신청해요. 접수: ${period(n.applyStart, n.applyEnd)}, 방법: ${n.applyMethods.join(', ') || '공고문에서 확인해 주세요'}`))]
      : [el('p', { className: 'sub' }, '나중에 고치면 다시 작성 중으로 바뀌어요.')]));
  }
  button.addEventListener('click', async () => {
    const mine = work;
    if (Object.keys(mine.typed).length && !confirm('아직 보내지 않은 내용은 반영되지 않아요. 이대로 승인할까요?')) return;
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
      if (work === mine) saveBar.refresh();
    } catch (err) {
      if (work !== mine) return;
      explain(err, saveBar.fault);
    } finally {
      if (work === mine) {
        const done = work.status === 'DONE' && !work.dirty;
        draw(done);
        if (done) { // 위에 새로 나온 안내와 받기 버튼을 바로 보여 준다
          area.tabIndex = -1;
          area.focus({ preventScroll: true });
          area.scrollIntoView({ block: 'start' });
        }
      }
    }
  });
  return { draw, area };
}

function finishStep(form, onShowDocs) {
  const area = el('div', { className: 'step' }), approve = finishArea(form, onShowDocs), receive = receiveArea(form), copying = copyArea(form);
  const draw = () => {
    const done = work.status === 'DONE' && !work.dirty;
    approve.draw(done);
    copying.draw(done);
    if (done) receive.draw();
    // 승인 전에는 확인할 내용을 먼저, 승인 뒤에는 할 일 안내와 양식으로 받기를 먼저 보여 준다
    area.replaceChildren(...(done ? [approve.area, receive.area, copying.area] : [copying.area, approve.area]));
  };
  return { area, draw, refresh: draw, input: () => ({ hint: '고칠 것이 있으면 위의 단계를 눌러 주세요' }) };
}

// 한 번에 한 단계만 펼치고, 지난 단계는 말풍선 한 줄로 접는다. 양식에서 읽은 항목대로 움직이고 공고 종류로 나누지 않는다
const STEPS = { docs: '서류', info: '내 정보', write: '글쓰기', finish: '마무리' };
function conversation(form, profile) {
  const bar = el('nav', { className: 'steps' }), talk = el('div'), next = el('button', { type: 'button' });
  bar.setAttribute('aria-label', '작성 단계');
  const parts = { docs: docsStep(form, profile), info: infoStep(form, profile), write: writeStep(form), finish: finishStep(form, e => revisit(e.currentTarget)) };
  const steps = () => Object.keys(STEPS).filter((s) => s !== 'write' || writingFields(form).length);
  const summary = {
    docs: () => (work.type ? `${work.type} 유형으로 신청할게요` : '필요한 서류를 봤어요'),
    info: () => {
      const must = mustFill(form);
      return must.length ? `꼭 적을 정보 ${must.length}개 중 ${must.filter(valueOf).length}개를 적었어요` : '정보를 봤어요';
    },
    write: () => (work.drafts.length ? '초안을 받았어요' : '글은 나중에 쓸게요'),
  };
  const asked = { docs: '낼 서류와 신청 유형을 확인해 주세요.', info: '신청서에 들어갈 정보를 적어 주세요.', write: '글로 써야 하는 칸을 함께 써 볼까요?' };
  const after = () => steps()[steps().indexOf(work.step) + 1];
  // 지나온 단계에 붙일 것: 다 했으면 빈 글자, 남았으면 "1/21"처럼
  const count = (list, ok) => (list.every(ok) ? '' : `${list.filter(ok).length}/${list.length}`);
  const left = {
    docs: () => (work.picked ? '' : '고르기 전'),
    info: () => count(mustFill(form), valueOf),
    write: () => count(writingFields(form), isWritten),
    finish: () => '',
  };

  const actions = el('div', { className: 'responses' }), extra = el('div', { className: 'againDocs' }), prompt = el('div');
  const revisitButton = el('button', { type: 'button', className: 'chip' }, icon('file-earmark-text'), ' 서류 다시 보기');
  revisitButton.addEventListener('click', () => revisit(revisitButton));
  function revisit(trigger) {
    if (work.busy || work.sending) return;
    const pos = window.scrollY;
    const close = el('button', { type: 'button', className: 'back' }, '대화로 돌아가기');
    close.addEventListener('click', () => {
      extra.replaceChildren();
      window.scrollTo(0, pos);
      trigger.focus({ preventScroll: true });
    });
    extra.replaceChildren(mine('준비할 서류를 다시 보여 주세요.'),
      say('앞에서 확인한 서류예요. 신청 유형에 맞게 다시 살펴보세요.', ...documentCards(form.documents), close));
    extra.querySelector('button')?.focus({ preventScroll: true });
    extra.scrollIntoView({ block: 'start' });
  }
  actions.append(next, revisitButton);
  next.className = 'chip';
  function refresh() {
    const now = steps().indexOf(work.step), to = after();
    talk.inert = !!work.reloading;
    bar.replaceChildren(...steps().map((s, i) => {
      const b = el('button', { type: 'button', disabled: !!work.busy || work.sending }, STEPS[s]);
      if (i === now) b.setAttribute('aria-current', 'step');
      if (i < now && left[s]()) b.title = '작성 현황 ' + left[s]();
      b.addEventListener('click', () => go(s));
      return b;
    }));
    next.hidden = !to;
    next.disabled = revisitButton.disabled = !!work.busy || work.sending;
    revisitButton.hidden = work.step === 'docs' || !form.documents.length || (work.step === 'finish' && work.status === 'DONE');
    const skip = work.step === 'write' && !work.drafts.length;
    next.textContent = skip ? '글은 나중에 쓸게요' : to === 'info' ? '내 정보를 확인할게요' : to === 'write' ? '글쓰기를 시작할게요' : '이대로 마무리할게요';
    next.classList.toggle('ready', !work.busy && !skip && work.picked && !parts[work.step].pending?.());
    const question = work.busy || work.step !== 'write' || skip ? '' : '더 다듬을까요?';
    if (prompt.dataset.text !== question) {
      prompt.dataset.text = question;
      prompt.replaceChildren(...(question ? [say(question)] : []));
    }
    parts[work.step].refresh?.();
    composer.set(parts[work.step].input());
  }
  function draw() {
    const now = steps().indexOf(work.step);
    talk.replaceChildren(...steps().slice(0, now).flatMap((s) => {
      const back = el('button', { type: 'button', className: 'back' }, '고치기');
      back.setAttribute('aria-label', `${STEPS[s]} 고치기`);
      back.addEventListener('click', () => go(s));
      return [say(asked[s]), mine(summary[s](), back)];
    }), parts[work.step].area, prompt, actions, extra);
    extra.replaceChildren();
    parts[work.step].draw();
    refresh();
  }
  function go(step) {
    if (work.busy || work.sending) return;
    if (!work.picked && step !== 'docs') {
      if (work.step !== 'docs') go('docs');
      return parts.docs.ask();
    }
    work.step = step;
    work.at = null;
    draw();
    const area = parts[step].area;
    area.tabIndex = -1;
    area.focus({ preventScroll: true });
    if (!parts[step].reveal?.()) area.scrollIntoView({ block: 'start' });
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
  return { bar, talk, reveal: () => parts[work.step].reveal?.() };
}

const textsOf = (draft) => Object.fromEntries((draft?.sections ?? []).map((s) => [s.fieldId, s.text]));

async function showDetail(id) {
  const loading = el('p', { className: 'sub waiting' }, '불러오고 있어요');
  loading.setAttribute('role', 'status');
  const box = el('div', {}, loading);
  root.replaceChildren(el('a', { className: 'sub home', href: '#' }, icon('chevron-left'), '내 문서'), error, box);
  try {
    const t = await api('GET', '/api/threads/' + encodeURIComponent(id));
    if (location.hash !== '#' + id) return; // 기다리는 동안 다른 화면으로 넘어감
    loading.remove();
    // 저장한 적이 있으면 유형을 고르고 넘어간 것이다
    // 승인한 문서에는 새로 채우지 않는다. 확인하고 승인한 내용과 달라진다
    const profile = t.status === 'DONE' ? {} : t.profile;
    work = { id, updatedAt: t.updatedAt, type: t.answers?.applicantType ?? '', picked: !!t.answers || !t.form?.applicantTypes?.length, common: { ...profile, ...t.answers?.common }, values: { ...t.answers?.values }, saved: !!t.answers,
      questions: t.answers?.questions ?? [], replies: (t.answers?.questions ?? []).map((q) => q.answer), asked: !!t.answers?.asked, drafts: t.drafts ?? [], texts: textsOf(t.drafts?.[0]), status: t.status, busy: '', live: null, dirty: false,
      at: null, skipped: new Set(), said: [], typed: {}, sending: false, reloading: false, saving: false,
      saveFailed: false, sendFailed: false, chat: { turns: [], ...t.chat }, asking: '' };
    // 양식에 없는 프로필 값은 보내지 않는다
    for (const name of Object.keys(work.common)) if (!t.form?.fields.some((f) => f.common === name)) delete work.common[name];
    work.prefilled = Object.keys(work.common).some((name) => work.common[name] && t.answers?.common?.[name] === undefined);
    const head = el('header', {},
      el('div', { className: 'kind' }, root.querySelector('.home'), t.form ? saveBar.header : ''),
      el('h1', { title: t.title }, t.title));
    box.append(head);
    if (!t.form) return box.append(say('신청서 양식과 공고문을 함께 올려 주세요. 낼 서류와 채울 칸을 정리해 드릴게요.', uploadCard(id, false, box)));
    const { bar, talk, reveal } = conversation(t.form, profile);
    head.append(bar);
    const chips = (list) => el('ul', { className: 'files' }, ...list.map(fileChip)), files = t.form.files;
    box.append(mine(`파일 ${files.length}개를 올렸어요`, chips(files), sheet('양식 다시 올리기', '', uploadCard(id, true))), talk, saveBar);
    saveBar.fault.textContent = '';
    saveBar.refresh();
    const fresh = box.querySelector('.sec.fresh');
    if (fresh) fresh.scrollIntoView({ block: 'center' });
    else if (!reveal()) box.querySelector('.step')?.scrollIntoView({ block: 'start' });
  } catch (err) {
    loading.remove();
    explain(err);
  }
}

// 채팅이 주소(?itemId=…&threadType=…)로 넘긴 공고. 없으면 null
function handed() {
  const q = new URLSearchParams(location.search), itemId = q.get('itemId'), threadType = q.get('threadType');
  return itemId && threadType ? { itemId, threadType } : null;
}

// 넘겨받은 공고의 스레드를 연다. 연 뒤에는 주소에서 공고를 지워야 "내 문서"를 눌렀을 때 목록이 나온다
async function openHanded(item) {
  const loading = el('p', { className: 'sub waiting' }, '고른 공고를 열고 있어요');
  loading.setAttribute('role', 'status');
  const home = el('a', { className: 'sub home', href: '#' }, icon('chevron-left'), '내 문서');
  const leave = (hash = '') => {
    history.replaceState(null, '', location.pathname + hash);
    show();
  };
  home.addEventListener('click', (e) => {
    e.preventDefault();
    leave();
  });
  root.replaceChildren(home, error, loading);
  try {
    await api('GET', '/api/threads?size=1'); // 첫 요청이 POST면 CSRF 쿠키가 없어서 로그인 안내 대신 보안 오류가 난다
    const { threadId } = await api('POST', '/api/threads', item);
    if (loading.isConnected) leave('#' + threadId); // 기다리는 동안 다른 화면으로 넘어갔으면 그대로 둔다
  } catch (err) {
    if (!loading.isConnected) return;
    explain(err);
    const again = el('button', { type: 'button' }, '다시 열기');
    again.addEventListener('click', show);
    loading.replaceWith(again);
  }
}

function show() {
  const id = location.hash.slice(1);
  if (unsaved()) {
    if (id === work.id) return; // 아래에서 되돌린 주소
    if (!confirm('저장하지 않은 내용이 있어요. 저장하지 않고 나갈까요?')) {
      location.hash = work.id;
      return;
    }
  }
  work?.progress?.stop();
  window.scrollTo(0, 0);
  work = null;
  error.textContent = '';
  if (id) return showDetail(id);
  const item = handed();
  return item ? openHanded(item) : showList();
}
addEventListener('hashchange', show);
addEventListener('beforeunload', (e) => { if (unsaved()) e.preventDefault(); });
show();
