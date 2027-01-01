// 채팅에서 홈의 비서(secretary.js)를 그대로 띄운다. 홈으로 보내면 보던 대화로 돌아올 길이 없다
// shortcut: 비서 안의 id(open·close·panel)와 로그인 링크 주소에 기댄다, 비서에 여는 함수가 생기면 바꿈
import './secretary.js';

// shortcut: 내 컴퓨터의 Spring 주소, 배포하면 바꿈
const SPRING = 'http://localhost:8080';
const host = [...document.body.children].find((el) => el.shadowRoot?.getElementById('panel'));
const root = host.shadowRoot;
const press = (id) => root.getElementById(id).click();

root.append(Object.assign(document.createElement('style'), { textContent: '#open { display: none; }' }));   // 채팅에서는 답의 버튼으로만 연다
// 로그인하러 이 화면을 떠나면 대화가 끊기므로 새 탭에서 연다
host.addEventListener('click', (e) => {
  const link = e.composedPath()[0].closest?.('a');
  if (link) link.target = '_blank';
});
root.getElementById('close').addEventListener('click', () => document.getElementById('q').focus());

// 새 탭에서 로그인하고 돌아오면 비서를 다시 열어 이어서 묻게 한다
window.addEventListener('focus', async () => {
  const link = root.querySelector('#panel:not([hidden]) a[href="/userSeoulLogin.do"]');
  if (!link) return;
  try {
    const me = await fetch(SPRING + '/api/me', { credentials: 'include' });
    if (!me.ok || !link.isConnected) return;
  } catch (e) {
    console.warn('로그인했는지 확인하지 못함:', e.message);
    return;
  }
  link.closest('p').remove();
  press('close');
  press('open');
});

// 비서에서 프로필을 고쳤으면 채팅의 이름과 나이도 다시 읽게 알린다
const panel = root.getElementById('panel');
new MutationObserver(() => { if (panel.hidden) window.dispatchEvent(new Event('secretaryclose')); }).observe(panel, { attributeFilter: ['hidden'] });

export const openSecretary = () => press('open');

// 비서의 내 정보(+ 버튼의 '프로필 고치기')까지 바로 연다. 프로필이 없는 회원에게는 비서가 스스로 묻기 시작하므로 그대로 둔다
const READY_TRIES = 20, READY_MS = 250;
export async function openProfile() {
  press('open');
  const more = root.getElementById('more');
  for (let i = 0; more.hidden && i < READY_TRIES; i++) await new Promise((next) => setTimeout(next, READY_MS));
  if (more.hidden || more.disabled || panel.hidden || root.querySelector('form').inert) return;
  press('more');
  [...root.getElementById('menu').children].find((b) => b.textContent === '프로필 고치기')?.click();
}
